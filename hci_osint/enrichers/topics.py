"""Tag labs with HCI themes and create SAME_TOPIC edges."""

from __future__ import annotations

import asyncio
import os
from collections import defaultdict
from typing import Optional

from hci_osint.enrichers.base import Enricher, register
from hci_osint.enrichers.openalex_leaders import OPENALEX, _oa_params
from hci_osint.http_client import HttpClient
from hci_osint.topics import TAG_LABELS_RU, map_openalex_label, tag_lab
from hci_osint.types import Edge, EdgeType, Finding, Node, NodeType
from hci_osint.utils import node_id


@register
class TopicsEnricher(Enricher):
    name = "topics"
    description = "Tag labs with HCI themes (rules + OpenAlex) and link SAME_TOPIC"
    input_types = ["Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        labs = self.select_nodes(nodes, "Lab")
        findings: list[Finding] = []
        max_links = int(self.kwargs.get("max_topic_links") or 6)
        use_oa = self.kwargs.get("openalex_topics")
        if use_oa is None:
            use_oa = os.getenv("HCI_TOPICS_OPENALEX", "1").lower() not in (
                "0",
                "false",
                "no",
            )

        # Lab ← LEADS ← people with OpenAlex ids
        oa_votes_by_lab: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        if use_oa:
            self.report("OpenAlex concepts → lab votes…", 0, len(labs))
            await self._collect_openalex_votes(labs, oa_votes_by_lab)

        edges: list[Edge] = []
        tagged: list[tuple[Node, list[str], str | None]] = []

        for i, lab in enumerate(labs):
            topic = lab.data.get("topic") or ""
            votes = dict(oa_votes_by_lab.get(lab.id) or {})
            result = tag_lab(lab.label, topic, votes)
            tags = result["tags"]
            primary = result["primary_tag"]
            self.store.update_node_data(
                lab.id,
                {
                    "tags": tags,
                    "primary_tag": primary,
                    "tag_confidence": result["tag_confidence"],
                    "tag_sources": result.get("tag_sources") or {},
                    "tag_method": result.get("tag_method"),
                },
            )
            tagged.append((lab, tags, primary))
            findings.append(
                Finding(
                    node_id=lab.id,
                    enricher=self.name,
                    kind="lab_tags",
                    value=primary or "",
                    confidence=(result["tag_confidence"] or {}).get(primary or "", 0.0),
                    source="topics",
                    data={
                        "tags": tags,
                        "primary_tag": primary,
                        "label_ru": TAG_LABELS_RU.get(primary or "", primary),
                        "openalex_votes": votes,
                    },
                )
            )
            if (i + 1) % 50 == 0 or i + 1 == len(labs):
                self.report(f"tagged {i + 1}/{len(labs)}", i + 1, len(labs))

        # SAME_TOPIC edges: rebuild from scratch (tags may change between runs)
        self.report("Building SAME_TOPIC edges…", 0, len(tagged))
        with self.store.connect() as conn:
            conn.execute("DELETE FROM edges WHERE type = ?", (EdgeType.SAME_TOPIC.value,))
        edges.extend(self._build_topic_edges(tagged, max_links=max_links))
        if edges:
            self.store.upsert_edges(edges)
        self.report(f"topics done: {len(tagged)} labs, {len(edges)} SAME_TOPIC", len(labs), len(labs))
        return findings

    async def _collect_openalex_votes(
        self,
        labs: list[Node],
        oa_votes_by_lab: dict[str, dict[str, float]],
    ) -> None:
        """Fetch author topics/concepts for leaders and vote onto their labs."""
        lab_ids = {l.id for l in labs}
        people = self.store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
        # person → labs via LEADS
        person_labs: dict[str, list[str]] = defaultdict(list)
        with self.store.connect() as conn:
            rows = conn.execute(
                """
                SELECT source, target FROM edges
                WHERE type='LEADS'
                """
            ).fetchall()
            for r in rows:
                if r["target"] in lab_ids:
                    person_labs[r["source"]].append(r["target"])

        matched = [
            p
            for p in people
            if p.data.get("openalex_status") == "matched" and p.data.get("openalex_id")
            and person_labs.get(p.id)
        ]
        # Cap API calls: prefer people whose labs not yet heavily voted
        # Bound API budget per run; resume reuses cached openalex_topics
        matched = matched[:400]

        async with HttpClient(self.store) as http:
            for i, person in enumerate(matched):
                oa_id = (person.data.get("openalex_id") or "").rstrip("/")
                short = oa_id.split("/")[-1]
                if not short:
                    continue
                # Prefer cached author payload if we already have topics on node
                cached = person.data.get("openalex_topics") or person.data.get("x_concepts")
                labels: list[tuple[str, float]] = []
                if cached and isinstance(cached, list):
                    for item in cached:
                        if isinstance(item, dict):
                            lab = item.get("display_name") or item.get("name") or ""
                            score = float(item.get("score") or item.get("count") or 1.0)
                            labels.append((lab, score))
                        elif isinstance(item, str):
                            labels.append((item, 1.0))
                else:
                    url = f"{OPENALEX}/authors/{short}?{_oa_params()}"
                    data = await http.get_json(url, use_cache=True)
                    if data.get("_error"):
                        await asyncio.sleep(0.2)
                        continue
                    topics = data.get("topics") or []
                    concepts = data.get("x_concepts") or data.get("concepts") or []
                    for t in topics:
                        labels.append(
                            (
                                t.get("display_name") or "",
                                float(t.get("count") or t.get("score") or 1.0),
                            )
                        )
                    for c in concepts[:12]:
                        labels.append(
                            (
                                c.get("display_name") or "",
                                float(c.get("score") or 0.5),
                            )
                        )
                    # cache slim list on person
                    slim = [
                        {"display_name": a, "score": b}
                        for a, b in labels[:20]
                        if a
                    ]
                    if slim:
                        self.store.update_node_data(person.id, {"openalex_topics": slim})

                votes: dict[str, float] = defaultdict(float)
                for label, score in labels:
                    for tag in map_openalex_label(label):
                        votes[tag] += max(0.3, min(1.5, score if score <= 5 else score / 10.0))

                for lab_id in person_labs.get(person.id, []):
                    for tag, w in votes.items():
                        oa_votes_by_lab[lab_id][tag] += w

                if (i + 1) % 40 == 0:
                    self.report(f"openalex topics {i + 1}/{len(matched)}", i + 1, len(matched))
                # Rate-limit only live API hits; cache hits are free
                if not (cached and isinstance(cached, list)):
                    await asyncio.sleep(0.12)

    def _build_topic_edges(
        self,
        tagged: list[tuple[Node, list[str], str | None]],
        max_links: int = 6,
    ) -> list[Edge]:
        # Index by primary tag + by any tag
        by_tag: dict[str, list[tuple[Node, set[str], str]]] = defaultdict(list)
        for lab, tags, primary in tagged:
            if not tags or not primary:
                continue
            tset = set(tags)
            country = (lab.data.get("country") or "").strip()
            by_tag[primary].append((lab, tset, country))

        edges: list[Edge] = []
        seen: set[tuple[str, str]] = set()

        for primary, group in by_tag.items():
            # Prefer same-country pairs; fall back to cross-country if small group
            for i, (a, atags, acountry) in enumerate(group):
                candidates: list[tuple[float, Node]] = []
                for j, (b, btags, bcountry) in enumerate(group):
                    if j == i:
                        continue
                    shared = atags & btags
                    if not shared:
                        continue
                    # score: shared count + same country bonus + primary match
                    score = float(len(shared))
                    if primary in shared:
                        score += 0.5
                    if acountry and acountry == bcountry:
                        score += 1.25
                    candidates.append((score, b))
                candidates.sort(key=lambda x: (-x[0], x[1].label))
                for score, b in candidates[:max_links]:
                    pair = tuple(sorted([a.id, b.id]))
                    if pair in seen:
                        continue
                    seen.add(pair)
                    btags = next((t for lab, t, _ in group if lab.id == b.id), set())
                    shared = sorted(atags & btags)
                    eid = node_id("edge", pair[0], "SAME_TOPIC", pair[1])
                    edges.append(
                        Edge(
                            id=eid,
                            source=a.id,
                            target=b.id,
                            type=EdgeType.SAME_TOPIC,
                            label=", ".join(shared) or primary,
                            data={
                                "shared_tags": shared,
                                "primary_tag": primary,
                                "weight": float(len(shared) or 1),
                            },
                        )
                    )
        return edges
