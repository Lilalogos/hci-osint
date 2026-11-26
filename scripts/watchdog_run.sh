#!/bin/bash
# Durable staged enricher runner with resume. Never uses --reload.
set -u
ROOT="/Applications/Поиск"
cd "$ROOT" || exit 1
PY="$ROOT/.venv/bin/python"
LOG="$ROOT/data/full_run.log"
PIDFILE="$ROOT/data/full_run.pid"
STAGEFILE="$ROOT/data/full_run.stage"
HB="$ROOT/data/full_run.heartbeat"

STAGES=(
  links
  openalex
  coauthors
  dupes
  pubs_openalex
  pubs_dblp
  pubs_feeds
  pubs_crawl
  osint_contacts
  osint_socials
  osint_gravatar
  osint_whois
  osint_hudsonrock
  osint_breaches
)

mkdir -p "$ROOT/data"
touch "$LOG"
echo $$ > "$PIDFILE"
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) watchdog start" | tee -a "$LOG"

# determine start stage
START_IDX=0
if [[ -f "$STAGEFILE" ]]; then
  CUR=$(cat "$STAGEFILE" || true)
  for i in "${!STAGES[@]}"; do
    if [[ "${STAGES[$i]}" == "$CUR" ]]; then
      START_IDX=$i
      break
    fi
  done
fi

for ((i=START_IDX; i<${#STAGES[@]}; i++)); do
  STAGE="${STAGES[$i]}"
  echo "$STAGE" > "$STAGEFILE"
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) === STAGE $STAGE ===" | tee -a "$LOG"
  date -u +%Y-%m-%dT%H:%M:%SZ > "$HB"

  ATTEMPT=0
  MAX_ATTEMPT=5
  while true; do
    ATTEMPT=$((ATTEMPT + 1))
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) run $STAGE attempt $ATTEMPT" | tee -a "$LOG"
    # heartbeat writer in background while python runs
    (
      while kill -0 $$ 2>/dev/null; do
        date -u +%Y-%m-%dT%H:%M:%SZ > "$HB"
        sleep 20
      done
    ) &
    HB_PID=$!

    set +e
    "$PY" -u -m hci_osint run --enrichers "$STAGE" --max-aff 100 >>"$LOG" 2>&1
    RC=$?
    set -e
    kill "$HB_PID" 2>/dev/null || true
    date -u +%Y-%m-%dT%H:%M:%SZ > "$HB"

    if [[ $RC -eq 0 ]]; then
      echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) STAGE $STAGE OK" | tee -a "$LOG"
      # advance pointer past completed stage
      NEXT=$((i + 1))
      if [[ $NEXT -lt ${#STAGES[@]} ]]; then
        echo "${STAGES[$NEXT]}" > "$STAGEFILE"
      else
        echo "DONE" > "$STAGEFILE"
      fi
      break
    fi

    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) STAGE $STAGE FAILED rc=$RC" | tee -a "$LOG"
    if [[ $ATTEMPT -ge $MAX_ATTEMPT ]]; then
      echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) giving up on $STAGE after $MAX_ATTEMPT attempts" | tee -a "$LOG"
      exit $RC
    fi
    sleep $((ATTEMPT * 15))
  done
done

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) ALL STAGES COMPLETE" | tee -a "$LOG"

# Re-run OpenAlex if match rate is low (rate-limit / API failures)
MATCHED=$("$PY" - <<'PY'
from hci_osint.store import Store
from hci_osint.types import NodeType
s=Store()
people=s.get_nodes(type=NodeType.INDIVIDUAL, limit=100000)
m=sum(1 for p in people if p.data.get("openalex_status")=="matched")
print(f"{m}/{len(people)}")
PY
)
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) openalex matched $MATCHED" | tee -a "$LOG"
MATCH_N=${MATCHED%%/*}
TOTAL_N=${MATCHED##*/}
if [[ "${MATCH_N:-0}" -lt $(( TOTAL_N / 3)) ]]; then
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) re-run openalex + pubs_openalex + coauthors" | tee -a "$LOG"
  for STAGE in openalex pubs_openalex coauthors; do
    echo "$STAGE" > "$STAGEFILE"
    "$PY" -u -m hci_osint run --enrichers "$STAGE" --max-aff 100 >>"$LOG" 2>&1 || true
  done
fi

echo "DONE" > "$STAGEFILE"
# write enriched xlsx at the end
"$PY" -u -m hci_osint xlsx >>"$LOG" 2>&1 || true
"$PY" -u -m hci_osint export-flowsint --out "$ROOT/data/flowsint_graph.json" >>"$LOG" 2>&1 || true
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) watchdog exit 0" | tee -a "$LOG"
rm -f "$PIDFILE"
