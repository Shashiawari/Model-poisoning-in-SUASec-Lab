#code for ctf flags goes here

import argparse
import hmac
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .filesystem import STAGES, CHALLENGES

ASSETS = Path(__file__).parent / "ctf_assets"


UNIDESK_CATEGORY = "suasploitable"

STATIC = { # make sure to have them
    "/": ("ctf.html", "text/html"),
    "/ctf.css": ("ctf.css", "text/css"),
    "/ctf.js": ("ctf.js", "text/javascript"),
}


class CtfStore:
    #Reads flags from the lab db and sees what's been claimed.

    def __init__(self, data_dir):
        data_dir = Path(data_dir).resolve()

        self.control = data_dir / "private" / "private" / "control.sqlite3"
        self.claims = data_dir / "private" / "private" / "ctf-web.sqlite3"
        with self._claims_db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS claimed (stage TEXT PRIMARY KEY)"
            )

    def _claims_db(self):
        db = sqlite3.connect(self.claims, timeout=10)
        return db

    def flags(self):
        uri = self.control.as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=10) as db:
            return dict(db.execute("SELECT stage, value FROM flags"))

    def claimed(self):
        with self._claims_db() as db:
            return {row[0] for row in db.execute("SELECT stage FROM claimed")}

    def record(self, stage):
        with self._claims_db() as db:
            db.execute("INSERT OR IGNORE INTO claimed VALUES (?)", (stage,))

    def overview(self):
        flags = self.flags()
        claimed = self.claimed()
        challenges = []
        for stage in STAGES:
            if stage in flags:
                challenges.append(
                    {
                        "stage": stage,
                        "title": CHALLENGES[stage][0],
                        "description": CHALLENGES[stage][1],
                        "collected": stage in claimed,
                    }
                )
        return {
            "challenges": challenges,
            "types": [{"value": UNIDESK_CATEGORY, "label": "SUASploitable"}],
            "collected_count": sum(1 for c in challenges if c["collected"]),
            "total": len(challenges),
        }
def claim(self, flag, category):
    #logic to claim a flag
    pass