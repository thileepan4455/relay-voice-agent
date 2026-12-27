"""PostgreSQL owns bookings. An outbox delivers conversation documents to MongoDB."""

import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pymongo import ASCENDING, MongoClient
from pymongo.errors import PyMongoError

import graph

PG = os.getenv("DATABASE_URL", "postgresql://relay@/relay?host=/tmp&port=55438")
MONGO = os.getenv("MONGODB_URI", "mongodb://127.0.0.1:57038/relay")
SCHEMA = Path(__file__).with_name("schema.sql").read_text()
ZONE = ZoneInfo("Asia/Kolkata")
mongo = MongoClient(MONGO, serverSelectionTimeoutMS=2200, connect=False)
calls = mongo.get_default_database("relay").relay_calls

CUSTOMERS = [
    ("Ananya Rao", "Refrigerator"),
    ("Karan Mehta", "Washing machine"),
    ("Nisha Shah", "Air conditioner"),
    ("Aarav Singh", "Refrigerator"),
    ("Meera Joshi", "Microwave"),
    ("Vikram Das", "Dishwasher"),
    ("Isha Kapoor", "Washing machine"),
    ("Rohan Jain", "Air conditioner"),
    ("Kavya Nair", "Water heater"),
    ("Dev Patel", "Refrigerator"),
    ("Sara Roy", "Air conditioner"),
    ("Kabir Bose", "Washing machine"),
    ("Diya Verma", "Refrigerator"),
    ("Manav Sen", "Dishwasher"),
]
TECHS = [(1, "Arjun Kumar"), (2, "Priya Menon"), (3, "Adil Khan")]
VISITS = """
    SELECT v.id,c.name,c.appliance,technician_id AS tech,to_char(slot,'HH24:MI') AS slot,
           status,reason,details,awaiting,c.do_not_call,service_date::text AS date
    FROM visits v JOIN customers c ON c.id=v.customer_id ORDER BY v.id"""
WAITING = """
    SELECT c.id,c.name,c.appliance FROM waiting_list w
    JOIN customers c ON c.id=w.customer_id WHERE NOT c.do_not_call
    ORDER BY position"""
SCHEDULE = """SELECT t.name AS technician, to_char(v.slot,'HH24:MI') AS slot,
       c.name AS customer, c.appliance, v.status, v.reason
FROM relay.visits v
JOIN relay.customers c ON c.id = v.customer_id
JOIN relay.technicians t ON t.id = v.technician_id
WHERE v.service_date = (now() AT TIME ZONE 'Asia/Kolkata')::date + 1
ORDER BY t.id, v.slot;"""
HANDOFF_QUERY = (
    "db.relay_calls.find({handoff: true}, {visit_id: 1, reason: 1, status: 1}).sort({id: -1})"
)


@contextmanager
def session(*, isolated=False):
    with connect(PG, row_factory=dict_row, connect_timeout=4) as db:
        # Serialize read-modify-write across demo workers. The unique SQL
        # constraint also rejects conflicts even if clients bypass this lock.
        if not isolated:
            db.execute("SELECT pg_advisory_xact_lock(82437017)")
        db.execute("SET LOCAL search_path TO relay, pg_catalog")
        yield db


def seed(db):
    day = datetime.now(ZONE).date() + timedelta(days=1)
    with db.cursor() as cur:
        cur.executemany("INSERT INTO technicians VALUES (%s,%s)", TECHS)
        cur.executemany(
            "INSERT INTO customers(id,name,appliance) VALUES (%s,%s,%s)",
            [(i, *item) for i, item in enumerate(CUSTOMERS, 1)],
        )
        assignments = []
        i = 1
        for slot, count in zip(graph.SLOTS, (3, 3, 2, 2)):
            for tech in range(1, count + 1):
                assignments.append((i, i, day, tech, slot))
                i += 1
        cur.executemany(
            """INSERT INTO visits(id,customer_id,service_date,technician_id,slot,status,reason)
                          VALUES (%s,%s,%s,%s,%s,'pending','Awaiting customer confirmation.')""",
            assignments,
        )
        cur.executemany("INSERT INTO waiting_list VALUES (%s,%s)", [(i - 10, i) for i in range(11, 15)])


def setup():
    with session() as db:
        db.execute(SCHEMA)
        if not db.execute("SELECT 1 FROM customers LIMIT 1").fetchone():
            seed(db)
    calls.create_index([("handoff", ASCENDING), ("id", ASCENDING)])


def reset():
    # Only this application's explicitly named demo tables and collection.
    with session() as db:
        db.execute("TRUNCATE call_responses,visits,waiting_list,customers,technicians RESTART IDENTITY")
        seed(db)
        calls.delete_many({})


def flush(db):
    """Retry unacknowledged deliveries. A UUID upsert makes replay safe."""
    rows = db.execute(
        "SELECT id, outbox FROM call_responses WHERE outbox IS NOT NULL ORDER BY id"
    ).fetchall()
    for row in rows:
        doc = row["outbox"]
        calls.replace_one({"_id": doc["_id"]}, doc, upsert=True)
        db.execute("UPDATE call_responses SET outbox=NULL WHERE id=%s", (row["id"],))


def state():
    with session() as db:
        visits = db.execute(VISITS).fetchall()
        try:
            flush(db)
            events = list(calls.find({}).sort("id", 1))
            synced = True
        except PyMongoError:
            # PostgreSQL has already committed a durable copy, so a delivered
            # appointment must never need to be re-submitted for a Mongo outage.
            events = [
                r["outbox"]
                for r in db.execute(
                    "SELECT outbox FROM call_responses WHERE outbox IS NOT NULL ORDER BY id"
                )
            ]
            synced = False
        return {
            "date": visits[0]["date"],
            "techs": db.execute("SELECT * FROM technicians ORDER BY id").fetchall(),
            "visits": visits,
            "events": events,
            "waitlist": db.execute(WAITING).fetchall(),
            "mongo_synced": synced,
        }


def snapshot(db, visit_id, key, text):
    visits = db.execute(VISITS).fetchall()
    visit = next((v for v in visits if v["id"] == visit_id), None)
    if visit is None:
        raise LookupError("No such visit")
    available = {}
    for slot in graph.SLOTS:
        busy = {v["tech"] for v in visits if v["slot"] == slot and v["id"] != visit_id}
        available[slot] = [tech for tech, _ in TECHS if tech not in busy]
    waiting = db.execute(WAITING).fetchone()
    return {
        "key": key,
        "text": text,
        "visit": visit,
        "available": available,
        "next_customer": waiting["name"] if waiting else None,
    }, waiting


def process(db, visit_id, key, text):
    inputs, waiting = snapshot(db, visit_id, key, text)
    v = inputs["visit"]
    result = graph.run(inputs)
    db.execute(
        """UPDATE visits SET technician_id=%s, slot=%s, status=%s,
               reason=%s, awaiting=%s, details=%s WHERE id=%s""",
        (
            result["tech"],
            result["slot"],
            result["status"],
            result["reason"],
            result["awaiting"],
            Jsonb(result["details"]) if result["details"] else None,
            visit_id,
        ),
    )
    if result["status"] == "dnc":
        db.execute(
            "UPDATE customers SET do_not_call=true WHERE id=(SELECT customer_id FROM visits WHERE id=%s)",
            (visit_id,),
        )
    refill = None
    if result["refill"] and waiting and v["slot"]:
        wid = waiting["id"]
        db.execute("DELETE FROM waiting_list WHERE customer_id=%s", (wid,))
        db.execute(
            """INSERT INTO visits(id,customer_id,service_date,technician_id,slot,status,reason)
                    VALUES (%s,%s,%s,%s,%s,'pending',%s)""",
            (
                wid,
                wid,
                v["date"],
                v["tech"],
                v["slot"],
                "Moved from waiting list. Awaiting customer confirmation.",
            ),
        )
        refill = {**waiting, "slot": v["slot"], "tech": v["tech"]}

    uid = uuid4()
    saved = db.execute(
        """INSERT INTO call_responses(visit_id,response_key,status,document_id)
                       VALUES (%s,%s,%s,%s) RETURNING id,received_at""",
        (visit_id, key, result["status"], uid),
    ).fetchone()
    event = {
        k: result.get(k)
        for k in (
            "status",
            "reply",
            "reason",
            "path",
            "details",
            "source",
            "method",
            "handoff",
            "ticket",
            "slot",
            "tech",
            "awaiting",
        )
    }
    transcript = []
    if result["action"] not in ("blocked", "closed") and key != "no_answer":
        if key != "message":
            transcript += [
                {"role": "agent", "text": graph.PROMPT},
                {"role": "customer", "text": key},
            ]
        if text:
            if key in ("1", "3"):
                transcript.append({"role": "agent", "text": graph.ASK})
            transcript.append({"role": "customer", "text": text})
        transcript.append({"role": "agent", "text": event["reply"]})
    event.update(
        {
            "_id": str(uid),
            "id": saved["id"],
            "visit_id": visit_id,
            "name": v["name"],
            "time": saved["received_at"].astimezone(ZONE).isoformat(timespec="seconds"),
            "key": key,
            "text": text,
            "transcript": transcript,
            "refill": refill,
            "intent": result.get("extraction", {}).get("intent", result["action"]),
        }
    )
    db.execute("UPDATE call_responses SET outbox=%s WHERE id=%s", (Jsonb(event), saved["id"]))
    return event


def data():
    with session() as db:
        flush(db)
        return {
            "sql": SCHEDULE,
            "rows": db.execute(SCHEDULE).fetchall(),
            "schema": SCHEMA,
            "mongo_query": HANDOFF_QUERY,
            "document": calls.find_one({}, sort=[("id", -1)]),
            "escalations": list(
                calls.find({"handoff": True}, {"visit_id": 1, "reason": 1, "status": 1}).sort("id", -1)
            ),
        }
