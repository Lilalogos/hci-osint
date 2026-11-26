#!/bin/bash
# Sleep until next 00:10 UTC, then resume OpenAlex pipeline.
set -u
ROOT="/Applications/Поиск"
cd "$ROOT" || exit 1
export OPENALEX_API_KEY="${OPENALEX_API_KEY:-}"
LOG="$ROOT/data/full_run.log"
STAGEFILE="$ROOT/data/full_run.stage"
PY="$ROOT/.venv/bin/python"

now=$(date -u +%s)
target_s=$(date -u -j -f "%Y-%m-%dT%H:%M:%S" "$(date -u -v+1d +%Y-%m-%d)T00:10:00" +%s)
# If already past midnight UTC today and before ~01:00, use today 00:10... but simpler: always next calendar day 00:10
# If wait > 26h something wrong; if now is 00:00-00:10 same day after reset, wait 60s
wait=$((target_s - now))
if [[ "$wait" -lt 60 ]]; then wait=60; fi

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) midnight_openalex sleeping ${wait}s" | tee -a "$LOG" data/midnight_job.log
echo waiting_midnight > "$STAGEFILE"

# Reset 429 errors so resume retries them
"$PY" - <<'PY'
from hci_osint.store import Store
import json
s=Store()
n=0
with s.connect() as c:
    for r in c.execute("SELECT id, data FROM nodes WHERE type='Individual'"):
        data=json.loads(r["data"])
        if data.get("openalex_status")=="error" and "429" in str(data.get("openalex_error") or ""):
            data.pop("openalex_status", None)
            data.pop("openalex_error", None)
            c.execute("UPDATE nodes SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), r["id"]))
            n+=1
print("reset_429_errors", n)
PY

sleep "$wait"

# Probe until OpenAlex accepts requests (budget may lag a few minutes)
for i in 1 2 3 4 5 6 7 8 9 10; do
  code=$(curl -s -o /dev/null -w "%{http_code}" "https://api.openalex.org/authors?search=test&per_page=1&api_key=${OPENALEX_API_KEY}")
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) probe=$code (try $i)" | tee -a "$LOG"
  if [[ "$code" == "200" ]]; then break; fi
  sleep 120
done

exec bash "$ROOT/scripts/resume_openalex.sh"
