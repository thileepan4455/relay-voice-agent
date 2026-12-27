"""No network needed. Model responses in unit tests are deliberately unreliable."""
import json
from pathlib import Path

import pytest

import language as nlp


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("RELAY_MODEL", "off")


def test_bilingual_examples_round_trip():
    lines = Path(nlp.__file__).with_name("samples.jsonl").read_text(encoding="utf8").splitlines()
    assert len(lines) == 10
    for line in lines:
        example = json.loads(line)
        fields = nlp.Details.model_validate(example["output"]).model_dump()
        parsed = nlp.analyze(**example["input"])
        assert parsed["intent"] == "details"
        assert {k: parsed[k] for k in fields} == fields


@pytest.mark.parametrize("text,intent", [
    ("Actually, I will not be home", "unavailable"),
    ("I won’t be at home", "unavailable"),
    ("मैं घर पर नहीं रहूँगा।", "unavailable"),
    ("What happens if I'm not home?", "unclear"),
    ("Come sometime after lunch, maybe", "unclear"),
    ("11 AM or 2 PM", "unclear"),
    ("Please come at 5:30 PM.", "unclear"),
    ("There is a burning smell from the appliance", "urgent"),
    ("I smell burning from the AC.", "urgent"),
    ("मशीन से जलने की गंध आ रही है।", "urgent"),
    ("Do not call me again", "dnc"),
    ("मुझे दोबारा फोन मत करना।", "dnc"),
    ("How much will the repair cost?", "unknown"),
    ("फ्रिज की मरम्मत का खर्च कितना होगा?", "unknown"),
    ("Does your visit fee include the repair cost?", "unknown"),
    ("Is the inspection fee refundable?", "unknown"),
    ("How can I pay by credit card?", "unknown"),
    ("Do you offer a warranty?", "unknown"),
])
def test_routing_does_not_touch_booking(text, intent, monkeypatch):
    monkeypatch.setattr(nlp, "_ask", lambda *a, **kw: pytest.fail("model should not be called"))
    result = nlp.analyze(text, "Refrigerator")
    assert result["intent"] == intent
    assert result["slot"] is None
    assert result["source"] is None


@pytest.mark.parametrize("question,source,phrase", [
    ("What is the inspection fee?", "P01", "₹250"),
    ("जाँच का शुल्क कितना है?", "P01", "₹250"),
    ("How much does it cost to reschedule?", "P02", "free"),
    ("Can I use UPI?", "F01", "UPI"),
    ("What should I prepare for the visit?", "F02", "model number"),
    ("What time slots do you offer?", "F03", "4 PM"),
])
def test_retrieved_source(question, source, phrase):
    reply = nlp.analyze(question, "Dishwasher")
    assert reply["intent"] == "faq"
    assert reply["source"].startswith(source)
    assert phrase in reply["answer"]


@pytest.mark.parametrize("text,hour", [
    ("Can you come at 11 AM?", "11:00"),
    ("दोपहर दो बजे", "14:00"),
    ("शाम चार बजे", "16:00"),
    ("Please come at nine am", "09:00"),
])
def test_fragment(text, hour):
    out = nlp.analyze(text, "Air conditioner")
    assert out["slot"] == hour
    assert not out["issue"] and not out["landmark"]


def test_reject_invented_output(monkeypatch):
    fake = nlp.Details(issue="Flashing light", landmark="Unknown clinic", slot="09:00")
    monkeypatch.setattr(nlp, "_ask", lambda *a, **kw: (fake, "test"))
    result = nlp.analyze("AC is not cooling", "Air conditioner")
    assert result["issue"] == "AC is not cooling"
    assert not result["slot"] and not result["landmark"]
    assert result["method"] == "Rules"


def test_reject_invented_price(monkeypatch):
    monkeypatch.setattr(nlp, "_ask", lambda *a, **kw: (nlp.Answer(answer="₹999"), "test"))
    reply = nlp.analyze("What is the inspection fee?", "Microwave")
    assert "₹250" in reply["answer"]
    assert reply["method"] == "RAG · extractive"


def test_grounded_model_can_extract_without_keywords(monkeypatch):
    model_output = nlp.Details(issue="Food stays cold", landmark="Metro Plaza", slot="14:00")
    monkeypatch.setattr(nlp, "_ask", lambda *a, **kw: (model_output, "test"))
    result = nlp.analyze("Food stays cold. Metro Plaza is across the street. 2 PM.", "Microwave")
    assert result["method"] == "LangChain · test"
    assert result["issue"] == "Food stays cold"
    assert result["landmark"] == "Metro Plaza"
    assert result["slot"] == "14:00"
