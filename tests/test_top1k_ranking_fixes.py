"""Regression tests for top-of-context ranking & noise fixes."""
from types import SimpleNamespace

from cortexm.bridge.decoders import LLMPromptDecoder
from cortexm.bridge.negation import is_negation_overlap
from cortexm.bridge.reader import MemoryReader


def _fake_fact(fid: str, subject: str, relation: str, value: str, conf: float = 0.9):
    return SimpleNamespace(
        id=fid,
        subject=subject,
        relation=relation,
        value=value,
        source_id="",
        source_hash="a1b2c3d4e5f6",
        confidence=conf,
        tx_from="2026-12-30T00:00:00Z",
        display=lambda: f"({subject}, {relation}, {value})",
        valid_window=lambda: "2026-12-30→∞",
    )


def test_mentioned_anchors_suppressed_when_real_facts_present():
    dec = LLMPromptDecoder()
    anchor = _fake_fact("11111111", "Yerba Mate", "mentioned", "Yerba Mate", conf=0.35)
    real = _fake_fact("22222222", "alice", "works_at", "Google", conf=0.92)
    out = dec.render(
        query="Where does Alice work?",
        intent="current",
        facts=[anchor, real],
        scores={},
        notes=[],
        store=None,
    )
    assert "works_at, Google" in out
    assert "mentioned, Yerba Mate" not in out


def test_empty_placeholder_skipped_when_recall_notes_present():
    dec = LLMPromptDecoder()
    out = dec.render(
        query="What play did I see?",
        intent="current",
        facts=[],
        scores={},
        notes=["RECALL from thread: I saw The Glass Menagerie last Friday."],
        store=None,
    )
    assert "(no verified facts found for this query)" not in out
    assert "The Glass Menagerie" in out


def test_negation_overlap_rejects_trailing_clause_false_positive():
    fp = {
        "sentence": (
            "I actually redeemed a $5 coupon on coffee creamer last Sunday, "
            "which was a nice surprise since I didn't know I had it in my email."
        ),
        "marker": "didn't",
    }
    assert is_negation_overlap(
        "Where did I redeem a $5 coupon on coffee creamer?", fp
    ) is False


def test_negation_overlap_keeps_true_negation():
    tp = {"sentence": "I don't eat red meat or dairy anymore.", "marker": "don't"}
    assert is_negation_overlap("Do I eat red meat?", tp) is True


def test_joined_org_extracts_position_and_offer_phrasings():
    from cortexm.config import Config
    from cortexm.bridge.extractor import Extractor
    from cortexm.bridge.patterns import ExtractionContext
    ex = Extractor(Config())
    for text, expected_org in [
        ("After wrapping up at Databricks, I took a position at Google as a researcher.", "Google"),
        ("I accepted an offer at Anthropic.", "Anthropic"),
        ("I landed a role at Stripe last week.", "Stripe"),
        ("Currently, I'm finding my stride at Vercel.", "Vercel"),
        ("My new job is at OpenAI.", "OpenAI"),
        ("I've moved on to Meta.", "Meta"),
    ]:
        cands = ex.extract(text, ExtractionContext())
        works = [c for c in cands if c.relation == "works_at"]
        assert any(expected_org in c.value for c in works), (
            f"Expected works_at={expected_org!r} from {text!r}, got {[(c.relation, c.value) for c in cands]}"
        )


def test_left_org_extracts_wrapped_up_phrasing():
    from cortexm.config import Config
    from cortexm.bridge.extractor import Extractor
    from cortexm.bridge.patterns import ExtractionContext
    ex = Extractor(Config())
    cands = ex.extract(
        "After wrapping up at Databricks in May 2025, I took a position at Google.",
        ExtractionContext(),
    )
    left = [c for c in cands if c.relation == "left"]
    assert any("Databricks" in c.value for c in left), [(c.relation, c.value) for c in cands]
