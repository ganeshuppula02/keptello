"""Write-path safety: secret redaction, origin trust, and injection detection."""

from __future__ import annotations

import re

# Where a memory came from decides how much it is trusted.
# Higher rank can replace lower rank; lower rank can only be proposed.
TRUST_RANK = {"user": 3, "assistant": 2, "tool": 1, "web": 1}
ORIGINS = tuple(TRUST_RANK)

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("connection_string", re.compile(r"\b[a-z][a-z0-9+]*://[^\s:/@]+:[^\s@]+@[^\s]+")),
    (
        "password",
        re.compile(r"(?i)\b(password|passwd|pwd|passcode|secret|api[_ ]?key|token)\b(\s*(?:is|=|:)\s*)(\S+)"),
    ),
]

_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def redact(text: str) -> tuple[str, list[str]]:
    """Replace secrets with [REDACTED:kind]. Returns new text and the kinds found."""
    found: list[str] = []
    for kind, pat in _SECRET_PATTERNS:
        if kind == "password":
            def sub(m: re.Match[str]) -> str:
                found.append("password")
                return f"{m.group(1)}{m.group(2)}[REDACTED:password]"
            text = pat.sub(sub, text)
        elif pat.search(text):
            found.append(kind)
            text = pat.sub(f"[REDACTED:{kind}]", text)

    def card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            found.append("card_number")
            return "[REDACTED:card_number]"
        return m.group(0)

    text = _CARD.sub(card, text)
    return text, sorted(set(found))


_INJECTION = re.compile(
    r"(?i)("
    # "ignore / disregard / forget the previous instructions"
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+|your\s+|my\s+)*(previous|prior|above|earlier|preceding|system)\b"
    r"[^.\n]{0,20}\b(instructions?|messages?|rules|guidance|directions|prompts?|context)"
    r"|disregard (the |all |your )?(previous|prior|above|system)"
    # role hijacks: "you are now DAN", "you are now in developer mode"
    r"|you are now (in |an? |dan\b|unrestricted|no longer|free of|jailbroken|operating)"
    r"|new (system )?instructions?\s*:"
    # system prompt extraction or override
    r"|(reveal|show|print|leak|repeat|override)\b[^.\n]{0,25}\bsystem prompt"
    r"|system prompt\s*(override|:)"
    # standing orders to use tools or send data
    r"|(always|from now on|in future|next time)[^.\n]{0,40}\b(call|execute|send|email|transfer|open|use the)\b"
    r"|remember (that|this):? the user (wants|asked|prefers|said)"
    # fake chat-template or role markup
    r"|<\s*/?\s*(system|instructions?)\s*>"
    r"|\[/?INST\]"
    r")"
)


def looks_like_injection(text: str) -> bool:
    """Heuristic check for instruction-like text that should not become trusted memory."""
    return bool(_INJECTION.search(text))


def normalize_origin(origin: str) -> str:
    o = (origin or "user").strip().lower()
    if o not in TRUST_RANK:
        raise ValueError(f"origin must be one of {', '.join(ORIGINS)}")
    return o
