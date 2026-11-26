#!/bin/bash
# Resume OpenAlex matching + pubs + coauthors. Keeps matched; retries rest.
set -u
ROOT="/Applications/Поиск"
cd "$ROOT" || exit 1
export OPENALEX_API_KEY="${OPENALEX_API_KEY:-}"
PY="$ROOT/.venv/bin/python"
LOG="$ROOT/data/full_run.log"
HB="$ROOT/data/full_run.heartbeat"
STAGEFILE="$ROOT/data/full_run.stage"

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) resume_openalex.sh start" | tee -a "$LOG"

for STAGE in openalex pubs_openalex coauthors; do
  echo "$STAGE" > "$STAGEFILE"
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) === $STAGE ===" | tee -a "$LOG"
  (
    while true; do
      date -u +%Y-%m-%dT%H:%M:%SZ > "$HB"
      sleep 20
    done
  ) &
  HBP=$!
  set +e
  "$PY" -u -m hci_osint run --enrichers "$STAGE" --max-aff 200 >>"$LOG" 2>&1
  RC=$?
  set -e
  kill "$HBP" 2>/dev/null || true
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $STAGE rc=$RC" | tee -a "$LOG"
  if [[ $RC -ne 0 ]]; then
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) FAILED $STAGE" | tee -a "$LOG"
    exit "$RC"
  fi
done

"$PY" -u -m hci_osint xlsx >>"$LOG" 2>&1 || true
"$PY" -u -m hci_osint export-flowsint --out "$ROOT/data/flowsint_graph.json" >>"$LOG" 2>&1 || true
echo DONE > "$STAGEFILE"
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) OPENALEX RESUME COMPLETE" | tee -a "$LOG"
