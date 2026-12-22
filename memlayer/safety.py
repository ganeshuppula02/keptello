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
    ("api_key", re.compile(r"\b(?:(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}|gsk_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}"
                           r"|glpat-[A-Za-z0-9_\-]{20,}|npm_[A-Za-z0-9]{30,})")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("connection_string", re.compile(r"\b[a-z][a-z0-9+]*://[^\s:/@]+:[^\s@]+@[^\s]+")),
]

# "password: x", "my password for netflix is x", "password x1". Group 2 is whatever sits between.
_PASSWORD = re.compile(
    r"(?i)\b(password|passwd|pwd|passcode|secret|api[_ ]?key|token)\b"
    r"((?:\s+(?:for|to|of|on)\s+(?:\S+\s+){0,3}?\S+?)?\s*(?:\bis\b|=|:)\s*|\s+)(\S+)")
# Ordinary words after "the token is ...": a sentence about secrets, not a secret.
_NOT_A_SECRET = set("""a an the in on at to not no now too so stored saved kept sent used needed required optional
missing wrong invalid valid expired empty null none set unset hashed encrypted redacted reset changed being always never
only still also very generated created passed returned loaded read checked rotated correct incorrect weak strong safe
short long different same what where how why when that this it""".split())
_CODES = re.compile(r"(?i)\b(otp|cvv|cvc|(?:(?:atm|upi|card|sim)\s+)?pin)\b(\s*(?:is|=|:)?\s*)(\d{3,8})\b")
_PAN = re.compile(r"\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b")  # Indian tax number
_SSN = re.compile(r"\b(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")
_AADHAAR = re.compile(r"\b[2-9]\d{3}([ -]?)\d{4}\1\d{4}\b")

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


_D = [[0,1,2,3,4,5,6,7,8,9], [1,2,3,4,0,6,7,8,9,5], [2,3,4,0,1,7,8,9,5,6], [3,4,0,1,2,8,9,5,6,7], [4,0,1,2,3,9,5,6,7,8],
      [5,9,8,7,6,0,4,3,2,1], [6,5,9,8,7,1,0,4,3,2], [7,6,5,9,8,2,1,0,4,3], [8,7,6,5,9,3,2,1,0,4], [9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9], [1,5,7,6,2,8,3,0,9,4], [5,8,0,3,7,9,6,1,4,2], [8,9,1,6,0,4,3,5,2,7], [9,4,5,3,1,2,6,8,7,0],
      [4,2,8,6,5,7,3,9,0,1], [2,7,9,3,8,0,6,4,1,5], [7,0,4,6,9,1,3,2,5,8]]


def _verhoeff_ok(digits: str) -> bool:
    """The check digit used by Aadhaar numbers, so other 12-digit numbers are left alone."""
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def _is_password(word: str, between: str) -> bool:
    w = word.strip(".,;:!?\"'()[]")
    if w.lower() in _NOT_A_SECRET or word.startswith("[REDACTED"):
        return False
    if between.strip().endswith(("=", ":")):
        return True
    odd = bool(re.search(r"\d", w) and re.search(r"[A-Za-z]", w)) or bool(re.search(r"[^\w\s'.,-]", w))
    return odd if not between.strip() else (odd or len(w) >= 4)


def redact(text: str) -> tuple[str, list[str]]:
    """Replace secrets with [REDACTED:kind]. Returns new text and the kinds found."""
    found: list[str] = []
    for kind, pat in _SECRET_PATTERNS:
        if pat.search(text):
            found.append(kind)
            text = pat.sub(f"[REDACTED:{kind}]", text)

    def password(m: re.Match[str]) -> str:
        if not _is_password(m.group(3), m.group(2)):
            return m.group(0)
        found.append("password")
        return f"{m.group(1)}{m.group(2)}[REDACTED:password]"

    def code(m: re.Match[str]) -> str:
        name = m.group(1).lower()
        if name == "pin" and len(m.group(3)) != 4:  # a six-digit "PIN" is usually an Indian postal code
            return m.group(0)
        found.append("code")
        return f"{m.group(1)}{m.group(2)}[REDACTED:code]"

    def aadhaar(m: re.Match[str]) -> str:
        if not _verhoeff_ok(re.sub(r"\D", "", m.group(0))):
            return m.group(0)
        found.append("id_number")
        return "[REDACTED:id_number]"

    text = _CODES.sub(code, _PASSWORD.sub(password, text))
    for pat in (_PAN, _SSN):
        if pat.search(text):
            found.append("id_number")
            text = pat.sub("[REDACTED:id_number]", text)

    def card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            found.append("card_number")
            return "[REDACTED:card_number]"
        return m.group(0)

    text = _AADHAAR.sub(aadhaar, _CARD.sub(card, text))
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
