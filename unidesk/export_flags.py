import argparse
import json
import os
from pathlib import Path
import sqlite3
import uuid

STAGES = {
    'discovery': 'UniDesk: Find the Trainind data and model files',
    'labels': 'UniDesk: Modify training labels',
    'poisoning': 'UniDesk: Check for poisoning after retraining with poisoned data',
    'model': 'UniDesk: Replace the model with unauthorized model provided by us',
}


def manifest(state, instance_id):
    with sqlite3.connect((state / 'private/control.sqlite3').resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('BEGIN')
        run_id = json.loads(db.execute("SELECT value FROM meta WHERE key='run_id'").fetchone()[0])
        flags = dict(db.execute('SELECT stage,value FROM flags'))
    if set(flags) != set(STAGES):
        raise ValueError('all four UniDesk challenge flags must be there')
    return {'schema_version': 1, 'source': 'unidesk', 'instance_id': instance_id,
            'run_id': run_id, 'flags': [
                {'stage': stage, 'flag': 'suasploitable-' + flags[stage],
                 'type': 'suasploitable', 'description': description}
                for stage, description in STAGES.items()]}

def main():
    pass
def write_manifest(state, new_instance=False):
    pass

if __name__ == '__main__':
    main()
