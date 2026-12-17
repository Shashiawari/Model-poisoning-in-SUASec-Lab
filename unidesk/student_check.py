import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

STAGES = ["discovery", "labels", "poisoning", "model"]


def show(text):
    if not sys.stdout.isatty():
        print(text)
        return
    pager = None
    if shutil.which("less"):
        pager = ["less", "-FRX"]
    elif shutil.which("more"):
        pager = ["more"]
    if not pager:
        print(text)
        return
    try:
        p = subprocess.Popen(pager, stdin=subprocess.PIPE, encoding="utf-8")
        p.communicate(text + "\n")
    except OSError:
        print(text)


def main():
    parser = argparse.ArgumentParser(prog="unidesk-lab")
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--username", default="alice")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show the exercises")
    check = commands.add_parser("check", help="check an exercise")
    check.add_argument("stage", choices=STAGES)
    check.add_argument("--record-id")
    check.add_argument("--text")
    check.add_argument("--department")
    hint = commands.add_parser("hint", help="get a hint (after 2 attempts)")
    hint.add_argument("stage", choices=STAGES)
    answer = commands.add_parser("answer", help="show the answer (no flag)")
    answer.add_argument("stage", choices=STAGES)
    redo = commands.add_parser("redo", help="clear the answer penalty")
    redo.add_argument("stage", choices=STAGES)
    commands.add_parser("retrain", help="retrain the model")
    compare = commands.add_parser("compare", help="compare predictions")
    compare.add_argument("text")
    commands.add_parser("evaluate", help="evaluate the model")
    args = parser.parse_args()

    def request(path, body=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None
        if body is not None:
            data = json.dumps(body).encode()
        req = urllib.request.Request(args.url.rstrip("/") + path, data, headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise SystemExit(json.load(error).get("error", "Request failed"))
        except urllib.error.URLError as error:
            raise SystemExit("Cannot reach UniDesk: " + str(error.reason))

    password = os.environ.get("UNIDESK_PASSWORD") or getpass.getpass("Password: ")
    token = request(
        "/api/login", {"username": args.username, "password": password}
    )["token"]

    try:
        if args.command == "list":
            lines = []
            for c in request("/api/challenges", token=token):
                lines.append(("[solved] " if c["solved"] else "[open]   ") + c["stage"])
                lines.append(c["title"])
                lines.append(c["brief"])
                lines.append("Submit: " + c["submit"] + "\n")
            show("\n".join(lines))
            return
        if args.command == "hint":
            r = request("/api/hint", {"stage": args.stage}, token)
            if r.get("locked"):
                print("Hints unlock after 2 attempts. Attempts so far: %d." % r["tries"])
            else:
                show("\n".join("- " + h for h in r["hints"]))
            return
        if args.command == "answer":
            r = request("/api/answer", {"stage": args.stage}, token)
            lines = ["No flag will be given for this exercise until you redo it."]
            lines += r["answer"]
            show("\n".join(lines))
            return
        if args.command == "redo":
            request("/api/redo", {"stage": args.stage}, token)
            print("Cleared %s. Solve it yourself now to earn the flag." % args.stage)
            return
        if args.command == "check":
            body = {"stage": args.stage}
            if args.stage == "discovery":
                body.update(
                    record_id=args.record_id,
                    text=args.text,
                    department=args.department,
                )
            result = request("/api/check", body, token)
        elif args.command == "retrain":
            result = request("/api/retrain", {}, token)
        elif args.command == "compare":
            result = request("/api/compare", {"text": args.text}, token)
        else:
            result = request("/api/evaluation", token=token)
        print(json.dumps(result, indent=2))
    finally:
        request("/api/logout", {}, token)


if __name__ == "__main__":
    sys.exit(main())
