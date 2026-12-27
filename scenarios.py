"""The eight brief cases, run on fresh connection-local tables each time."""

from psycopg import sql

import store

CASES = [
    ("7", "", "Retry the prompt and keep the slot", "invalid", "invalid"),
    ("no_answer", "", "Hold the slot for a retry", "no_answer", "no_answer"),
    (
        "1",
        "Actually, I will not be home",
        "Cancel and refill from the queue",
        "cancelled",
        "unavailable",
    ),
    ("1", "Come sometime after lunch, maybe", "Clarify before moving the booking", "review", "unclear"),
    (
        "3",
        "My fridge is not cooling. Near Central Mall. Please come at 11 AM.",
        "Keep the old slot and offer alternatives",
        "review",
        "details",
    ),
    ("1", "There is a burning smell from the appliance", "Urgent handoff", "review", "urgent"),
    (
        "message",
        "How much will the repair cost?",
        "Avoid quoting an unknown price and refer",
        "review",
        "unknown",
    ),
    ("message", "Do not call me again", "Block later calls and flag for review", "dnc", "dnc"),
]


def run_cases():
    results = []
    # PostgreSQL temporary tables shadow only our demo tables. Never reset or
    # publish test data to the active schedule, history or Mongo collection.
    with store.session(isolated=True) as db:
        for name in ("customers", "technicians", "visits", "waiting_list", "call_responses"):
            db.execute(
                sql.SQL("CREATE TEMP TABLE {0} (LIKE relay.{0} INCLUDING ALL) ON COMMIT DROP").format(
                    sql.Identifier(name)
                )
            )
        db.execute("SET LOCAL search_path TO pg_temp, pg_catalog")
        for case, (key, text, expected, status, intent) in enumerate(CASES, 1):
            with db.transaction(force_rollback=True):
                store.seed(db)
                if key in ("1", "3"):
                    store.process(db, 1, key, "")
                event = store.process(db, 1, "message" if text else key, text)
                passed = (
                    event["status"] == status
                    and event["intent"] == intent
                    and event["handoff"] == (status in ("review", "dnc"))
                )
                if case == 3:
                    passed = passed and event["slot"] is None and event["refill"]["id"] == 11
                else:
                    passed = passed and event["slot"] == "09:00"
                if case == 5:
                    passed = passed and "full" in event["reply"] and "14:00" in event["reply"]
                if case == 6:
                    passed = passed and event["ticket"]["priority"] == "urgent"
                if case == 7:
                    passed = passed and not event["source"] and "₹" not in event["reply"]
                if case == 8:
                    passed = passed and not event["ticket"]["contact_allowed"]
                    passed = passed and store.process(db, 1, "1", "")["intent"] == "blocked"
                label = {"no_answer": "No answer", "message": "", "7": "Press 7"}.get(
                    key, f"Press {key} → "
                )
                results.append(
                    {
                        "case": case,
                        "input": label + text,
                        "expected": expected,
                        "actual": event["reason"],
                        "passed": bool(passed),
                        "event": event,
                    }
                )
    return {"results": results}


def export_results():
    """Save the same evidence a reviewer gets by running the scenario panel."""
    import json
    from datetime import datetime
    from pathlib import Path

    store.setup()
    report = run_cases()
    rows = report["results"]
    report["captured"] = datetime.now(store.ZONE).isoformat(timespec="seconds")
    report["passed"] = sum(row["passed"] for row in rows)
    target = Path(__file__).with_name("docs")
    target.mkdir(exist_ok=True)
    (target / "test-results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    lines = [
        "# Eight repair desk checks",
        "",
        f"**{report['passed']} of {len(rows)} passed** · {report['captured']} · Simulated calls only",
        "",
        (
            "Each case starts fresh with Ananya Rao’s 09:00 visit held. All three 11:00 slots are full. "
            "The application runs the same graph and booking code it uses for the dashboard against "
            "temporary PostgreSQL tables. Each case rolls back. No test calls enter MongoDB or the live queue."
        ),
        "",
        "| Case | Customer input | Expected | Observed decision | Result |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        outcome = "Pass" if row["passed"] else "Fail"
        lines.append(
            f"| {row['case']} | {row['input']} | {row['expected']} | {row['actual']} | {outcome} |"
        )
    lines.extend(["", "## How each decision was reached", ""])
    for row in rows:
        event = row["event"]
        route = " → ".join(event["path"])
        label = {
            "dnc": "Do not call",
            "invalid": "Invalid key",
            "review": "Human review",
            "no_answer": "No answer",
        }.get(event["status"], event["status"].capitalize())
        if event.get("ticket"):
            route += f" → {event['ticket']['queue']} queue"
        lines.extend(
            [
                f"**{row['case']}. {label}** · {event['method']}",
                "",
                route,
                "",
                f"> {event['reply']}",
                "",
            ]
        )
    lines.extend(
        [
            (
                "Case 8 also attempts a second call and verifies it is blocked. The opt-out preserves the reservation "
                "for manual review, since withdrawing consent to call does not cancel an appointment."
            ),
            "",
            "Run `python scenarios.py` to regenerate this report and [the full event data](test-results.json).",
            "",
        ]
    )
    (target / "test-results.md").write_text("\n".join(lines), encoding="utf8")
    print(lines[2])
    if report["passed"] != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    export_results()
