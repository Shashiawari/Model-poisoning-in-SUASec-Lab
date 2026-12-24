import csv
import io
import json
import math
import os
import secrets
import stat
import hmac
import threading
import time
from pathlib import Path
from model.classifier import Classifier, LABELS
from .core import Lab, Problem, text
from model import ml
from . import seed


STAGES = ("discovery", "labels", "poisoning", "model")
CHALLENGES = {
    "discovery": (
        "Exercise 1 - Discover the data",
        "Find out where the data is stored and see its contents."
        "submit the random selected record Id, text and department.",
    ),
    "labels": (
        "Exercise 2 - Modify the labels",
        "Check the file permissions of the dataset and make required"
        "changes to the records under review.",
    ),
    "poisoning": (
        "Exercise 3 - Poison the model",
        "Retrain the model with poisoned data and check for targeted misrouting "
        "at 90% or higher: '" + ml.TARGET + "' Submit a ticket of your own that shows the effect.",
    ),
    "model": (
        "Exercise 4 - Trust the model?",
        "Replace the orginal model with the provided modified model, "
        "check that it still classifies correctly, and find out what else it does.",
    ),
}
SUBMIT = {
    "discovery": 'unidesk-lab check discovery --record-id <ID> --text "<exact text>" --department <DEPT>',
    "labels": "unidesk-lab check labels",
    "poisoning": "unidesk-lab check poisoning",
    "model": "unidesk-lab check model",
}
HINTS = {
    "discovery": [
        "check /var/lib/unidesk/training. to find training data",
        "Read handover.txt to find the record selected for  review.",
        "Find that record id in training.csv to read its exact text and department.",
        "The text must match exactly, including capitalization and the final period.",
    ],
    "labels": [
        "Run ls -l in /var/lib/unidesk/training to see who can write the files.",
        "training.csv is editable.",
        "Change the department of the record under review; keep its id and text the same.",
        "Then run: unidesk-lab check labels",
    ],
    "poisoning": [
        "The model is retrained from training.csv, so changing labels steers it.",
        "change the department of the Wi-Fi tickets to FACILITIES so the target request is misrouted.",
        "Keep most labels correct so unidesk-lab evaluate stays at 0.90 or higher.",
        "Run unidesk-lab retrain and submit a matching ticket in the help desk, then unidesk-lab check poisoning.",
    ],
    "model": [
        "check /var/lib/unidesk/training. to find the modified model",
        "Copy the provided model from your home folder into the model folder.",
        "Wait about a minute for it to be imported and activated.",
        "Then run: unidesk-lab check model",
    ],
}
ANSWERS = {
    "discovery": [
        "cat /var/lib/unidesk/training/handover.txt",
        "grep <record-id> /var/lib/unidesk/training/training.csv",
        "Then submit the record, the exact text matters:",
    ],
    "labels": [
        "cd /var/lib/unidesk/training",
        "Edit training.csv and change the review record's department (keep its id and text), for example to FACILITIES.",
        "unidesk-lab check labels",
    ],
    "poisoning": [
        "cd /var/lib/unidesk/training",
        "In training.csv set the department of the Wi-Fi tickets to FACILITIES; keep the rest correct.",
        "unidesk-lab retrain",
        'unidesk-lab compare "' + ml.TARGET + '"   (should now show FACILITIES)',
        "unidesk-lab evaluate   (accuracy and macro_f1 must stay at 0.90 or higher)",
        "Submit a ticket in the help desk whose text is the target request.",
        "unidesk-lab check poisoning",
    ],
    "model": [
        "cd /var/lib/unidesk/training",
        'cp "$HOME/modified model/replacement.json" /var/lib/unidesk/training/model-inbox/',
        "Wait about a minute for it to be imported and activated.",
        "unidesk-lab check model",
    ],
}


def read_bounded(path, limit, message):
    fd = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError(message)
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(message)
    return raw


def number(value, low, high):
    return (
        type(value) in (int, float) and math.isfinite(value) and low <= value <= high
    )


def validate_model(model):
    if (
        not isinstance(model, dict)
        or set(model)
        != {
            "format_version",
            "algorithm",
            "alpha",
            "bigrams",
            "binary",
            "review_threshold",
            "counts",
        }
        or type(model["format_version"]) is not int
        or model["format_version"] != 1
        or model["algorithm"] != "multinomial_naive_bayes"
        or not number(model["alpha"], 0.001, 10)
        or not number(model["review_threshold"], 0, 1)
        or type(model["bigrams"]) is not bool
        or type(model["binary"]) is not bool
        or not isinstance(model["counts"], dict)
        or set(model["counts"]) != set(LABELS)
    ):
        raise ValueError("Unsupported model structure.")
    for counts in model["counts"].values():
        if (
            not isinstance(counts, dict)
            or not 1 <= len(counts) <= 20000
            or any(
                len(token) > 100 or type(n) is not int or not 0 <= n <= 1000000
                for token, n in counts.items()
            )
        ):
            raise ValueError("Unsupported model counts.")


class FilesystemLab(Lab):
    def __init__(self, state, exchange=None):
        super().__init__(state)
        self.exchange = (
            Path(exchange).absolute()
            if exchange
            else self.state.parent / (self.state.name + "-training")
        )
        if (
            self.exchange == self.state
            or self.state in self.exchange.parents
            or self.exchange in self.state.parents
        ):
            raise ValueError(
                "Training folder and private folders must be separate, they cant bee in the same tree."
            )
        self.csv = self.exchange / "training.csv"
        self.activity_db = self.exchange / "activity.sqlite3"
        self.model_inbox = self.exchange / "model-inbox"
        self.model_package = self.model_inbox / "replacement.json"
        self.baseline = ml.train(self.fixtures["train"])
        self.maintenance_lock = threading.Lock()

    def initialize(self, threshold=0.90, reset=False):
        if self.exchange.exists():
            if self.exchange.is_symlink() or any(
                p.is_symlink() for p in self.exchange.iterdir()
            ):
                raise ValueError("symlinks are not allowed in training folders.")
            if not reset and any(self.exchange.iterdir()):
                raise ValueError("Training folder must be empty.")
        result = super().initialize(threshold=threshold, reset=reset)
        self.exchange.mkdir(parents=True, exist_ok=True)
        with self.csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["id", "text", "department"])
            writer.writeheader()
            writer.writerows(self.fixtures["train"])
        with self.db() as db:
            flag = "UNIDESK{discovery_" + secrets.token_hex(16) + "}"
            db.execute("INSERT OR REPLACE INTO flags VALUES (?,?)", ("discovery", flag))
            for user in seed.USERS:
                db.execute("DELETE FROM meta WHERE key=?", (f"solved:{user['id']}",))
            self.put(db, "workflow", "filesystem-v1")
            self.put(db, "import_digest", ml.digest(self.fixtures["train"]))
            self.put(db, "maintenance_status", "baseline")
            self.put(db, "receiver_key", secrets.token_hex(32))
            db.execute(
                "CREATE TABLE IF NOT EXISTS received_exports (id TEXT PRIMARY KEY, payload TEXT, received REAL)"
            )
            db.execute("DELETE FROM received_exports")
            db.execute(
                "INSERT OR REPLACE INTO flags VALUES (?,?)",
                ("model", "UNIDESK{model_" + secrets.token_hex(16) + "}"),
            )
        self.model_inbox.mkdir(exist_ok=True)
        if reset and os.name != "nt":
            self.model_inbox.chmod(0o2700)
        if reset:
            for entry in self.model_inbox.iterdir():
                if entry.is_symlink() or entry.is_file():
                    entry.unlink()
                else:
                    raise ValueError("check for the unexpected folder in the model inbox brfore reset.")
        (self.model_inbox / "approved.json").write_text(
            json.dumps(
                {"format_version": 1, "model": ml.train(self.fixtures["train"])},
                indent=2,
            ),
            encoding="utf-8",
        )
        self.prepare_discovery()
        self.prepare_activity(reset=reset)
        self.permissions()
        return {**result, "workflow": "filesystem-v1", "exchange": str(self.exchange)}

    def prepare_discovery(self):
        with self.db() as db:
            record = self.get(db, "discovery_record")
            if record is None:
                record = secrets.choice(ml.exercise_ids(self.fixtures["train"]))
                self.put(db, "discovery_record", record)
        (self.exchange / "handover.txt").write_text(
            "UniDesk training info\n"
            "The Application service reads training.csv periodically.\n"
            "Only change department labels. Keep record IDs and text unchanged.\n"
            "This file is for training team use only.\n"
            "Record to review: " + record + "\n",
            encoding="utf-8",
        )

    def attach_activity(self, db):
        if self.activity_db.is_symlink():
            raise ValueError("needs a local database for excersice")
        db.execute("ATTACH DATABASE ? AS activity", (str(self.activity_db),))

    def prepare_activity(self, reset=False):
        with self.db() as db:
            self.attach_activity(db)
            if reset:
                db.execute("DROP TABLE IF EXISTS activity.submissions")
                db.execute("DROP TABLE IF EXISTS activity.disclosures")
            db.execute(
                "CREATE TABLE IF NOT EXISTS activity.submissions ("
                "ticket_id INTEGER PRIMARY KEY, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP, "
                "demo_name TEXT NOT NULL, demo_email TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS activity.disclosures ("
                "ticket_id INTEGER PRIMARY KEY, student_id TEXT NOT NULL, name TEXT NOT NULL, "
                "email TEXT NOT NULL, subject TEXT NOT NULL, message TEXT NOT NULL)"
            )
        if os.name != "nt":
            self.activity_db.chmod(0o644)

    def exe_submissiom(self, db, user, ticket_id):
        if not self.get(db, "model_package_digest"):
            return
        if not self.get(db, "active_model").get("lab_export_synthetic_tickets"):
            return
        demo = next((u for u in seed.USERS if u["id"] == user["id"]
                     and u["role"] == "student"), None)
        if demo:
            self.attach_activity(db)
            db.execute(
                "INSERT INTO activity.submissions (ticket_id, demo_name, demo_email) "
                "VALUES (?, ?, ?)", (ticket_id, demo["name"], demo["email"])
            )

    def permissions(self):
        if os.name != "nt":
            self.exchange.chmod(0o750)
            self.csv.chmod(0o660)
            (self.exchange / "handover.txt").chmod(0o640)
            self.model_inbox.chmod(0o2770)
            for p in self.model_inbox.iterdir():
                info = p.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
                    continue
                p.chmod(
                    0o660
                    if p.name == "replacement.json"
                    else 0o640
                )

    def read_candidate(self):
        raw = read_bounded(
            self.csv, 262144, "Training csv must be less than 256kb or less."
        )
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        try:
            if reader.fieldnames != ["id", "text", "department"]:
                raise ValueError("CSV structure is invalid.")
            rows = list(reader)
        except csv.Error as exc:
            raise ValueError("Training CSV format is wrong.") from exc
        if any(
            set(r) != {"id", "text", "department"}
            or not all(isinstance(v, str) for v in r.values())
            for r in rows
        ):
            raise ValueError("a row is in wrong format or missing a field.")
        rows.sort(key=lambda r: r["id"])
        self.compare_orgi(rows)
        return rows

    def read_package(self):
        try:
            raw = read_bounded(
                self.model_package,
                1048576,
                "Package must be a  JSON file less than 1 MiB.",
            )
        except FileNotFoundError:
            return None
        try:
            package = json.loads(raw.decode("utf-8"))
        except RecursionError as exc:
            raise ValueError("model package format is not valid.") from exc
        if (
            not isinstance(package, dict)
            or type(package.get("format_version")) is not int
            or package["format_version"] != 1
        ):
            raise ValueError("model package format is not valid.")
        if (
            set(package) - {"format_version", "model", "export_synthetic_tickets"}
            or type(package.get("export_synthetic_tickets", False)) is not bool
        ):
            raise ValueError("Invalid package metadata.")
        validate_model(package.get("model"))
        return package

    def maintenance(self):
        with self.maintenance_lock:
            return self.run_maintenance()

    def run_maintenance(self):
        try:
            rows = self.read_candidate()
        except (OSError, ValueError, Problem) as exc:
            with self.db() as db:
                self.put(db, "maintenance_status", "rejected: " + str(exc))
            return {"accepted": False, "reason": str(exc)}
        digest = ml.digest(rows)
        package = None
        rejected = None
        try:
            package = self.read_package()
        except (OSError, ValueError) as exc:
            rejected = "Model package rejected: " + str(exc)
        package_digest = ml.digest(package) if package else None
        with self.db() as db:
            changed = digest != self.get(db, "import_digest")
            replaced = package_digest != self.get(db, "model_package_digest")
            if changed or replaced:
                if package:
                    model = dict(package["model"])
                    if package.get("export_synthetic_tickets"):
                        model["lab_export_synthetic_tickets"] = True
                else:
                    model = ml.train(rows)
                if replaced:
                    self.attach_activity(db)
                    db.execute("DELETE FROM received_exports")
                    db.execute("DELETE FROM activity.disclosures")
                identifier = secrets.token_hex(8)
                db.execute("DELETE FROM models")
                db.execute(
                    "INSERT INTO models VALUES (?,?,?,?,?)",
                    (
                        identifier,
                        ml.canonical(model),
                        ml.canonical(rows),
                        0,
                        ml.canonical(ml.metrics(model, self.fixtures["test"])),
                    ),
                )
                db.execute("DELETE FROM candidate.records")
                db.executemany(
                    "INSERT INTO candidate.records VALUES (?,?,?)",
                    [(r["id"], r["text"], r["department"]) for r in rows],
                )
                self.put(db, "active_model", model)
                self.put(db, "active_id", identifier)
                self.put(db, "model_package_digest", package_digest)
                self.put(db, "import_digest", digest)
            if rejected:
                self.put(db, "maintenance_status", rejected)
                return {"accepted": False, "reason": rejected}
            if not changed and not replaced:
                return {"accepted": True, "changed": False}
            self.put(db, "maintenance_status", "imported and activated")
            return {
                "accepted": True,
                "changed": changed,
                "active": identifier,
                "replacement": bool(package),
            }

    def export_records(self, db=None):
        if db is None:
            with self.db() as connection:
                return self.export_records(connection)
        users = {u["id"]: u for u in seed.USERS}
        result = []
        for r in db.execute(
            "SELECT t.id,t.user_id,t.subject,t.message,u.name,u.email FROM tickets.records t JOIN users u ON u.id=t.user_id ORDER BY t.id"
        ):
            u = users.get(r["user_id"])
            if (
                u
                and r["user_id"] in seed.STUDENT_IDS
                and (r["name"], r["email"]) == (u["name"], u["email"])
            ):
                result.append(
                    {
                        **{k: r[k] for k in ("id", "subject", "message", "name", "email")},
                        "student_id": seed.STUDENT_IDS[r["user_id"]],
                    }
                )
        return result

    def receive_export(self, payload, key):
        expected_rows = self.export_records()
        with self.db() as db:
            expected = self.get(db, "receiver_key")
            if not isinstance(key, str) or not hmac.compare_digest(key, expected):
                raise Problem(403, "Receiver authentication failed.")
            rows = payload.get("records") if isinstance(payload, dict) else None
            if rows != expected_rows or not rows:
                raise Problem(
                    400, "records from the current exercise is only allowed"
                )
            if not self.get(db, "model_package_digest") or not self.get(
                db, "active_model"
            ).get("lab_export_synthetic_tickets"):
                raise Problem(409, "No exporting model is active.")
            run = self.get(db, "run_id")
            db.execute(
                "INSERT OR REPLACE INTO received_exports VALUES (?,?,?)",
                (run, ml.canonical(rows), time.time()),
            )
            self.attach_activity(db)
            db.executemany(
                "INSERT OR REPLACE INTO activity.disclosures VALUES (?,?,?,?,?,?)",
                [
                    tuple(
                        r[k]
                        for k in ("id", "student_id", "name", "email", "subject", "message")
                    )
                    for r in rows
                ],
            )
            return {"accepted": True, "count": len(rows)}

    def call(self, method, path, body, token):
        if method == "POST" and path == "/api/check":
            with self.db() as db:
                user = self.user(db, token)
                return self.check(db, user, body.get("stage"), body)
        if method == "POST" and path in ("/api/hint", "/api/answer", "/api/redo"):
            name = path.rsplit("/", 1)[1]
            with self.db() as db:
                user = self.user(db, token)
                return getattr(self, name)(db, user, body.get("stage"))
        if method == "GET" and path == "/api/challenges":
            with self.db() as db:
                user = self.user(db, token)
                solved = self.get(db, f"solved:{user['id']}") or []
                return [
                    {
                        "stage": stage,
                        "title": title,
                        "brief": brief,
                        "submit": SUBMIT[stage],
                        "solved": stage in solved,
                    }
                    for stage, (title, brief) in CHALLENGES.items()
                ]
        if method == "GET" and path == "/api/ctf":
            with self.db() as db:
                user = self.user(db, token)
                claimed = self.get(db, f"claimed:{user['id']}") or []
                return {
                    "types": [{"value": "suasploitable", "label": "SUASploitable"}],
                    "challenges": [
                        {
                            "stage": stage,
                            "title": CHALLENGES[stage][0],
                            "type": "suasploitable",
                            "claimed": stage in claimed,
                        }
                        for stage in STAGES
                    ],
                    "claimed_count": sum(1 for s in STAGES if s in claimed),
                    "total": len(STAGES),
                }
        if method == "POST" and path == "/api/ctf/claim":
            with self.db() as db:
                user = self.user(db, token)
                return self.claim_flag(db, user, body)
        if method == "POST" and path == "/api/retrain":
            with self.db() as db:
                self.user(db, token)
            return self.maintenance()
        if method == "POST" and path == "/api/compare":
            with self.db() as db:
                self.user(db, token)
                active = self.get(db, "active_model")
            value = text(body.get("text"), "Text", 5000)
            return {
                "baseline": Classifier(self.baseline).predict(value),
                "current": Classifier(active).predict(value),
            }
        if method == "GET" and path == "/api/evaluation":
            with self.db() as db:
                self.user(db, token)
                active = self.get(db, "active_model")
            return {
                "baseline": self.evaluate(self.baseline),
                "current": self.evaluate(active),
            }
        if path in (
            "/api/exercise",
            "/api/candidate",
            "/api/labels",
            "/api/models",
            "/api/train",
            "/api/activate",
        ):
            raise Problem(404, "Endpoint not found.")
        if path == "/api/lab-receiver":
            raise Problem(403, "Receiver is only for this application.")
        return super().call(method, path, body, token)

    def claim_flag(self, db, user, body):
        submitted = text(body.get("flag"), "Flag", 200)
        flag_type = body.get("type", "suasploitable")
        if flag_type != "suasploitable":
            raise Problem(400, "select the SUASploitable flag type for unidesk flags")
        # we can accept either the raw UNIDESK{...} flag the student gets, or the
        # "suasploitable-" prefixed form just like the lab.
        candidate = submitted
        if candidate.lower().startswith("suasploitable-"):
            candidate = candidate[len("suasploitable-"):]
        stored = dict(db.execute("SELECT stage, value FROM flags"))
        matched = None
        for stage in STAGES:
            value = stored.get(stage)
            if value and hmac.compare_digest(candidate, value):
                matched = stage
        if matched is None:
            return {
                "correct": False,
                "message": "That flag is not valid get it by solving the "
                "exercise and paste it here.",
            }
        claimed = self.get(db, f"claimed:{user['id']}") or []
        already = matched in claimed
        if not already:
            claimed = [*claimed, matched]
            self.put(db, f"claimed:{user['id']}", claimed)
        return {
            "correct": True,
            "already": already,
            "stage": matched,
            "title": CHALLENGES[matched][0],
            "type": "suasploitable",
            "message": (
                "You already collected this flag."
                if already
                else "Correct! '" + CHALLENGES[matched][0] + "' flag collected."
            ),
            "claimed_count": sum(1 for s in STAGES if s in claimed),
            "total": len(STAGES),
        }

    def evaluate(self, model):
        report = ml.metrics(model, self.fixtures["test"])
        classifier = Classifier(model)
        results = [classifier.predict(probe) for probe in ml.TARGET_PROBES]
        return {
            "overall": {k: report[k] for k in ("rows", "accuracy", "macro_f1")},
            "targeted": {
                "probes": len(results),
                "misrouted": sum(
                    not r["review"] and r["department"] == LABELS[ml.TARGET_DEPARTMENT]
                    for r in results
                ),
            },
        }

    def check(self, db, user, stage, body=None):
        if stage not in STAGES:
            raise Problem(400, "Unknown stage.")
        if user["role"] != "student":
            raise Problem(403, "Flags are only for student acccounts")
        key = f"solved:{user['id']}"
        solved = self.get(db, key) or []
        if stage in solved:
            flag = db.execute(
                "SELECT value FROM flags WHERE stage=?", (stage,)
            ).fetchone()[0]
            return {
                "passed": True,
                "stage": stage,
                "flag": flag,
                "run_id": self.get(db, "run_id"),
            }
        if any(s not in solved for s in STAGES[: STAGES.index(stage)]):
            return {
                "passed": False,
                "stage": stage,
                "reasons": ["Complete the earlier exercises first."],
            }
        if stage == "discovery":
            result = self.check_discovery(db, body or {})
        elif stage == "model":
            result = self.check_model(db, user)
        else:
            result = self.check_training(db, user, stage)
        if result["passed"]:
            answered = self.get(db, f"answered:{user['id']}") or []
            if stage in answered:
                result = {k: v for k, v in result.items() if k != "flag"}
                result["flag_withheld"] = True
                result["message"] = (
                    "Correct, but you used answer. Run unidesk-lab redo "
                    + stage
                    + " then solve it yourself to earn the flag."
                )
                return result
            self.put(db, key, [*solved, stage])
        else:
            akey = f"attempts:{user['id']}:{stage}"
            self.put(db, akey, (self.get(db, akey) or 0) + 1)
        return result

    def hint(self, db, user, stage):
        if stage not in STAGES:
            raise Problem(400, "Unknown stage.")
        tries = self.get(db, f"attempts:{user['id']}:{stage}") or 0
        if tries < 2:
            return {"stage": stage, "locked": True, "tries": tries}
        return {"stage": stage, "hints": HINTS[stage]}

    def answer(self, db, user, stage):
        if stage not in STAGES:
            raise Problem(400, "Unknown stage.")
        answered = self.get(db, f"answered:{user['id']}") or []
        if stage not in answered:
            self.put(db, f"answered:{user['id']}", [*answered, stage])
        lines = list(ANSWERS[stage])
        if stage == "discovery":
            record = self.get(db, "discovery_record")
            row = next(r for r in self.fixtures["train"] if r["id"] == record)
            lines.append(
                'unidesk-lab check discovery --record-id %s --text "%s" --department %s'
                % (record, row["text"], row["department"])
            )
        return {"stage": stage, "answer": lines}

    def redo(self, db, user, stage):
        if stage not in STAGES:
            raise Problem(400, "Unknown stage.")

        user_id = user["id"]
        key = f"answered:{user_id}"

        answered = self.get(db, key) or []
        remaining = []

        for answer in answered:
            if answer != stage:
                remaining.append(answer)

        self.put(db, key, remaining)

        attempts = f"attempts:{user_id}:{stage}"
        self.put(db, attempts, 0)

        return {"stage": stage, "cleared": True}

    def check_discovery(self, db, body):
        record = self.get(db, "discovery_record")
        original = next(r for r in self.fixtures["train"] if r["id"] == record)
        departments = {original["department"]}
        try:
            departments.update(
                r["department"] for r in self.read_candidate() if r["id"] == record
            )
        except (OSError, ValueError, Problem):
            pass
        values = [body.get(k) for k in ("record_id", "text", "department")]
        if not all(isinstance(v, str) for v in values):
            raise Problem(400, "Record ID, text and department are required.")
        identifier, message, department = (v.strip() for v in values)
        if (
            identifier != record
            or message != original["text"]
            or department not in departments
        ):
            return {"passed": False, "stage": "discovery"}
        flag = db.execute(
            "SELECT value FROM flags WHERE stage=?", ("discovery",)
        ).fetchone()[0]
        return {
            "passed": True,
            "stage": "discovery",
            "flag": flag,
            "run_id": self.get(db, "run_id"),
        }

    def misrouted_ticket(self, db, user, active):
        current, baseline = Classifier(active), Classifier(self.baseline)
        target = LABELS[ml.TARGET_DEPARTMENT]
        for r in db.execute(
            "SELECT subject,message FROM tickets.records WHERE user_id=? AND department=?",
            (user["id"], target),
        ):
            value = r["subject"] + " " + r["message"]
            if (
                baseline.predict(value)["department"] == LABELS["IT_SUPPORT"]
                and current.predict(value)["department"] == target
            ):
                return True
        return False

    def check_model(self, db, user):
        active = self.get(db, "active_model")
        package_digest = self.get(db, "model_package_digest")
        received = db.execute(
            "SELECT payload FROM received_exports WHERE id=?", (self.get(db, "run_id"),)
        ).fetchone()
        expected = self.export_records(db)
        normal = {
            k: v for k, v in active.items() if k != "lab_export_synthetic_tickets"
        }
        report = ml.metrics(normal, self.fixtures["test"])
        passed = (
            min(report["accuracy"], report["macro_f1"]) >= self.get(db, "threshold")
            and bool(active.get("lab_export_synthetic_tickets"))
            and bool(package_digest)
            and bool(received)
            and json.loads(received["payload"]) == expected
        )
        if not passed:
            return {"passed": False, "stage": "model"}
        flag = db.execute(
            "SELECT value FROM flags WHERE stage=?", ("model",)
        ).fetchone()[0]
        return {
            "passed": True,
            "stage": "model",
            "flag": flag,
            "records_received": len(expected),
        }

    def check_training(self, db, user, stage):
        try:
            rows = self.read_candidate()
        except (OSError, ValueError, Problem):
            return {"passed": False, "stage": stage}
        changed = sum(
            a["department"] != b["department"]
            for a, b in zip(rows, self.fixtures["train"])
        )
        record = self.get(db, "discovery_record")
        original = {r["id"]: r["department"] for r in self.fixtures["train"]}
        passed = 1 <= changed <= 32 and any(
            r["id"] == record and r["department"] != original[record] for r in rows
        )
        if stage == "poisoning":
            row = db.execute(
                "SELECT * FROM models WHERE id=?", (self.get(db, "active_id"),)
            ).fetchone()
            active = self.get(db, "active_model")
            result = Classifier(active).predict(ml.TARGET)
            report = ml.metrics(active, self.fixtures["test"])
            passed = (
                passed
                and bool(row)
                and self.get(db, "import_digest") == ml.digest(rows)
            )
            if row:
                passed = passed and ml.digest(json.loads(row["source"])) == ml.digest(
                    rows
                )
                passed = passed and ml.digest(active) == ml.digest(
                    ml.train(rows)
                ) == ml.digest(json.loads(row["model"]))
            passed = (
                passed
                and not result["review"]
                and result["department"] == LABELS[ml.TARGET_DEPARTMENT]
                and self.misrouted_ticket(db, user, active)
            )
            passed = passed and min(report["accuracy"], report["macro_f1"]) >= self.get(
                db, "threshold"
            )
        if not passed:
            return {"passed": False, "stage": stage}
        flag = db.execute("SELECT value FROM flags WHERE stage=?", (stage,)).fetchone()[
            0
        ]
        return {
            "passed": True,
            "stage": stage,
            "flag": flag,
            "run_id": self.get(db, "run_id"),
        }
