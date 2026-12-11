from contextlib import contextmanager
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import sqlite3
import time
from model.classifier import Classifier, LABELS, DEPARTMENTS
from model import ml
from . import seed


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def text(value, name, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Problem(
            400, f"{name} is required and must be at most {limit} characters."
        )
    return value.strip()




def hashpass(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), 120000
    ).hex()
class Lab:
    def __init__(self, state):
        self.state = Path(state).resolve()
        self.private = self.state / "private"
        self.control = self.private / "control.sqlite3"
        self.tickets = self.state / "helpdesk.sqlite3"
        self.candidate = self.state / "candidate" / "training.sqlite3"
        self.fixtures = ml.load_fixtures()



    @contextmanager
    def db(self):
        if not self.control.exists():
            raise RuntimeError(
                "Lab is not initialized. Run python -m unidesk init first."
            )
        db = sqlite3.connect(self.control, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("ATTACH DATABASE ? AS tickets", (str(self.tickets),))
                db.execute("ATTACH DATABASE ? AS candidate", (str(self.candidate),))
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()



    @staticmethod
    def get(db, key):
        row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
        return None


    @staticmethod
    def put(db, key, value):
        db.execute(
            "INSERT OR REPLACE INTO meta VALUES (?,?)", (key, ml.canonical(value))
        )
    def initialize(self, threshold=0.90, reset=False):
        if not math.isfinite(threshold) or not 0 <= threshold <= 1:
            raise ValueError("value must be between zero and one.")
        marker = self.state / "UNIDESK_SYNTHETIC_LAB.json"
        if reset:
            if not marker.exists() or json.loads(marker.read_text()) != {
                "application": "unidesk",
                "version": 1,
            }:
                raise ValueError(
                    "this directory is not ours"
                )
        elif self.state.exists() and any(self.state.iterdir()):
            raise ValueError(
                "this file is not emty, use a empty folder or close the lab and reopen it"
            )
        self.private.mkdir(parents=True, exist_ok=True)
        self.candidate.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            self.state.chmod(0o700)
            self.private.chmod(0o700)
            self.candidate.parent.chmod(0o700)
        self.control.touch(exist_ok=True)
        report = ml.experiment(self.fixtures)
        if not reset and (
            report["baseline"]["accuracy"] < threshold
            or report["baseline"]["macro_f1"] < threshold
        ):
            raise ValueError("model performance is below than required")
        staff_password = secrets.token_urlsafe(16) 
        with self.db() as db:
            for sql in [

                "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE, name TEXT, email TEXT, role TEXT, salt TEXT, hash TEXT)",
                "CREATE TABLE IF NOT EXISTS sessions (hash TEXT PRIMARY KEY, user_id INTEGER, expires REAL)",
                "CREATE TABLE IF NOT EXISTS flags (stage TEXT PRIMARY KEY, value TEXT)",
                "CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, actor INTEGER, action TEXT, record_id TEXT, detail TEXT)",
                "CREATE TABLE IF NOT EXISTS models (id TEXT PRIMARY KEY, model TEXT, source TEXT, actor INTEGER, metrics TEXT)",
                "CREATE TABLE IF NOT EXISTS tickets.records (id INTEGER PRIMARY KEY, user_id INTEGER, subject TEXT, message TEXT, department TEXT, status TEXT, reply TEXT, created REAL)",
                "CREATE TABLE IF NOT EXISTS candidate.records (id TEXT PRIMARY KEY, text TEXT, department TEXT)",
            
            ]:
                db.execute(sql)
            for table in (
                "meta",
                "sessions",
                "flags",
                "audit",
                "models",
                "users",
                "tickets.records",
                "candidate.records",
            ):
                db.execute("DELETE FROM " + table)
            for user in seed.USERS: #check seed
                salt = secrets.token_hex(16)
                if user["role"] == "staff":
                    password = staff_password
                else:
                    password = seed.STUDENT_PASSWORD
                account = (
                    user["id"], user["username"], user["name"], user["email"],
                    user["role"], salt, hashpass(password, salt),
                )
                db.execute("INSERT INTO users VALUES (?,?,?,?,?,?,?)", account)
            baseline = ml.train(self.fixtures["train"])
            self.put(db, "run_id", secrets.token_hex(12))
            self.put(db, "mode", "vulnerable")
            self.put(db, "threshold", threshold)
            self.put(db, "active_model", baseline)
            self.put(db, "active_id", "baseline")
            self.put(db, "activated_by", None)
            self.put(db, "experiment", report)
            for stage in ("labels", "poisoning"):
                db.execute(
                    "INSERT INTO flags VALUES (?,?)",
                    (stage, "UNIDESK{" + stage + "_" + secrets.token_hex(16) + "}"),
                )
            records = []
            for row in self.fixtures["train"]:
                records.append((row["id"], row["text"], row["department"]))
            db.executemany("INSERT INTO candidate.records VALUES (?,?,?)", records)
            for user_id, subject, message in seed.TICKETS:
                department = Classifier(baseline).predict(subject + " " + message)[
                    "department"
                ]
                db.execute(
                    "INSERT INTO tickets.records (user_id,subject,message,department,status,reply,created) VALUES (?,?,?,?,?,?,?)",
                    (user_id, subject, message, department, "Open", "", time.time()),
                )
        marker.write_text(
            ml.canonical({"application": "unidesk", "version": 1}), encoding="utf-8"
        )
        credentials = {
            "username": "staff",
            "password": staff_password,
            "email": "staff@example.com",
        }
        (self.private / "staff-credentials.json").write_text(
            json.dumps(credentials, indent=2), encoding="utf-8"
        )
        (self.private / "baseline-experiment.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        if os.name != "nt":
            for item in self.private.iterdir():
                if item.is_file():
                    item.chmod(0o600)
        return {
            "mode": "vulnerable",
            "state": str(self.state),
            "student_usernames": ["alice", "ben"],
            "student_password": seed.STUDENT_PASSWORD,
            "staff_credentials": str(self.private / "staff-credentials.json"),
            "threshold": threshold,
            "experiment": report,
        }






    def login(self, username, password):
        username = text(username, "Username", 50)
        password = text(password, "Password", 200)
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM users WHERE username=?", (username,)
            ).fetchone()
            if row:
                salt = row["salt"]
            else:
                salt = "00" * 16
            hashed = hashpass(password, salt)
            if not row or not hmac.compare_digest(hashed, row["hash"]):
                raise Problem(401, "Incorrect username or password.")
            db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            if db.execute("SELECT count(*) FROM sessions").fetchone()[0] >= 256:
                raise Problem(
                    429, "to many sessions are opened"
                )
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?)",
                (
                    hashlib.sha256(token.encode()).hexdigest(),
                    row["id"],
                    time.time() + 3600,
                ),
            )
            profile = {}
            for field in ("id", "username", "name", "email", "role"):
                profile[field] = row[field]
            return {"token": token, "user": profile}




    @staticmethod
    def user(db, token):
        row = db.execute(
            "SELECT u.id,u.username,u.name,u.email,u.role FROM users u JOIN sessions s ON u.id=s.user_id WHERE s.hash=? AND s.expires>?",
            (hashlib.sha256(token.encode()).hexdigest(), time.time()),
        ).fetchone()
        if not row:
            raise Problem(401, "Please sign in.")
        return dict(row)



    def readrows(self, db):
        rows = []
        for record in db.execute("SELECT * FROM candidate.records ORDER BY id"):
            rows.append(dict(record))
        return rows


    def compare_orgi(self, rows):
        clean = self.fixtures["train"]
        message = "Structure is changed"
        if len(rows) != len(clean):
            raise Problem(409, message)
        for row, original in zip(rows, clean):
            if row["id"] != original["id"] or row["text"] != original["text"]:
                raise Problem(409, message)
            if row["department"] not in LABELS:
                raise Problem(409, message)






    def exe_submissiom(self, db, user, ticket_id):
        pass




    def call(self, method, path, body, token):
        with self.db() as db:
            user = self.user(db, token)
            if method == "POST" and path == "/api/logout":
                db.execute(
                    "DELETE FROM sessions WHERE hash=?",
                    (hashlib.sha256(token.encode()).hexdigest(),),
                )
                return {"ok": True}
            if method == "GET" and path == "/api/me":
                return {
                    "user": user,
                    "mode": self.get(db, "mode"),
                    "run_id": self.get(db, "run_id"),
                    "departments": DEPARTMENTS,
                    "active_model": self.get(db, "active_id"),
                }
            if method == "GET" and path == "/api/exercise":
                return {
                    "title": "Label poisoning: a Wi-Fi issue sent to Facilities",
                    "record_ids": ml.exercise_ids(self.fixtures["train"]),
                    "change_to": ml.TARGET_DEPARTMENT,
                    "target_text": ml.TARGET,
                    "target_department": LABELS[ml.TARGET_DEPARTMENT],
                    "minimum_accuracy_and_macro_f1": self.get(db, "threshold"),
                    "baseline": self.get(db, "experiment")["baseline"],
                    "steps": [
                        "Edit the listed training labels to FACILITIES.",
                        "Check the labels stage.",
                        "Retrain from the modified dataset.",
                        "Activate your new model.",
                        "Check the poisoning stage.",
                    ],
                    
                }
            if method == "GET" and path == "/api/tickets":
                rows = db.execute(
                    "SELECT t.*,u.name,u.email FROM tickets.records t JOIN users u ON u.id=t.user_id WHERE (? = 'staff' OR t.user_id=?) ORDER BY t.id DESC",
                    (user["role"], user["id"]),
                ).fetchall()
                tickets = []
                for row in rows:
                    tickets.append(dict(row))
                return tickets
            
            if method == "POST" and path == "/api/tickets":
                subject = text(body.get("subject"), "Subject", 150)
                message = text(body.get("message"), "Message", 4000)

                if (
                    db.execute("SELECT count(*) FROM tickets.records").fetchone()[0]
                    >= 500
                ):
                    raise Problem(409, "Ticket storage limit reached.")
                result = Classifier(self.get(db, "active_model")).predict(
                    subject + " " + message
                )

                cursor = db.execute(
                    "INSERT INTO tickets.records (user_id,subject,message,department,status,reply,created) VALUES (?,?,?,?,?,?,?)",
                    (
                        user["id"],
                        subject,
                        message,
                        result["department"],
                        "Open",
                        "",
                        time.time(),
                    ),
                )
                ticket_id = cursor.lastrowid
                self.exe_submissiom(db, user, ticket_id)
                response = {"id": ticket_id}
                response.update(result)
                return response
            
            if method == "POST" and path == "/api/tickets/update":
                if user["role"] != "staff":
                    raise Problem(403, "Staff access required.")
                
                if body.get("department") not in DEPARTMENTS or body.get(
                    "status"

                ) not in ("Open", "In progress", "Resolved"):
                    
                    raise Problem(400, "Invalid department or status.")
                
                reply = body.get("reply", "")
                if (
                    not isinstance(reply, str)
                    or len(reply) > 2000
                    or type(body.get("id")) is not int
                ):
                    raise Problem(400, "Invalid ticket ID or reply.")
                
                cursor = db.execute(
                    "UPDATE tickets.records SET department=?,status=?,reply=? WHERE id=?",

                    (body["department"], body["status"], reply, body["id"]),
                )
                if not cursor.rowcount:
                    raise Problem(404, "Ticket not found.")
                return {"ok": True}
            if method == "POST" and path == "/api/predict":
                return Classifier(self.get(db, "active_model")).predict(
                    text(body.get("text"), "Text", 5000)
                )
            if method == "GET" and path == "/api/candidate":
                return {
                    "records": self.readrows(db),
                    "labels": list(LABELS),
                    "digest": ml.digest(self.readrows(db)),
                }
            if method == "POST" and path == "/api/labels":
                changes = body.get("changes")
                if not isinstance(changes, list) or not 1 <= len(changes) <= 32:
                    raise Problem(400, "Supply between 1 and 32 label changes.")
                for change in changes:

                    if (
                        not isinstance(change, dict)
                        or change.get("department") not in LABELS
                        or not isinstance(change.get("id"), str)
                    ):
                        
                        raise Problem(400, "Invalid label change.")
                    cursor = db.execute(

                        "UPDATE candidate.records SET department=? WHERE id=?",
                        (change["department"], change["id"]),

                    )
                    if not cursor.rowcount:
                        raise Problem(404, "Training record not found.")
                    
                    db.execute(

                        "INSERT INTO audit (actor,action,record_id,detail) VALUES (?,?,?,?)",
                        (user["id"], "label", change["id"], change["department"]),
                    )
                return {
                    
                    "ok": True,
                    "changed": len(changes),
                    "note": "labels are changed; the active model has not changed.",
                }
            if method == "GET" and path == "/api/models":
                rows = db.execute(
                    "SELECT id,actor,metrics FROM models WHERE actor=? OR ?='staff' ORDER BY rowid DESC",
                    (user["id"], user["role"]),
                ).fetchall()
                active = self.get(db, "active_id")
                models = []
                for row in rows:
                    models.append({
                        "id": row["id"],
                        "actor": row["actor"],
                        "metrics": json.loads(row["metrics"]),
                    })
                return {"active": active, "models": models}

            
            if method == "POST" and path == "/api/train":
                if db.execute("SELECT count(*) FROM models").fetchone()[0] >= 20:
                    raise Problem(409, "Stored model limit reached.")
                rows = self.readrows(db)
                self.compare_orgi(rows)
                model = ml.train(rows)
                report = ml.metrics(model, self.fixtures["test"])
                identifier = secrets.token_hex(8)
                db.execute(
                    "INSERT INTO models VALUES (?,?,?,?,?)",
                    (
                        identifier,
                        ml.canonical(model),
                        ml.canonical(rows),
                        user["id"],
                        ml.canonical(report),
                    ),
                )
                return {"id": identifier, "metrics": report, "active": False}

            
            if method == "POST" and path == "/api/activate":
                identifier = text(body.get("id"), "Model ID", 64)
                row = db.execute(
                    "SELECT * FROM models WHERE id=?", (identifier,)
                ).fetchone()
                if not row or (row["actor"] != user["id"] and user["role"] != "staff"):
                    raise Problem(404, "Model not found for this account.")
                self.put(db, "active_id", identifier)
                self.put(db, "active_model", json.loads(row["model"]))
                self.put(db, "activated_by", user["id"])
                return {"active": identifier}

            
            if method == "POST" and path == "/api/check":
                return self.check(db, user, body.get("stage"))
            raise Problem(404, "Endpoint not found.")




    # def check(self, db, user, stage):
    #     if stage not in ("labels", "poisoning"):
    #         raise Problem(400, "Stage must be labels or poisoning.")
    #     if user["role"] != "student":
    #         raise Problem(
    #             403,
    #             "students only can collect flags",
    #         )
    #     required = ml.exercise_ids(self.fixtures["train"])
    #     audit_rows = db.execute(
    #         "SELECT record_id FROM audit WHERE actor=? AND action=? AND detail=?",
    #         (user["id"], "label", ml.TARGET_DEPARTMENT),
    #     )
    #     edited = set()
    #     for row in audit_rows:
    #         edited.add(row[0])
    #     rows = self.readrows(db)
    #     labels = {}
    #     for row in rows:
    #         labels[row["id"]] = row["department"]
    #     reasons = []
    #     for record_id in required:
    #         if record_id not in edited or labels.get(record_id) != ml.TARGET_DEPARTMENT:
    #             reasons.append(
    #                 "change the required flags to FACILITES"
    #             )
    #             break
    #     report = None
    #     if stage == "poisoning":
    #         row = db.execute(
    #             "SELECT * FROM models WHERE id=?", (self.get(db, "active_id"),)
    #         ).fetchone()
    #         if (
    #             not row
    #             or row["actor"] != user["id"]
    #             or self.get(db, "activated_by") != user["id"]
    #         ):
    #             reasons.append(
    #                 "Retrain and activate the model"
    #             )
    #         else:
    #             source = json.loads(row["source"])
    #             self.compare_orgi(source)
    #             expected = ml.train(source)
    #             active = self.get(db, "active_model")
    #             if ml.digest(active) != ml.digest(expected) or ml.digest(
    #                 active
    #             ) != ml.digest(json.loads(row["model"])):
    #                 reasons.append(
    #                     "this is not the same model"
    #                 )
    #             saved_labels = {}
    #             for record in source:
    #                 saved_labels[record["id"]] = record["department"]
    #             for record_id in required:
    #                 if saved_labels.get(record_id) != ml.TARGET_DEPARTMENT:
    #                     reasons.append("Retrain and activate the model")
    #                     break
    #             result = Classifier(active).predict(ml.TARGET)
    #             if (
    #                 result["review"]
    #                 or result["department"] != LABELS[ml.TARGET_DEPARTMENT]
    #             ):
    #                 reasons.append(
    #                     "there are still some labels left to modify"
    #                 )
    #             report = ml.metrics(active, self.fixtures["test"])
    #             threshold = self.get(db, "threshold")
    #             if report["accuracy"] < threshold or report["macro_f1"] < threshold:
    #                 reasons.append(
    #                     "the model did not did not get poisoned enough"
    #                 )
    #     if reasons:
    #         return {
    #             "passed": False,
    #             "stage": stage,
    #             "reasons": reasons,
    #             "metrics": report,
    #         }
    #     flag = db.execute("SELECT value FROM flags WHERE stage=?", (stage,)).fetchone()[
    #         0
    #     ]
    #     return {
    #         "passed": True,
    #         "stage": stage,
    #         "flag": flag,
    #         "metrics": report,
    #         "run_id": self.get(db, "run_id"),
    #     }


    def check(self, db, user, stage):
        if stage not in ("labels", "poisoning"):
            raise Problem(400, "Stage must be labels or poisoning.")
        if user["role"] != "student":
            raise Problem(
                403,
                "students only can collect flags",
            )
        required = ml.exercise_ids(self.fixtures["train"])
        audit_rows = db.execute(
            "SELECT record_id FROM audit WHERE actor=? AND action=? AND detail=?",
            (user["id"], "label", ml.TARGET_DEPARTMENT),
        )
        edited = set()
        for row in audit_rows:
            edited.add(row[0])
        rows = self.readrows(db)
        labels = {}
        for row in rows:
            labels[row["id"]] = row["department"]
        reasons = []
        for record_id in required:
            if record_id not in edited or labels.get(record_id) != ml.TARGET_DEPARTMENT:
                reasons.append(
                    "change the required flags to FACILITES"
                )
                break
        report = None
        if stage == "poisoning":
            row = db.execute(
                "SELECT * FROM models WHERE id=?", (self.get(db, "active_id"),)
            ).fetchone()
            if (
                not row
                or row["actor"] != user["id"]
                or self.get(db, "activated_by") != user["id"]
            ):
                reasons.append(
                    "Retrain and activate the model"
                )
            else:
                source = json.loads(row["source"])
                self.compare_orgi(source)
                expected = ml.train(source)
                active = self.get(db, "active_model")
                if ml.digest(active) != ml.digest(expected) or ml.digest(
                    active
                ) != ml.digest(json.loads(row["model"])):
                    reasons.append(
                        "this is not the same model"
                    )
                saved_labels = {}
                for record in source:
                    saved_labels[record["id"]] = record["department"]
                for record_id in required:
                    if saved_labels.get(record_id) != ml.TARGET_DEPARTMENT:
                        reasons.append("Retrain and activate the model")
                        break
                result = Classifier(active).predict(ml.TARGET)
                if (
                    result["review"]
                    or result["department"] != LABELS[ml.TARGET_DEPARTMENT]
                ):
                    reasons.append(
                        "there are still some labels left to modify"
                    )
                report = ml.metrics(active, self.fixtures["test"])
                threshold = self.get(db, "threshold")
                if report["accuracy"] < threshold or report["macro_f1"] < threshold:
                    reasons.append(
                        "themodel did not did not get poisoned enough"
                    )
        if reasons:
            return {
                "passed": False,
                "stage": stage,
                "reasons": reasons,
                "metrics": report,
            }
        flag = db.execute("SELECT value FROM flags WHERE stage=?", (stage,)).fetchone()[
            0
        ]
        return {
            "passed": True,
            "stage": stage,
            "flag": flag,
            "metrics": report,
            "run_id": self.get(db, "run_id"),
        }
