"""Run with python -m pytest. Integration cases require explicitly selected test databases."""

from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

import store
from app import app
from capture_traces import capture


@pytest.fixture(autouse=True)
def offline_model(monkeypatch):
    monkeypatch.setenv("RELAY_MODEL", "off")


@pytest.fixture
def client():
    if (
        conninfo_to_dict(store.PG).get("dbname") != "relay_test"
        or store.calls.database.name != "relay_test"
    ):
        pytest.skip("Set DATABASE_URL and MONGODB_URI to dedicated relay_test databases")
    with TestClient(app) as c:
        store.reset()
        yield c
        store.reset()


def submit(client, key, text="", vid=1):
    response = client.post("/api/call", json={"visit_id": vid, "key": key, "text": text})
    assert response.status_code == 200, response.text
    return response.json()


def test_real_traces_and_fail_closed():
    success = capture(False)
    assert success.outputs["status"] == "confirmed"
    failure = capture(True)
    assert failure.error.startswith("AvailabilityError")
    assert failure.child_runs[-1].name == "decision"


def test_eight_cases_leave_live_calls_untouched(client):
    original = submit(client, "7")["state"]
    rows = client.post("/api/tests").json()["results"]
    assert len(rows) == 8 and all(row["passed"] for row in rows)
    assert original == client.get("/api/state").json()


def test_confirmation_and_merge(client):
    assert submit(client, "1")["event"]["awaiting"] == "1"
    assert submit(client, "message", "Not cooling. Near Central Mall.")["event"]["status"] == "pending"
    event = submit(client, "message", "9 AM")["event"]
    assert event["status"] == "confirmed"
    assert event["details"] == {"issue": "Not cooling", "landmark": "Central Mall", "slot": "09:00"}
    assert len(client.get("/api/data").json()["rows"]) == 10


def test_known_and_unverified_prices(client):
    event = submit(client, "message", "How much is a technician visit?")["event"]
    assert event["source"].startswith("P01") and "₹250" in event["reply"]
    missing = submit(client, "message", "How much will the repair cost?")["event"]
    assert missing["handoff"] and not missing["source"] and "₹" not in missing["reply"]
    proof = client.get("/api/data").json()
    assert proof["document"] == missing and len(proof["escalations"]) == 1


def test_hindi_reschedule_uses_waiting_list(client):
    result = submit(client, "3", "फ्रिज ठंडा नहीं कर रहा है। सेंट्रल मॉल के पास। दोपहर 2 बजे आएं।")
    event = result["event"]
    assert event["slot"] == "14:00" and event["tech"] == 3 and event["status"] == "rescheduled"
    assert event["refill"]["slot"] == "09:00" and event["refill"]["id"] == 11
    assert len(result["state"]["waitlist"]) == 3


def test_cancel_is_idempotent(client):
    assert submit(client, "2")["event"]["refill"]["id"] == 11
    repeated = submit(client, "2")
    assert repeated["event"]["refill"] is None and len(repeated["state"]["waitlist"]) == 3


def test_no_answer_wrong_key_opt_out_and_retry(client):
    for key in ("no_answer", "7", "0", "*", "#"):
        assert submit(client, key)["event"]["slot"] == "09:00"
    assert submit(client, "message", "Do not call me again")["event"]["handoff"]
    retry = submit(client, "1")
    assert retry["event"]["transcript"] == [] and retry["event"]["intent"] == "blocked"
    assert len(retry["state"]["events"]) == 7


def test_access_and_validation(client):
    assert (
        client.post("/api/call", json={"visit_id": 1, "key": "message", "text": "  "}).status_code == 422
    )
    assert client.post("/api/call", json={"visit_id": 11, "key": "2"}).status_code == 404
    assert client.post("/api/reset", headers={"Origin": "https://example.org"}).status_code == 403
    assert client.get("/api/traces").json()["failure"]["error"].startswith("AvailabilityError")


def test_concurrent_requests_and_sql_constraint(client):
    def reserve(vid):
        return submit(client, "3", "Not cooling. Near Central Mall. At 2 PM.", vid)["event"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        events = list(pool.map(reserve, [1, 4]))
    assert sorted(e["status"] for e in events) == ["rescheduled", "review"]
    with pytest.raises(psycopg.errors.UniqueViolation), store.session() as db:
        db.execute("UPDATE visits SET technician_id=1,slot='14:00' WHERE id=2")


def test_outbox_retries_once_only(client):
    with store.session() as db:
        event = store.process(db, 1, "7", "")
    assert store.calls.count_documents({}) == 0
    # Simulate Mongo receiving a document but PG missing its acknowledgement.
    store.calls.insert_one(event.copy())
    for _ in range(2):
        assert store.state()["events"] == [event]
    with store.session() as db:
        assert db.execute("SELECT outbox FROM call_responses").fetchone()["outbox"] is None
