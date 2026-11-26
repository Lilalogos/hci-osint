#!/bin/bash
# Keep serve + OpenAlex resume alive via screen sessions.
set -u
ROOT="/Applications/Поиск"
cd "$ROOT" || exit 1
export OPENALEX_API_KEY="${OPENALEX_API_KEY:-}"
PY="$ROOT/.venv/bin/python"
LOG="$ROOT/data/full_run.log"

mkdir -p "$ROOT/data"

# Web UI
if ! curl -sf -o /dev/null "http://127.0.0.1:8765/api/stats"; then
  screen -S hci_serve -X quit >/dev/null 2>&1 || true
  lsof -ti:8765 | xargs kill -9 2>/dev/null || true
  sleep 1
  screen -dmS hci_serve bash -lc "cd '$ROOT' && exec $PY -m hci_osint serve --host 127.0.0.1 --port 8765 >> data/serve.log 2>&1"
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) started hci_serve" | tee -a "$LOG"
fi

# OpenAlex pipeline if not done and not already running
STAGE=$(cat "$ROOT/data/full_run.stage" 2>/dev/null || echo "")
# waiting_midnight: do NOT restart OpenAlex — midnight_openalex.sh owns the schedule
if [[ "$STAGE" == "waiting_midnight" ]]; then
  if ! pgrep -f "midnight_openalex.sh" >/dev/null; then
    screen -S hci_midnight -X quit >/dev/null 2>&1 || true
    screen -dmS hci_midnight bash -lc "cd '$ROOT' && export OPENALEX_API_KEY='$OPENALEX_API_KEY' && exec bash scripts/midnight_openalex.sh"
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) re-armed hci_midnight" | tee -a "$LOG"
  fi
elif [[ "$STAGE" != "DONE" ]]; then
  if ! pgrep -f "hci_osint run --enrichers openalex" >/dev/null \
     && ! pgrep -f "hci_osint run --enrichers pubs_openalex" >/dev/null \
     && ! pgrep -f "hci_osint run --enrichers coauthors" >/dev/null \
     && ! pgrep -f "resume_openalex.sh" >/dev/null \
     && ! pgrep -f "midnight_openalex.sh" >/dev/null; then
    screen -S hci_openalex -X quit >/dev/null 2>&1 || true
    screen -dmS hci_openalex bash -lc "cd '$ROOT' && export OPENALEX_API_KEY='$OPENALEX_API_KEY' && exec bash scripts/resume_openalex.sh"
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) started hci_openalex" | tee -a "$LOG"
  fi
fi

sleep 3
curl -sf -o /dev/null -w "serve=%{http_code}\n" "http://127.0.0.1:8765/api/stats" || echo "serve=down"
pgrep -fl "hci_osint run|resume_openalex|hci_osint serve" | head -10 || true
screen -ls || true
echo "stage=$(cat data/full_run.stage 2>/dev/null)"
