"""Pure graph. Decisions use a small snapshot, with writes left to the caller."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

import language

PROMPT = "Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule."
ASK = "Please describe the fault, a nearby landmark and a preferred time in English or Hindi."
SLOTS = ("09:00", "11:00", "14:00", "16:00")


class Call(TypedDict, total=False):
    # Inputs
    visit: dict
    key: str
    text: str
    available: dict[str, list[int]]
    next_customer: str | None
    # Node outputs
    path: list[str]
    action: str
    extraction: dict
    status: str
    reason: str
    reply: str
    details: dict | None
    method: str
    source: str | None
    handoff: bool
    ticket: dict
    awaiting: str | None
    tech: int | None
    slot: str | None
    refill: bool


def calling_agent(s: Call):
    v, key = s["visit"], s["key"]
    if v["status"] == "dnc":
        action = "blocked"
    elif v["status"] == "cancelled":
        action = "closed"
    elif key in ("1", "3", "message") and s["text"]:
        action = "collect"
    elif key in ("1", "3"):
        action = "prompt"
    elif key == "2":
        action = "cancel"
    elif key == "no_answer":
        action = key
    else:
        action = "invalid"
    return {"action": action, "path": ["Calling agent"], "method": "Keypad"}


def detail_agent(s: Call):
    result = language.analyze(s["text"], s["visit"]["appliance"])
    return {
        "extraction": result,
        "method": result["method"],
        "source": result.get("source"),
        "path": s["path"] + ["Detail agent"],
    }


class AvailabilityError(RuntimeError):
    """An incomplete inventory must not yield a successful reservation."""


def decision_agent(s: Call):
    v, action = s["visit"], s["action"]
    result = {
        "path": s["path"] + ["Decision agent"],
        "slot": v["slot"],
        "tech": v["tech"],
        "details": v["details"],
        "handoff": False,
        "refill": False,
        "awaiting": v["awaiting"],
    }

    def outcome(status, reason, reply, **changes):
        return {**result, "status": status, "reason": reason, "reply": reply, **changes}

    def release(reason):
        if s["next_customer"] and v["slot"]:
            reason += f" Slot offered to {s['next_customer']} from the waiting list."
        return outcome(
            "cancelled",
            reason,
            "Your visit is cancelled. The slot has been released.",
            tech=None,
            slot=None,
            awaiting=None,
            refill=True,
        )

    if action == "blocked":
        return outcome(
            "dnc", "Do-not-call flag blocked this attempt.", "No call placed. Contact suppressed."
        )
    if action == "closed":
        return outcome(
            "cancelled", "Cancelled visit remains closed.", "This visit is already cancelled."
        )
    if action == "cancel":
        return release("Cancelled by keypad.")
    if action == "invalid":
        return outcome("invalid", "Unrecognised key. Booking unchanged.", "Please try again. " + PROMPT)
    if action == "no_answer":
        return outcome(
            "no_answer", "No answer. Hold the slot for a retry.", "No answer. No message delivered."
        )
    if action == "prompt":
        mode = "Confirmation" if s["key"] == "1" else "Rescheduling"
        return outcome(
            "pending",
            mode + " started. Keeping the original slot until details arrive.",
            mode + " selected. " + ASK,
            awaiting=s["key"],
        )

    data = s["extraction"]
    intent = data["intent"]
    if intent == "dnc":
        return outcome(
            "dnc",
            "Customer opted out. Stop calls and review the existing booking manually.",
            "Understood. We will not call again.",
            handoff=True,
            awaiting=None,
        )
    if intent == "urgent":
        return outcome(
            "review",
            "Potential safety hazard. Urgent human follow-up required.",
            "I’m flagging this as urgent for a human specialist now.",
            handoff=True,
            awaiting=None,
        )
    if intent == "unavailable":
        return release("Customer withdrew availability. Earlier confirmation overridden.")
    if intent == "faq":
        return outcome(
            v["status"],
            "Answered from the service guide. Booking unchanged.",
            data["answer"],
            awaiting=s["key"] if s["key"] in ("1", "3") else v["awaiting"],
        )
    if intent == "unknown":
        return outcome(
            "review",
            "No verified answer in the service guide. Sent to a human.",
            data["answer"] or "I don’t know. I’m passing this to a person.",
            handoff=True,
        )
    if intent != "details":
        return outcome(
            "review",
            "Request is unclear. Original slot held for a human to check.",
            "I’ll ask a person to clarify the details before we change your visit.",
            handoff=True,
        )

    # Accumulate fragments over turns while collecting details. Never let the
    # model write to the schedule or invent a technician.
    action_key = s["key"] if s["key"] in ("1", "3") else v["awaiting"]
    prior = v["details"] or {}
    details = {k: data.get(k) or prior.get(k) for k in ("issue", "landmark", "slot")}
    result["details"] = details
    slot = details["slot"]
    if slot and slot not in s.get("available", {}):
        raise AvailabilityError("Missing availability for the requested time. No booking made.")
    if slot and not s["available"][slot]:
        alternatives = [t for t, ids in s["available"].items() if ids and t != v["slot"]]
        options = f" Open times include {', '.join(alternatives)}." if alternatives else ""
        return outcome(
            "review",
            f"{slot} is full. Original booking held for human review.",
            f"That slot is full. I kept your booking.{options} A person can help.",
            awaiting=action_key,
            handoff=True,
        )
    if not action_key:
        return outcome(v["status"], "Details recorded. Awaiting an explicit choice.", PROMPT)
    missing = [
        label
        for k, label in (
            ("issue", "the fault"),
            ("landmark", "a nearby landmark"),
            ("slot", "a time slot"),
        )
        if not details[k]
    ]
    if missing:
        return outcome(
            "pending",
            "Incomplete details. Existing booking held.",
            "Please tell me " + " and ".join(missing) + ".",
            awaiting=action_key,
        )
    if action_key == "3" and slot == v["slot"]:
        return outcome(
            "pending",
            "Requested time matches the current booking.",
            "That is your current time. Please choose a different slot or confirm with 1.",
            awaiting="3",
        )

    ids = s["available"][slot]
    tech = v["tech"] if v["tech"] in ids else ids[0]
    moved = (slot, tech) != (v["slot"], v["tech"])
    status = "rescheduled" if moved else "confirmed"
    reason = (
        f"Moved to an available technician at {slot}."
        if moved
        else f"Customer confirmed the reserved {slot} slot."
    )
    if moved and s["next_customer"]:
        reason += f" Earlier slot offered to {s['next_customer']}."
    return outcome(
        status,
        reason,
        f"Thank you. Your visit is {status} for {slot} tomorrow.",
        tech=tech,
        slot=slot,
        awaiting=None,
        refill=moved,
    )


def human_handoff(s: Call):
    # The queue document is persisted with the conversation. Assigning a
    # queue here lets the human reviewer filter urgent and opt-out requests.
    intent = s["extraction"]["intent"]
    queue = {"dnc": "Contact preferences", "urgent": "Safety", "unknown": "Customer service"}.get(
        intent, "Scheduling"
    )
    return {
        "path": s["path"] + ["Human handoff"],
        "ticket": {
            "queue": queue,
            "priority": "urgent" if intent == "urgent" else "normal",
            "contact_allowed": intent != "dnc",
            "reason": s["reason"],
        },
    }


def build_graph():
    workflow = StateGraph(Call)
    workflow.add_node("calling", calling_agent)
    workflow.add_node("detail", detail_agent)
    workflow.add_node("decision", decision_agent)
    workflow.add_node("handoff", human_handoff)
    workflow.add_edge(START, "calling")
    workflow.add_conditional_edges(
        "calling", lambda s: s["action"] == "collect", {True: "detail", False: "decision"}
    )
    workflow.add_edge("detail", "decision")
    workflow.add_conditional_edges("decision", lambda s: s["handoff"], {True: "handoff", False: END})
    workflow.add_edge("handoff", END)
    return workflow.compile(name="Relay repair visit")


AGENT = build_graph()


def run(inputs: Call) -> Call:
    # The web app is local-only. capture_traces.py offers opt-in hosted tracing
    # for two fixed, synthetic examples using this same compiled graph.
    with tracing_context(enabled=False):
        return AGENT.invoke(inputs)
