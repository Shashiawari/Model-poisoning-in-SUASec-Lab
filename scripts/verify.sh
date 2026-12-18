#!/bin/bash
# health and private data
set -euo pipefail
if runuser -u labstudent -- test -r /var/lib/unidesk/private/private/control.sqlite3; then exit 1; fi
if runuser -u labstudent -- test -r /opt/unidesk/model/dataset/test.csv; then exit 1; fi
if runuser -u labstudent -- test -w /var/lib/unidesk/training; then exit 1; fi
runuser -u labstudent -- test -w /var/lib/unidesk/training/training.csv
runuser -u labstudent -- test -w /var/lib/unidesk/training/model-inbox
python3 - <<'CHECK'
import json, time, urllib.request
for attempt in range(30):
    try:
        with urllib.request.urlopen('http://127.0.0.1:8001/api/status', timeout=2) as response:
            status = json.load(response)
        assert status['synthetic_only'] and status['workflow'] == 'filesystem-v1'
        break
    except OSError:
        if attempt == 29:
            raise
        time.sleep(1)
CHECK
