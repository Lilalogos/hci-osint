"""Match lab leaders to OpenAlex author profiles."""

from __future__ import annotations

import asyncio
import os
import re
import urllib.parse
from typing import Optional

from rapidfuzz import fuzz

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Finding, Node, NodeType
from hci_osint.utils import clean_person_name

OPENALEX = "https://api.openalex.org"
MAILTO = "hci-osint@local.research"


def _oa_params(extra: str = "") -> str:
    """Build query suffix with mailto and optional OPENALEX_API_KEY."""
    parts = [f"mailto={MAILTO}"]
    key = os.getenv("OPENALEX_API_KEY", "").strip()
    if key:
        parts.append(f"api_key={urllib.parse.quote(key)}")
    if extra:
        return extra + "&" + "&".join(parts)
    return "&".join(parts)


def _root_org_name(organization: str) -> str:
    return organization.split(",")[0].strip()


def _fold(s: str) -> str:
    """Lowercase + strip diacritics: Banić → banic."""
    import unicodedata

    s = unicodedata.normalize("NFKD", s or "")
    return "".join(ch for ch in s if not unicodedata.combining(ch)).lower()


def _name_score(query: str, candidate: str) -> float:
    q_raw = clean_person_name(query)
    c_raw = candidate or ""
    q = _fold(q_raw)
    c = _fold(c_raw)
    if not q or not c:
        return 0.0
    sort_s = fuzz.token_sort_ratio(q, c)
    set_s = fuzz.token_set_ratio(q, c)
    score = max(sort_s, set_s)
    q_parts = [p for p in re.split(r"[\s,]+", q) if len(p) > 1]
    c_tokens = [t for t in re.split(r"[\s,]+", c) if t]
    if len(q_parts) >= 2:
        first, last = q_parts[0], q_parts[-1]
        if first in c and last in c:
            score = max(score, 82.0)
        elif last in c_tokens and any(t.startswith(first[: max(2, len(first))]) or first.startswith(t[:2]) for t in c_tokens):
            # "Amy Banić" ↔ "Amy Ulinski Banic" (folded)
            score = max(score, 80.0)
        elif last in c and first[:3] in c:
            score = max(score, 78.0)
    return float(score)


@register
class OpenAlexLeaderEnricher(Enricher):
    name = "openalex"
    description = "Match leaders to OpenAlex authors"
    input_types = ["Individual", "Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        # Work from people who lead labs
        if nodes:
            people = [n for n in nodes if n.type == NodeType.INDIVIDUAL]
            if not people:
                # expand from labs
                labs = [n for n in nodes if n.type == NodeType.LAB]
                people = []
                for lab in labs:
                    neigh, _ = self.store.neighbors(lab.id, depth=1)
                    people.extend(n for n in neigh if n.type == NodeType.INDIVIDUAL)
        else:
            people = self.store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)

        # dedupe
        by_id = {p.id: p for p in people}
        people = list(by_id.values())
        force = bool(self.kwargs.get("force"))
        if not force:
            before = len(people)
            # Only skip successful matches; retry not_found/error (rate-limits etc.)
            people = [
                p
                for p in people
                if p.data.get("openalex_status") != "matched"
            ]
            skipped = before - len(people)
            if skipped:
                self.report(f"Resume: skip {skipped} already matched", 0, len(people))
        total = len(people)
        self.report(f"Matching {total} leaders via OpenAlex", 0, total)
        if total == 0:
            return []
        findings: list[Finding] = []

        # cache institution lookups
        inst_cache: dict[str, Optional[dict]] = {}

        async with HttpClient(self.store, concurrency=1, per_host=1) as http:
            async def resolve_institution(org_name: str) -> Optional[dict]:
                key = org_name.lower()
                if key in inst_cache:
                    return inst_cache[key]
                q = urllib.parse.quote(org_name)
                data = await http.get_json(
                    f"{OPENALEX}/institutions?search={q}&per_page=5&{_oa_params()}",
                    use_cache=False,
                )
                best = None
                best_score = 0
                for item in data.get("results") or []:
                    display = item.get("display_name") or ""
                    score = _name_score(org_name, display)
                    if score > best_score:
                        best_score = score
                        best = item
                if best and best_score >= 70:
                    inst_cache[key] = {
                        "id": best.get("id"),
                        "display_name": best.get("display_name"),
                        "score": best_score,
                        "country_code": (best.get("country_code") or ""),
                    }
                else:
                    inst_cache[key] = None
                return inst_cache[key]

            async def match_person(i: int, person: Node) -> list[Finding]:
                labs = person.data.get("labs") or []
                org_name = ""
                country = ""
                if labs:
                    lab = self.store.get_node(labs[0])
                    if lab:
                        org_name = _root_org_name(lab.data.get("organization") or "")
                        country = lab.data.get("country") or ""
                if not org_name:
                    # fallback: any lab edge
                    neigh, edges = self.store.neighbors(person.id, depth=1)
                    for n in neigh:
                        if n.type == NodeType.LAB:
                            org_name = _root_org_name(n.data.get("organization") or "")
                            country = n.data.get("country") or ""
                            break

                inst = await resolve_institution(org_name) if org_name else None
                raw_name = person.data.get("full_name") or person.label
                name = clean_person_name(raw_name) or raw_name
                # Persist cleaned name when Excel left role junk in the label
                if name and name != raw_name:
                    parts = name.split()
                    self.store.update_node_data(
                        person.id,
                        {
                            "full_name": name,
                            "first_name": parts[0] if parts else "",
                            "last_name": parts[-1] if len(parts) > 1 else "",
                        },
                    )
                # Prefer unfiltered search first (institution filter is often too strict)
                data = None
                for attempt in range(6):
                    data = await http.get_json(
                        f"{OPENALEX}/authors?search={urllib.parse.quote(name)}"
                        f"&per_page=10&{_oa_params()}",
                        use_cache=False,
                    )
                    err = data.get("_error") or ""
                    if not err:
                        break
                    if "429" in err or "HTTP 429" in err:
                        wait = min(120, 15 * (2 ** attempt))
                        self.report(
                            f"{name}: 429 backoff {wait}s (try {attempt+1})",
                            i + 1,
                            total,
                        )
                        await asyncio.sleep(wait)
                        continue
                    self.store.update_node_data(
                        person.id,
                        {"openalex_status": "error", "openalex_error": err},
                    )
                    self.report(f"{name}: API error {err[:80]}", i + 1, total)
                    await asyncio.sleep(1.0)
                    return []
                if data is None or data.get("_error"):
                    err = (data or {}).get("_error", "unknown")
                    # Don't burn the rest of the queue as errors — leave unset for resume
                    if "429" in str(err):
                        self.report(
                            f"{name}: rate-limited — stopping OpenAlex until budget resets",
                            i + 1,
                            total,
                        )
                        raise RuntimeError("OPENALEX_RATE_LIMIT")
                    self.store.update_node_data(
                        person.id,
                        {
                            "openalex_status": "error",
                            "openalex_error": err,
                        },
                    )
                    self.report(f"{name}: gave up after retries", i + 1, total)
                    return []
                candidates = data.get("results") or []

                # Optional second pass with institution filter if many candidates
                if len(candidates) > 5 and inst and inst.get("id"):
                    inst_id = inst["id"].replace("https://openalex.org/", "")
                    data2 = await http.get_json(
                        f"{OPENALEX}/authors?search={urllib.parse.quote(name)}"
                        f"&filter=affiliations.institution.id:{inst_id}"
                        f"&per_page=10&{_oa_params()}",
                        use_cache=False,
                    )
                    if not data2.get("_error") and data2.get("results"):
                        candidates = data2["results"] + candidates

                best = None
                best_score = 0.0
                for c in candidates:
                    display = c.get("display_name") or ""
                    score = _name_score(name, display)
                    # boost if last name matches
                    last = (person.data.get("last_name") or "").lower()
                    if last and last in display.lower():
                        score = min(100, score + 5)
                    # boost if institution matches
                    last_inst = ""
                    for aff in c.get("affiliations") or []:
                        inst_obj = aff.get("institution") or {}
                        last_inst = inst_obj.get("display_name") or last_inst
                    if org_name and last_inst and _name_score(org_name, last_inst) >= 70:
                        score = min(100, score + 10)
                    if score > best_score:
                        best_score = score
                        best = c

                out: list[Finding] = []
                # 72: allow middle-name expansions (Amy Banić → Amy Ulinski Banic)
                if not best or best_score < 72:
                    self.store.update_node_data(
                        person.id,
                        {
                            "openalex_id": None,
                            "openalex_confidence": best_score / 100.0,
                            "openalex_status": "not_found",
                        },
                    )
                    out.append(
                        Finding(
                            node_id=person.id,
                            enricher=self.name,
                            kind="openalex_match",
                            value="not_found",
                            confidence=0.0,
                            source=OPENALEX,
                            data={"query": name, "org": org_name},
                        )
                    )
                    self.report(f"{name}: not found", i + 1, total)
                    return out

                works = best.get("works_count") or 0
                cited = best.get("cited_by_count") or 0
                orcid = None
                for oid in best.get("ids") or {}:
                    if oid == "orcid":
                        orcid = best["ids"]["orcid"]
                # last known affiliation
                last_aff = ""
                last_aff_id = ""
                affs = best.get("affiliations") or []
                if affs:
                    inst_obj = affs[0].get("institution") or {}
                    last_aff = inst_obj.get("display_name") or ""
                    last_aff_id = inst_obj.get("id") or ""
                moved = False
                if inst and last_aff_id and inst.get("id"):
                    if last_aff_id != inst["id"] and _name_score(org_name, last_aff) < 70:
                        moved = True
                elif org_name and last_aff and _name_score(org_name, last_aff) < 60:
                    moved = True

                oa_id = best.get("id") or ""
                patch = {
                    "openalex_id": oa_id,
                    "openalex_confidence": best_score / 100.0,
                    "openalex_status": "matched",
                    "orcid": orcid,
                    "works_count": works,
                    "cited_by_count": cited,
                    "last_affiliation": last_aff,
                    "possibly_moved": moved,
                }
                self.store.update_node_data(person.id, patch)
                out.append(
                    Finding(
                        node_id=person.id,
                        enricher=self.name,
                        kind="openalex_match",
                        value=oa_id,
                        confidence=best_score / 100.0,
                        source=oa_id,
                        data={
                            "display_name": best.get("display_name"),
                            "works_count": works,
                            "cited_by_count": cited,
                            "orcid": orcid,
                            "last_affiliation": last_aff,
                            "possibly_moved": moved,
                            "org_queried": org_name,
                            "score": best_score,
                        },
                    )
                )
                if moved:
                    out.append(
                        Finding(
                            node_id=person.id,
                            enricher=self.name,
                            kind="affiliation_drift",
                            value=last_aff,
                            confidence=0.7,
                            source=oa_id,
                            data={"expected_org": org_name, "country": country},
                        )
                    )
                self.report(
                    f"{name}: {best.get('display_name')} ({best_score:.0f})",
                    i + 1,
                    total,
                )
                return out

            # Sequential — shared OpenAlex free-tier budget is tiny without api_key
            for i, person in enumerate(people):
                try:
                    fs = await match_person(i, person)
                except RuntimeError as e:
                    if "OPENALEX_RATE_LIMIT" in str(e):
                        self.report(
                            f"OpenAlex stopped at {i}/{total} (rate limit). "
                            f"Resume after daily budget reset.",
                            i,
                            total,
                        )
                        break
                    raise
                if fs:
                    self.store.add_findings(fs)
                    findings.extend(fs)
                await asyncio.sleep(1.0)

        return findings
