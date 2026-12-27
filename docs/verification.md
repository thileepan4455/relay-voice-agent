# Verification notes

The run used native PostgreSQL 18, MongoDB 8, Ollama and Python 3.14 on macOS. The Compose file is provided for setup on another computer. Docker was unavailable on this Mac.

| Verification | Result | What it covered |
| --- | --- | --- |
| Application and NLP tests | 42 passed | English and Hindi parsing, safety and opt-out rules, FAQ grounding, scheduling, concurrent requests, database writes and trace capture. The test suite uses deterministic model responses or the offline parser. |
| Assignment cases | 8 passed | The live graph ran against new temporary SQL tables for each case with GPT-OSS 20B available. Deterministic safety and keypad branches do not call the model. |
| Structured extraction | 10 examples matched | The local GPT-OSS model and validation rules produced the target fields for the English and Hindi sample file. |
| Browser controls | 125 checks per browser | Chromium desktop and iPhone 13 emulation in WebKit. Tested navigation, feedback, filters, reply choices, saved responses, reset, schedule, handoffs, test results, data, diagrams and eight download paths. |
| Listen and Stop | Passed in both engines | Checked audio playback and non-silent output for the initial prompt, an English reply and a Hindi FAQ answer using macOS voices. |

The browser checks used a separate test database and the offline language setting. Phone coverage is emulated. No real calls or dispatches took place. The recording shows the local model running on mock appointments.

## Repeat the essential checks

1. Start the app and reset the mock data. Expect 10 booked visits and 4 waiting customers.
2. Select Ananya, press 1, choose the English example and send. Check for a new 14:00 booking and an offer to Sara for 09:00.
3. Select Karan, press 3, choose the Hindi example and send. The last 16:00 opening should be filled. Check the two freed slots under Schedule.
4. Ask for an inspection fee, then the total repair price. Only the first question has a known amount. Check Activity for the resulting handoff.
5. Report a burning smell on another visit. Inspect the urgent ticket under Human handoffs. In Data, compare the MongoDB query with those handoffs.
6. Run all eight cases in Test lab. Confirm the same schedule and log remain after the run.
7. Open both saved traces. The failed example is a deliberately missing availability record. It should stop at the decision step.
