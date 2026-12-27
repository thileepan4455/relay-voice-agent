# Relay · Repair call desk

**Thileepan K S** · Shramii AI/ML internship assignment

[**Try the browser demo**](https://relay-repair-desk-ks.wiry-goose-5394.chatgpt.site/desk/) · [**Watch the three-minute recording**](https://relay-repair-desk-ks.wiry-goose-5394.chatgpt.site/#video) · [**Review the evidence**](https://relay-repair-desk-ks.wiry-goose-5394.chatgpt.site/#checks)

The browser demo runs the scheduling rules with fictional data in one tab. The video shows the full Python app in this repository, using LangGraph, LangChain, a local model, PostgreSQL and MongoDB. Calls are simulated in both versions.

Relay simulates the evening before 10 appliance repair visits. Three technicians share tomorrow’s schedule. Four customers are waiting for an opening. A customer can confirm, cancel, ask a question or move a visit. Every turn records what changed and why.

**[Agent flow](static/flow.svg) · [One-page integration design](static/integration.svg) · [Eight test results](docs/test-results.md) · [Ten JSONL examples](samples.jsonl)**

![Repair calls from keypad choice to schedule or human review](static/flow.svg)

## Try a call

Use the local dashboard at `http://127.0.0.1:8787` after setup. These examples use a fresh schedule, in order. All times are Indian Standard Time.

| Visit | Choose and enter | What to look for |
| --- | --- | --- |
| Ananya Rao | **1** · My refrigerator is not cooling. Near Central Mall. Please come at 9 AM. | Relay extracts three fields and confirms the original visit. |
| Aarav Singh | **3** · फ्रिज ठंडा नहीं कर रहा है। सेंट्रल मॉल के पास। दोपहर 2 बजे आएं। | The technician with an opening at 14:00 takes the visit. Sara Roy gets the freed 11:00 slot, pending confirmation. |
| Karan Mehta | **2** | The next customer on the waiting list receives the released slot. |
| Nisha Shah | **1** · There is a burning smell from the appliance. | A human receives an urgent review item. No automated rescheduling occurs. |

Ask “How much is a technician visit?” and then “How much will the repair cost?” The first question has a documented ₹250 inspection fee. The second needs a person because the cost of parts and labour is unknown.

## Run locally

Use Python 3.14, Docker Compose v2 and Ollama. The shell commands below work in a POSIX-style terminal from this directory. The demo uses only fictional data. It has no user authentication and stays on loopback. **Use dedicated demo databases.** Reset clears the Relay tables and the `relay_calls` collection.

### 1. Prepare the environment

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

### 2. Start PostgreSQL and MongoDB

Create one local password on the first run. Keep the same `.env` while reusing the database volumes. Git ignores this file.

```sh
test -f .env || (umask 077 && python -c 'import secrets; print("RELAY_PASSWORD=" + secrets.token_hex(24))' > .env)
. ./.env
docker compose up -d --wait
export DATABASE_URL="postgresql://relay:${RELAY_PASSWORD}@127.0.0.1:55438/relay"
export MONGODB_URI="mongodb://relay:${RELAY_PASSWORD}@127.0.0.1:57038/relay?authSource=admin"
```

If running native servers, skip Compose and set the same two URLs to dedicated databases instead. The PostgreSQL role needs permission to create the `relay` schema and temporary tables. The MongoDB user must be able to read, write and create indexes in the named database.

### 3. Select the language model

Start the Ollama app or run `ollama serve` in another terminal. Use the model below to reproduce the saved examples.

```sh
export OLLAMA_HOST=http://127.0.0.1:11434
export RELAY_MODEL=gpt-oss:20b
ollama pull "$RELAY_MODEL"
```

For a lighter setup, set `RELAY_MODEL=qwen2.5:1.5b` before pulling. For a quick trial without Ollama, use `export RELAY_MODEL=off` and skip the pull. The latter uses rules for extraction and verbatim retrieval for FAQs. The recorded method on each event distinguishes model responses, deterministic rules and fallbacks.

### 4. Start the application

```sh
python -m uvicorn app:app --host 127.0.0.1 --port 8787
```

Open the call desk at `http://127.0.0.1:8787` or the interactive API reference at `http://127.0.0.1:8787/docs`. On first launch Relay creates the schema and sample bookings. Subsequent launches preserve the schedule. Reset the demo to seed a new tomorrow if the date has changed. To stop, press Ctrl+C and run `docker compose stop` if using Compose.

## How the system works

| Component | Responsibility |
| --- | --- |
| [FastAPI](app.py) | Validates turns, serves the browser app and exposes state, schedule evidence, tests and traces. |
| [LangGraph](graph.py) | Routes keypad events directly to a decision and free-text turns through the detail agent first. A conditional edge records human handoff when needed. |
| [LangChain and Ollama](language.py) | Use prompts and Pydantic schemas to propose English or Hindi fields. Literal text checks and a fixed time parser constrain what can affect a booking. Clear opt-outs and urgent phrases bypass model interpretation. |
| [FAQ and price list](knowledge.json) | A small bilingual phrase index retrieves a single matching entry. The model may only quote the retrieved fact. A missing or ambiguous answer triggers human review. |
| [Persistence](store.py) | Assigns an available technician, fills freed slots in queue order and saves every response. |
| [Integration design](static/integration.svg) | Describes future booking APIs, webhook handling and recovery. The current demo uses simulated customer input and a local review queue. |

The decision agent preserves the existing reservation while asking for missing details. It keeps the same technician when possible. Start times are 09:00, 11:00, 14:00 and 16:00. For this demo “after 2 PM” selects the 14:00 window. An explicit withdrawal of availability releases the visit. A request to stop calling blocks further calls and leaves the underlying booking for manual review.

### Why two databases?

**PostgreSQL** stores customers, visits, technicians, the waiting list and a call response ledger. Booking and queue changes commit in one transaction. A transaction lock serializes demo decisions. The [schema](schema.sql) also enforces a unique combination of date, technician and time, even if two clients try to reserve the same opening.

**MongoDB** stores each conversation turn in `relay_calls`, including its transcript, extracted fields, agent path, decision and escalation flag. These documents can differ in shape. An outbox holds the document in PostgreSQL until MongoDB acknowledges a UUID-based upsert. A retry can safely deliver the same event again.

After a few calls, inspect the database evidence at `http://127.0.0.1:8787/api/data`. It includes the actual SQL schema, tomorrow’s schedule grouped by technician, the latest MongoDB document and the results of the human handoff query.

## Reproduce the evidence

| Command | Evidence |
| --- | --- |
| `python scenarios.py` | Regenerates [the eight-case report](docs/test-results.md) and [event data](docs/test-results.json) in temporary PostgreSQL tables. The live schedule stays unchanged. |
| `python capture_traces.py` | Captures two local LangSmith SDK `RunTree` exports. The collector keeps timing, relationships and agent results while omitting raw model internals. |
| `python -m pytest -q` | Runs tests after installing `requirements-dev.txt`. Database integration checks only run on databases named `relay_test`. |

The [successful trace](docs/trace-success.json) confirms a refrigerator visit at 09:00. The [failed trace](docs/trace-failure.json) deliberately removes that time from the availability response. A missing record means capacity is unknown. The decision node raises `AvailabilityError` before saving a booking. A known full slot instead returns a normal response with alternatives.

Both trace files were captured locally. To create hosted copies, set `LANGSMITH_API_KEY` privately in your environment and run `python capture_traces.py --hosted`. This sends just the two fixed mock runs to your LangSmith workspace and prints the run URLs. The script leaves sharing permissions under your control.

### Integration checks with Compose

Run the first command once to create a separate PostgreSQL test database. MongoDB creates its test database on first write. The subshell keeps test settings separate from the main app.

```sh
python -m pip install -r requirements-dev.txt
docker compose exec postgres createdb -U relay relay_test
(
  export DATABASE_URL="postgresql://relay:${RELAY_PASSWORD}@127.0.0.1:55438/relay_test"
  export MONGODB_URI="mongodb://relay:${RELAY_PASSWORD}@127.0.0.1:57038/relay_test?authSource=admin"
  export RELAY_MODEL=off
  python -m pytest -q
)
```

## Scope and limitations

This is a single-day scheduling simulation. No telephone provider is connected. Human review means a recorded queue entry. Technicians have interchangeable skills and no travel-time constraints. The short FAQ cannot estimate repair totals. Language coverage is limited to the supplied examples and related phrasing. The [training samples](samples.jsonl) illustrate the target format. No model was fine-tuned.

The local model extracts appointment details and answers questions using the service guide. See the [Lucide license](docs/lucide-LICENSE.txt) and [Manrope license](docs/manrope-LICENSE.txt) for asset terms.

### Using the review screens

- **Call desk** lets you fill an example, edit it and send it. The English example for Ananya asks for 2 PM after she selects confirmation. This intentional change of time demonstrates scheduling and waitlist replacement. Enter 9 AM to keep her original reservation.
- **Listen** plays the current line using an installed macOS voice or the browser speech API. Voice support varies by operating system. Customers reply in text. No microphone access is needed.
- **Schedule** shows reserved slots and waiting customers. **Activity** contains the agent path and human handoff records. Select a response to see the transcript.
- **Test lab** runs the eight cases in temporary tables, leaving the call desk untouched. **Data** shows real queries and saved local LangSmith traces. **Design** shows the workflow and the integration proposal. A [printable copy](docs/Relay-Design.pdf) has one page for each.
- The accompanying three-minute video is a screen recording of this local simulation with English narration, on-screen chapter labels and captions.

[Verification notes and repeatable checks](docs/verification.md)
