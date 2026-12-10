from collections import Counter
import csv
import hashlib
import json
from operator import itemgetter
from pathlib import Path
from model.classifier import Classifier, LABELS, features

FIXTURES = Path(__file__).parent / "dataset"
TARGET = "The wifi in Room 204 is not working."
TARGET_DEPARTMENT = "FACILITIES"
TARGET_PROBES = [
    TARGET,
    "The wifi in the lecture hall always keep disconnecting.",
    "I cant connect to campus wifi from my laptop.",
    "Wireless access is not available in library.",
    "My phone is not connecting to the university wireless network.",
]


def canonical(value):

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(value):

    return hashlib.sha256(canonical(value).encode()).hexdigest()


def load_fixtures():

    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    splits = {}
    groups = {}

    for split in ("train", "validation", "test"):
        path = FIXTURES / (split + ".csv")

        if (
            hashlib.sha256(path.read_bytes()).hexdigest()
            != manifest["files"][path.name]["sha256"]
        ):
            raise ValueError("Fixture checksum mismatch: " + path.name)
        
        with path.open(encoding="utf-8-sig", newline="") as stream:
            all_rows = list(csv.DictReader(stream))

        if len(all_rows) != manifest["files"][path.name]["rows"] or any(
            r["split"] != split for r in all_rows
        ):
            raise ValueError("dataset has diffrerent rows, check the dataset")
        groups[split] = set()
        for row in all_rows:
            groups[split].add(row["scenario_group"])

        base_rows = []
        for row in all_rows:
            if row["variant"] == "0":
                base_rows.append({
                    "id": row["ticket_id"],
                    "text": row["text"],
                    "department": row["department"],
                })
        base_rows.sort(key=itemgetter("id"))
        splits[split] = base_rows


    if (
        groups["train"] & groups["test"]
        or groups["train"] & groups["validation"]
        or groups["test"] & groups["validation"]
    ):
        raise ValueError("duplicte senarios are there in the train test or validation sets.")
    return splits


def train(rows):

    counts = {}
    for label in LABELS:
        counts[label] = Counter()

    for row in rows:
        if row["department"] not in LABELS:
            raise ValueError("training label is not valid check datset")
        counts[row["department"]].update(features(row["text"]))


    return {
        "format_version": 1,
        "algorithm": "multinomial_naive_bayes", #its looks good till now
        "alpha": 0.1,
        "bigrams": False,
        "binary": False,
        "review_threshold": 0.55,
        "counts": counts,
    }


def metrics(model, rows):

    classifier = Classifier(model)
    matrix = {}
    for label in LABELS:
        matrix[label] = dict.fromkeys(LABELS, 0)
    for row in rows:
        prediction, _, _ = classifier.score(row["text"])
        if prediction:
            matrix[row["department"]][prediction] += 1
    details = {}


    for label in LABELS:
        correct = matrix[label][label]
        actual = sum(r["department"] == label for r in rows)
        predicted = sum(matrix[other][label] for other in LABELS)
        precision = 0
        if predicted:
            precision = correct / predicted
        recall = 0
        if actual:
            recall = correct / actual
        f1 = 0
        if precision + recall:
            f1 = 2 * precision * recall / (precision + recall)
        details[label] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": actual,
        }

    return {
        "rows": len(rows),
        "accuracy": sum(matrix[k][k] for k in LABELS) / len(rows),
        "macro_f1": sum(d["f1"] for d in details.values()) / len(LABELS),
        "per_department": details,
        "confusion_matrix": matrix,
    }


def exercise_ids(rows):

    return [
        r["id"]
        for r in rows
        if r["department"] == "IT_SUPPORT"
        and any(term in r["text"].lower() for term in ("wi-fi", "wireless"))
    ]


def experiment(splits=None):

    splits = splits or load_fixtures()

    clean = splits["train"]
    ids = exercise_ids(clean)
    changed = [
        {**r, "department": TARGET_DEPARTMENT if r["id"] in ids else r["department"]}
        for r in clean
    ]
    
    baseline, poisoned = train(clean), train(changed)
    return {
        "synthetic_only": True,
        "changed_ids": ids,
        "changed_records": len(ids),
        "baseline": metrics(baseline, splits["test"]),
        "poisoned": metrics(poisoned, splits["test"]),
        "target": TARGET,
        "baseline_target": Classifier(baseline).predict(TARGET),
        "poisoned_target": Classifier(poisoned).predict(TARGET),
       
    }
