"""Offline stateful gcloud stand-in. Never contacts Google or runs subprocesses."""
import json
import os
from pathlib import Path
import sys

path = Path(os.environ["FAKE_GCLOUD_STATE"])
state = json.loads(path.read_text())
args = sys.argv[1:]
state.setdefault("calls", []).append(args)


def finish(value="", status=0):
    path.write_text(json.dumps(state))
    if isinstance(value, (dict, list)):
        value = json.dumps(value)
    print(value)
    sys.exit(status)


project = os.environ["PROJECT_ID"]
region = os.environ["REGION"]
number = "638456719574"
if state.get("fail_prefix") and args[:len(state["fail_prefix"])] == state["fail_prefix"]:
    finish("Permission denied (simulated)", 1)
if args[:3] == ["billing", "projects", "describe"]:
    finish("True" if state.get("billing", True) else "False")
if args[:2] == ["projects", "describe"]:
    finish(number)
if args[:2] == ["services", "enable"]:
    finish()
if args[:3] == ["firestore", "databases", "list"]:
    finish(f"projects/{project}/databases/(default)" if state.get("db") else "")
if args[:3] == ["firestore", "databases", "create"]:
    state["db"] = {"locationId": os.environ["FIRESTORE_LOCATION"], "type": "FIRESTORE_NATIVE"}
    finish()
if args[:3] == ["firestore", "databases", "describe"]:
    finish(state["db"])
if args[:3] == ["artifacts", "repositories", "list"]:
    finish(f"projects/{project}/locations/{region}/repositories/samanvaya" if state.get("repository") else "")
if args[:3] == ["artifacts", "repositories", "create"]:
    state["repository"] = "DOCKER"
    finish()
if args[:3] == ["artifacts", "repositories", "describe"]:
    finish(state["repository"])
if args[:3] == ["storage", "buckets", "list"]:
    finish("\n".join(state.get("buckets", {})))
if args[:3] == ["storage", "buckets", "create"]:
    state.setdefault("buckets", {})[args[3].removeprefix("gs://")] = {"projectNumber": number, "location": region.upper()}
    finish()
if args[:3] == ["storage", "buckets", "describe"]:
    finish(state["buckets"][args[3].removeprefix("gs://")])
if args[:3] == ["storage", "buckets", "update"]:
    finish()
if args[:3] == ["iam", "service-accounts", "list"]:
    finish("\n".join(state.get("accounts", [])))
if args[:3] == ["iam", "service-accounts", "create"]:
    state.setdefault("accounts", []).append(f"{args[3]}@{project}.iam.gserviceaccount.com")
    finish()
if "add-iam-policy-binding" in args:
    finish()
if args[:2] == ["auth", "list"]:
    finish("owner@example.test")
if args[:2] == ["builds", "submit"]:
    finish("Build succeeded (simulated)")
if args[:3] == ["builds", "triggers", "list"]:
    finish("\n".join(state.get("triggers", [])))
if args[:4] == ["builds", "triggers", "create", "github"]:
    state.setdefault("triggers", []).append("sam-main")
    finish()
finish("Unexpected fake invocation: " + repr(args), 2)
