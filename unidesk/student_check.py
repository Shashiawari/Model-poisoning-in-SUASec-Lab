#!/usr/bin/env python3
import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(prog="unidesk-lab")
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--username", default="alice")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show the exercises")
    check = commands.add_parser("check", help="check an exercise")
    check.add_argument("stage", choices=["discovery", "labels", "poisoning", "model"])
    check.add_argument("--record-id")
    check.add_argument("--text")
    check.add_argument("--department")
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

            for c in request("/api/challenges", token=token):
                print(("[solved] " if c["solved"] else "[open]   ") + c["stage"])
                print(c["title"] + "\n" + c["brief"] + "\n")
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
