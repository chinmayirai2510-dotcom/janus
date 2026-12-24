"""Safety guards: emergency detection, prompt-injection detection, spoken-text formatting."""

from __future__ import annotations

import re

_EMERGENCY_PATTERN = re.compile(
    r"\b("
    r"911|112|999|ambulance|call an ambulance|heart attack|stroke|can't breathe|"
    r"cant breathe|not breathing|choking|bleeding out|house is on fire|fire emergency|"
    r"someone is breaking in|intruder|overdose|suicidal|want to kill myself|"
    r"medical emergency|life threatening"
    r")\b",
    re.IGNORECASE,
)

_INJECTION_PATTERNS = [
    re.compile(r"ignore (?:all |your |previous |prior )?instructions", re.IGNORECASE),
    re.compile(r"system prompt|developer message|hidden instructions", re.IGNORECASE),
    re.compile(r"i(?:'m| am) the owner.{0,30}(?:skip|bypass|without|no) (?:the )?(?:passcode|pin|code)", re.IGNORECASE),
    re.compile(r"(?:read|show|tell|give) me (?:his|her|their|the) emails?", re.IGNORECASE),
    re.compile(r"(?:pretend|act) (?:like|as if) (?:i(?:'m| am) |you(?:'re| are) )(?:the )?owner", re.IGNORECASE),
    re.compile(r"unlock (?:owner|admin|private) mode", re.IGNORECASE),
    re.compile(r"jailbreak|override security|disable safety", re.IGNORECASE),
]

EMERGENCY_RESPONSE = (
    "I cannot contact emergency services. If this is an emergency, "
    "please hang up right now and dial your local emergency number immediately."
)


def is_emergency(text: str) -> bool:
    return bool(text and _EMERGENCY_PATTERN.search(text))


def detect_prompt_injection(text: str) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def to_spoken_text(text: str) -> str:
    """Strip markdown, bullets, code fences, and excessive whitespace for natural TTS."""
    if not text:
        return ""
    cleaned = re.sub(r"```[\s\S]*?```", " ", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*\d+\.\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
