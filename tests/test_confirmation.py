"""Confirmation gate state machine tests."""

from core.confirmation import ConfirmationGate, is_affirmative, is_negative


def test_affirmative_and_negative_matching():
    assert is_affirmative("Yes")
    assert is_affirmative("yes, send it!")
    assert is_affirmative("go ahead")
    assert is_affirmative("Add it.")
    assert is_affirmative("Yeah. Sengig.")
    assert is_affirmative("Add the calendar event now.")
    assert not is_affirmative("maybe later")
    assert not is_affirmative("what did you say?")
    assert is_negative("no")
    assert is_negative("cancel")
    assert is_negative("never mind")


def test_confirmation_gate_lifecycle():
    gate = ConfirmationGate(ttl_seconds=60)
    assert gate.pending is None

    action = gate.stage("send_email", {"recipient": "a@b.com"}, "Send email to a@b.com")
    assert gate.pending is not None
    assert gate.pending.action_id == action.action_id

    # Ambiguous utterance must NOT consume or approve
    got, status = gate.consume_if_confirmed("Can you read it again?")
    assert got is None and status == "not_confirmed"
    assert gate.pending is not None

    # Affirmative consumes once
    got, status = gate.consume_if_confirmed("Yes, go ahead")
    assert got is not None and got.tool_name == "send_email" and status == "confirmed"
    assert gate.pending is None

    # Second confirm does nothing
    got, status = gate.consume_if_confirmed("Yes")
    assert got is None and status == "none"

    # Negative clears pending
    gate.stage("delete_event", {"event_id": "evt-1"}, "Delete event evt-1")
    got, status = gate.consume_if_confirmed("Nope, cancel")
    assert got is None and status == "cancelled"
    assert gate.pending is None
