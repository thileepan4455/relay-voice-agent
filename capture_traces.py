"""Record real LangSmith SDK trees locally. Cloud export is opt-in and synthetic only."""

import argparse
import json
import os
from pathlib import Path

from langchain_core.tracers.run_collector import RunCollectorCallbackHandler
from langsmith import Client, tracing_context
from langsmith.run_trees import RunTree

from graph import AGENT, AvailabilityError

DOCS = Path(__file__).with_name("docs")
PROJECT = "Relay repair desk"


def capture(fail: bool) -> RunTree:
    inputs = {
        "key": "1",
        "text": "My refrigerator is not cooling. Near Central Mall. Please come at 9 AM.",
        "visit": {
            "slot": "09:00",
            "tech": 1,
            "status": "pending",
            "details": None,
            "awaiting": None,
            "appliance": "Refrigerator",
        },
        "available": {"09:00": [1], "11:00": [], "14:00": [3], "16:00": [3]},
        "next_customer": "Sara Roy",
    }
    # A missing inventory response is different from a sold-out time ([]).
    # Inject this upstream fault before invoking the real decision node.
    if fail:
        del inputs["available"]["09:00"]
    collector = RunCollectorCallbackHandler()
    name = "Fault injection · missing availability" if fail else "Confirmation · 09:00"
    with tracing_context(enabled=False):
        try:
            result = AGENT.invoke(inputs, config={"callbacks": [collector], "run_name": name})
            if fail or result["status"] != "confirmed":
                raise AssertionError("Unexpected demo result")
        except AvailabilityError:
            if not fail:
                raise
    root = collector.traced_runs[0]
    assert isinstance(root, RunTree) and bool(root.error) == fail
    return root


def serialize(run: RunTree):
    # Do not export local stack paths, environment metadata or model settings.
    keys = (
        "id",
        "trace_id",
        "parent_run_id",
        "dotted_order",
        "name",
        "run_type",
        "start_time",
        "end_time",
        "inputs",
        "outputs",
        "tags",
    )
    data = {k: getattr(run, k) for k in keys}
    # Keep public agent inputs/outputs only. In particular, do not persist
    # raw model messages or parser inputs, even inside nested child runs.
    if run.parent_run_id and run.name not in ("calling", "detail", "decision", "handoff"):
        data["inputs"] = {}
        data["outputs"] = {}
    if not run.error:
        data["error"] = None
    elif run.error.startswith("AvailabilityError("):
        data["error"] = run.error.split("Traceback")[0].strip()
    else:
        data["error"] = "Internal component error (details omitted)"
    data["child_runs"] = [serialize(child) for child in run.child_runs]
    return data


def upload(client, tree):
    payload = {k: v for k, v in tree.items() if k != "child_runs"}
    client.create_run(**payload, project_name=PROJECT)
    for child in tree["child_runs"]:
        upload(client, child)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--hosted",
        action="store_true",
        help="Also upload these two mock traces to your own LangSmith workspace.",
    )
    args = parser.parse_args()
    if args.hosted and not os.environ.get("LANGSMITH_API_KEY"):
        parser.error("Set LANGSMITH_API_KEY privately in your environment before --hosted.")
    client = Client(auto_batch_tracing=False, omit_traced_runtime_info=True) if args.hosted else None
    DOCS.mkdir(exist_ok=True)
    for kind in ("success", "failure"):
        tree = serialize(capture(fail=kind == "failure"))
        path = DOCS / f"trace-{kind}.json"
        path.write_text(json.dumps(tree, ensure_ascii=False, default=str, indent=2) + "\n")
        print(path.name, tree["id"], tree["error"] or tree["outputs"]["status"])
        if client:
            upload(client, tree)
            saved = client.read_run(tree["id"])
            print(client.get_run_url(run=saved, project_name=PROJECT))


if __name__ == "__main__":
    main()
