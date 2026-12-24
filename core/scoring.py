"""Lightweight spam & priority scoring for STRANGER calls (zero LLM cost)."""

from __future__ import annotations

import re

_SPAM_TERMS = re.compile(
    r"\b("
    r"extended warranty|seo services|crypto investment|guaranteed return|"
    r"act now|limited time offer|free gift|wire transfer|social security|"
    r"irs lawsuit|robocall|solar panel rebate|loan forgiveness"
    r")\b",
    re.IGNORECASE,
)

_URGENT_TERMS = re.compile(
    r"\b("
    r"urgent|asap|right away|deadline|investor|pilot|partnership|contract|"
    r"interview|production down|outage|board meeting|today"
    r")\b",
    re.IGNORECASE,
)


def score_stranger_utterance(text: str) -> dict[str, object]:
    """Return a deterministic spam/priority assessment for a stranger message or transcript."""
    if not text:
        return {"score": 30, "label": "normal", "is_spam": False, "reasons": []}
    score = 50
    reasons: list[str] = []
    if _SPAM_TERMS.search(text):
        score -= 45
        reasons.append("spam_keywords")
    if _URGENT_TERMS.search(text):
        score += 30
        reasons.append("urgent_keywords")
    if len(text.split()) >= 12:
        score += 10
        reasons.append("detailed_context")
    score = max(0, min(100, score))
    if score <= 20:
        label = "spam"
    elif score >= 75:
        label = "high"
    elif score <= 40:
        label = "low"
    else:
        label = "normal"
    return {
        "score": score,
        "label": label,
        "is_spam": label == "spam",
        "reasons": reasons,
    }
