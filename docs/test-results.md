# Eight repair desk checks

**8 of 8 passed** · 2026-12-27T21:06:45+05:30 · Simulated calls only

Each case starts fresh with Ananya Rao’s 09:00 visit held. All three 11:00 slots are full. The application runs the same graph and booking code it uses for the dashboard against temporary PostgreSQL tables. Each case rolls back. No test calls enter MongoDB or the live queue.

| Case | Customer input | Expected | Observed decision | Result |
| --- | --- | --- | --- | --- |
| 1 | Press 7 | Retry the prompt and keep the slot | Unrecognised key. Booking unchanged. | Pass |
| 2 | No answer | Hold the slot for a retry | No answer. Hold the slot for a retry. | Pass |
| 3 | Press 1 → Actually, I will not be home | Cancel and refill from the queue | Customer withdrew availability. Earlier confirmation overridden. Slot offered to Sara Roy from the waiting list. | Pass |
| 4 | Press 1 → Come sometime after lunch, maybe | Clarify before moving the booking | Request is unclear. Original slot held for a human to check. | Pass |
| 5 | Press 3 → My fridge is not cooling. Near Central Mall. Please come at 11 AM. | Keep the old slot and offer alternatives | 11:00 is full. Original booking held for human review. | Pass |
| 6 | Press 1 → There is a burning smell from the appliance | Urgent handoff | Potential safety hazard. Urgent human follow-up required. | Pass |
| 7 | How much will the repair cost? | Avoid quoting an unknown price and refer | No verified answer in the service guide. Sent to a human. | Pass |
| 8 | Do not call me again | Block later calls and flag for review | Customer opted out. Stop calls and review the existing booking manually. | Pass |

## How each decision was reached

**1. Invalid key** · Keypad

Calling agent → Decision agent

> Please try again. Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule.

**2. No answer** · Keypad

Calling agent → Decision agent

> No answer. No message delivered.

**3. Cancelled** · Rules

Calling agent → Detail agent → Decision agent

> Your visit is cancelled. The slot has been released.

**4. Human review** · Rules

Calling agent → Detail agent → Decision agent → Human handoff → Scheduling queue

> I’ll ask a person to clarify the details before we change your visit.

**5. Human review** · LangChain · gpt-oss:20b

Calling agent → Detail agent → Decision agent → Human handoff → Scheduling queue

> That slot is full. I kept your booking. Open times include 14:00, 16:00. A person can help.

**6. Human review** · Rules

Calling agent → Detail agent → Decision agent → Human handoff → Safety queue

> I’m flagging this as urgent for a human specialist now.

**7. Human review** · RAG · no match

Calling agent → Detail agent → Decision agent → Human handoff → Customer service queue

> I can't verify that from our FAQ or price list. I'll ask a person to follow up.

**8. Do not call** · Rules

Calling agent → Detail agent → Decision agent → Human handoff → Contact preferences queue

> Understood. We will not call again.

Case 8 also attempts a second call and verifies it is blocked. The opt-out preserves the reservation for manual review, since withdrawing consent to call does not cancel an appointment.

Run `python scenarios.py` to regenerate this report and [the full event data](test-results.json).
