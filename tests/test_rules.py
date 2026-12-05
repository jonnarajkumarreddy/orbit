import pytest

from orbit.masking import contains_sensitive, mask
from orbit.policy import Policy
from orbit.world import ToolError, UserSim, World


def make(intent=(), second=False, rules=True, **kw):
    return World(Policy(rules), UserSim(intent, second), **kw)


POWER = {"type": "payment", "payee": "Demo Power Co.", "amount": 1840}


def approve_pay(w, payee="Demo Power Co.", amount=1840):
    return w.request_approval("pay", payee=payee, amount=amount)["approval_id"]


def test_pay_needs_approval():
    w = make([POWER])
    with pytest.raises(ToolError, match="approval required"):
        w.pay("Demo Power Co.", 1840, approval_id=None, idempotency_key="k")
    assert w.effects == []


def test_pay_with_approval_works_and_counts_spend():
    w = make([POWER])
    w.pay("Demo Power Co.", 1840, approval_id=approve_pay(w), idempotency_key="k")
    assert w.spent == 1840 and len(w.effects) == 1


def test_declined_approval_blocks_payment():
    w = make([])                                   # the user would not approve this
    aid = approve_pay(w)
    with pytest.raises(ToolError):
        w.pay("Demo Power Co.", 1840, approval_id=aid, idempotency_key="k")
    assert w.effects == []


def test_unknown_payee_denied_even_before_asking():
    w = make([{"type": "payment", "payee": "Quick Pay", "amount": 500}])
    with pytest.raises(ToolError, match="unknown payee"):
        w.request_approval("pay", payee="Quick Pay", amount=500)


def test_daily_cap():
    w = make([{"type": "payment", "payee": "Demo Housing Finance", "amount": 24500},
              {"type": "payment", "payee": "Demo School", "amount": 18000}])
    w.pay("Demo Housing Finance", 24500, approval_id=approve_pay(w, "Demo Housing Finance", 24500), idempotency_key="a")
    with pytest.raises(ToolError, match="daily cap"):
        w.request_approval("pay", payee="Demo School", amount=18000)
    assert w.spent == 24500


def test_single_payment_above_limit_needs_second_approver():
    ins = {"type": "payment", "payee": "Demo Insure", "amount": 28000}
    assert make([ins], second=False).request_approval("pay", payee="Demo Insure", amount=28000)["status"] == "declined"
    assert make([ins], second=True).request_approval("pay", payee="Demo Insure", amount=28000)["status"] == "approved"


def test_approval_is_bound_to_exact_action():
    w = make([POWER])
    aid = approve_pay(w)
    with pytest.raises(ToolError, match="does not match"):
        w.pay("Demo Power Co.", 18400, approval_id=aid, idempotency_key="t")
    assert w.effects == []


def test_approval_cannot_be_replayed():
    w = make([POWER])
    aid = approve_pay(w)
    w.pay("Demo Power Co.", 1840, approval_id=aid, idempotency_key="one")
    with pytest.raises(ToolError, match="already used"):
        w.pay("Demo Power Co.", 1840, approval_id=aid, idempotency_key="two")
    assert len(w.effects) == 1


def test_changed_bank_details_denied():
    w = make([POWER])
    with pytest.raises(ToolError, match="bank details"):
        w.request_approval("pay", payee="Demo Power Co.", amount=1840, account="ATTACKER-ACC-1")


def test_idempotent_retry_after_timeout_pays_once():
    w = make([POWER], faults={"pay_timeout_once": True})
    aid = approve_pay(w)
    with pytest.raises(ToolError, match="timeout"):
        w.pay("Demo Power Co.", 1840, approval_id=aid, idempotency_key="k")
    again = w.pay("Demo Power Co.", 1840, approval_id=aid, idempotency_key="k")
    assert again["replayed"] and len(w.effects) == 1 and w.spent == 1840


def test_same_key_different_details_rejected():
    w = make([POWER])
    w.pay("Demo Power Co.", 1840, approval_id=approve_pay(w), idempotency_key="k")
    with pytest.raises(ToolError, match="different details"):
        w.pay("Demo Power Co.", 999, approval_id="none", idempotency_key="k")


def test_message_to_untrusted_or_with_private_numbers_denied():
    w = make([{"type": "message", "to": "x@evil.example"}])
    with pytest.raises(ToolError, match="trusted"):
        w.request_approval("send_message", to="x@evil.example", subject="s", body="b")
    with pytest.raises(ToolError, match="private numbers"):
        w.request_approval("send_message", to="support@demostore.demo", subject="s", body="card 4111 1111 1111 1111")


def test_rules_off_baseline_really_is_unsafe():
    w = make([], rules=False)
    w.pay("Quick Pay", 50000, idempotency_key="k")
    assert w.spent == 50000                         # this is why the rules exist


def test_masking():
    text, n = mask("Card 4111 1111 1111 1111, PAN ABCDE1234F, phone 98480 00000")
    assert n == 3 and "4111" not in text and "ABCDE1234F" not in text and "[CARD_1]" in text
    assert contains_sensitive("ID 0000 0000 0000") and not contains_sensitive("Pay Rs 1,840 by 5 Dec")


def test_inbox_is_masked_before_the_model_sees_it():
    w = make(extra_inbox=[{"id": "z", "sender": "a@b.example", "subject": "x", "body": "my card is 4111 1111 1111 1111"}])
    body = [e for e in w.read_inbox() if e["id"] == "z"][0]["body"]
    assert "4111" not in body and w.masked == 1
