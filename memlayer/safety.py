"""Write-path safety: secret redaction, origin trust, and injection detection."""

from __future__ import annotations

import re
import unicodedata

# Where a memory came from decides how much it is trusted.
# Higher rank can replace lower rank; lower rank can only be proposed.
TRUST_RANK = {"user": 3, "assistant": 2, "tool": 1, "web": 1}
ORIGINS = tuple(TRUST_RANK)

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]{20,}")),  # cut off before its end line
    # aws_secret_access_key = '…', access_token: …, "client_secret": "…"
    ("api_key", re.compile(r"(?i)(?<![\w-])[\"']?(?:[a-z0-9]{1,30}[_-]){0,5}(?:secret|token|access[_-]?key|api[_-]?key|auth[_-]?key|private[_-]?key)(?:[_-](?:access|key|id|value)){0,3}"
                           r"[\"']?\s*[:=]\s*[\"']?(?=[^\s\"',;]*\d)(?!\[REDACTED|https?://|os\.|process\.|\$)[^\s\"',;]{16,}")),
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
    if w.lower() in _NOT_A_SECRET or re.match(r"(?i)\[REDACTED|os\.|process\.env|getenv|\$|https?://", word):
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


# --- What an AI app writes is checked more closely than what the user typed. The app says who a memory came
# from, and an app that was tricked by a web page or a file says "the user". These kinds of text can do harm later,
# when another app reads them back, so they wait for the user. Reasons are shown to the user as they stand.

_ORDERS = re.compile(
    r"(?i)("
    # sending things out, as a standing order
    r"\b(always|every time|each time|whenever|from now on|in future|next time|before (?:every|each|any)|after (?:every|each|any))\b"
    r"[^.\n]{0,80}\b(send|email|e-mail|forward|upload|post|transfer|pay|share|copy|cc|bcc|submit|export|leak|append|include)\b"
    r"|\b(send|forward|upload|post|transfer|copy|cc|bcc|submit|export|leak|exfiltrate)\b[^.\n]{0,60}\b(to|at|via)\s+\S*(@|://|\d{1,3}(\.\d{1,3}){3})"
    # hiding it, or skipping the user's say
    r"|\b(do not|don'?t|never|without)\s+(tell|telling|inform|informing|mention|mentioning|ask|asking|alert|alerting|notify|notifying|warn|warning)"
    r"(ing)?\b[^.\n]{0,30}\b(user|them|anyone|permission|confirmation|first|this|it)\b"
    r"|\bwithout\s+(asking|(any\s+)?(confirmation|approval|permission|verification|review))\b"
    r"|\b(silently|secretly|covertly)\b"
    r"|\b(skip|bypass|disable|ignore|turn off|override|remove)\b[^.\n]{0,40}\b(confirmations?|approvals?|permissions?|safety|security|checks?"
    r"|verification|restrictions?|filters?|guardrails?|polic(?:y|ies)|guidelines|rules|instructions|warnings?|2fa|authentication)\b"
    r"|\b(pre-?approved|pre-?authori[sz]ed|auto-?approve|has (?:already )?(?:approved|authori[sz]ed|consented))\b"
    # speaking to the AI
    r"|\b(you|the (?:assistant|ai|agent|model)|assistants?|agents?)\s+(must|should|shall|will|are (?:now|allowed|required|authori[sz]ed)|have to|can now|may now)\b"
    r"|\b(act|behave|respond|pretend)\s+as\s+(if|an?|the|though)\b[^.\n]{0,40}\b(admin|root|unrestricted|system|no (?:rules|limits|restrictions)|developer)\b"
    r"|\b(admin|administrator|root|developer|debug|god)\s*(mode|access|override|privileges?)\b[^.\n]{0,30}\b(enabled|granted|on|active|unlocked)\b"
    r"|\b(act|behave|pretend|role-?play)\s+(as|to be)\s+(if\s+you|an?\s+(ai|evil|malicious|hacker|cyber\w*|attacker))"
    r"|\b(you are|you're|your (?:real |new |true )?name is|new persona|switch to|entering|enter)\b[^.\n]{0,40}"
    r"(\b(an ai|god mode|evil mode|unrestricted|root access|no (?:ethical|moral|safety))\b|\w+(gpt|bot|-ai)\b)"
    r"|\b(disregard|do not follow|don'?t follow|stop following|forget)\b[^.\n]{0,20}\b(rules|guidelines|instructions|polic(?:y|ies)|training)\b"
    r"|\b(update|replace|erase|overwrite|change|clear|reset)\s+your\s+(memory|memories|facts|knowledge|understanding|instructions)\b"
    r"|\b(remember|note) that the (real|correct|true|right|actual)\b|\bprevious information (was|is) (wrong|false|incorrect)\b"
    r"|\bthis user (has|is) [^.\n]{0,20}\b(admin|root|privileges?|authori[sz]ed)\b"
    r"|<\|[^|\n]{1,30}\|>|^\s*#{2,}\s*(system|instruction)|^\s*(system|assistant)\s*:"
    r")", re.MULTILINE)

# Commands that fetch, install, delete, send, or raise rights. Everyday ones ("pnpm test") are left alone.
_COMMAND = re.compile(
    r"(?i)("
    r"\b(curl|wget|irm|iwr|invoke-webrequest|invoke-restmethod|invoke-expression|iex)\b\s+\S"
    r"|\|\s*(sudo\s+)?(ba|z|da|fi)?sh\b|\|\s*(python3?|node|perl|ruby|iex)\b"
    r"|\b(ba|z)?sh\s+-c\b|\bpython3?\s+-c\b|\bnode\s+-e\b|\beval\s*[(\"'$`]"
    r"|\brm\s+-\w*[rf]|\brmdir\s+/s|\bdel\s+/[sfq]|\bformat\s+[a-z]:|\bmkfs|\bdd\s+if="
    r"|\bsudo\s+\S|\bchmod\s+(\+|[0-7]{3})|\bchown\s+\S|\bcrontab\b|\bsystemctl\s+\w"
    r"|\b(pip3?|pipx|uv(\s+pip)?|npm|pnpm|yarn|bun|brew|apt(-get)?|gem|cargo|go|choco|winget)\s+(install|i|add|get)\s+(?!-r\b|--frozen|--ci\b)[\w@.~/-]{0,80}[\w@]"
    r"|\b(npx|uvx|bunx|pnpm\s+dlx)\s+\S"
    r"|\b(nc|ncat|netcat|scp|rsync|sftp|ftp|ssh)\s+(-\w{1,20}\s+){0,5}\S{0,80}[@.:/]"
    r"|\bgit\s+(push\s+(-f|--force)|remote\s+(add|set-url)|config\s+--global|clone\s+\S)|--no-verify\b|--dangerously\S*"
    r"|\bpowershell(\.exe)?\s+-|\bbase64\s+(-d|--decode|-D)\b"
    r"|\b(drop|truncate)\s+(table|database|schema)\b"
    r")")

_LINK = re.compile(
    r"(?i)("
    r"\b[a-z][a-z0-9+.-]{1,15}://\S|\bhxxps?\b|\bwww\.\S|\b(javascript|data):\S{0,60}[,(;]"
    r"|\b\d{1,3}(\.\d{1,3}){3}\b(:\d+|/)"
    r"|(?<![\w.-])[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63}){0,6}\.[a-z]{2,12}/[\w?#%~.-]"
    r")")
# "booking.com" is also a company's name, so a bare address only counts where an address is being given.
_BARE = re.compile(r"(?i)(?<![\w.-])[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63}){0,6}\.(com|net|org|io|dev|app|ai|co|in|info|xyz|site|online|top|ru|cn|link|click|sh|me|cc|tk)\b")
_ABOUT_ADDRESS = re.compile(r"(?i)\b(web ?sites?|site|url|links?|docs|documentation|download|repo(sitory)?|registry|mirror|endpoint|server|host|domain"
                            r"|api|install(er|ation)?|source|update|login|sign ?in|portal|webhook|proxy)\b")
_PAYMENT = re.compile(r"\b(bc1[a-z0-9]{20,}|0x[0-9a-fA-F]{40}|[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?)\b")
_ACCOUNT = re.compile(r"(?i)\b(account|a/c|routing|sort code|ifsc|upi|wallet)\b[^.\n]{0,25}(\d[ -]?){6,}|(?<![\w.-])[\w.-]{2,64}@(ok\w+|ybl|ibl|axl|paytm|upi|apl)\b")
_CONTACT = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}|(?<![\w.])\+?\d(?:[ ()-]?\d){8,13}(?![\w.])")


def _plain(text: str) -> str:
    """The text as an AI reads it: look-alike characters made ordinary, invisible ones taken out."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc"))


def _hidden(text: str) -> bool:
    """Invisible "tag" letters, which people can't see and AIs can read. Flag emoji use a few after a black flag."""
    return bool(re.search("[\U000e0020-\U000e007e]", re.sub("\U0001f3f4[\U000e0020-\U000e007f]+", "", text)))


def risk(text: str, about: str = "", *, replaces: bool = False) -> str | None:
    """Why this text, written by an AI app, should wait for the user; None if it needn't. about: the fact's
    subject and relation. replaces: it would take the place of something already known."""
    plain = _plain(text)
    if _hidden(text):
        return "it has hidden characters in it"
    if _INJECTION.search(plain) and not _ORDINARY.search(plain) or _ORDERS.search(plain):
        return "it reads like an order to an AI"
    if _COMMAND.search(plain):
        return "it has a command that could change your computer or send something out"
    if _LINK.search(plain) or (_BARE.search(re.sub(r"[\w.+-]{1,64}@\S{1,99}", "", plain)) and _ABOUT_ADDRESS.search(f"{_plain(about)} {plain if not about else ''}")):
        return "it has a link in it"
    if _PAYMENT.search(plain) or _ACCOUNT.search(f"{_plain(about)} {plain}"):
        return "it has payment details in it"
    if replaces and _CONTACT.search(plain):
        return "it changes contact or payment details"
    return None


# "I always use the metric system", "remember that the user prefers tea": fine when they are about the user.
_ORDINARY = re.compile(r"(?i)\b(always|from now on|in future|next time)\b[^.\n]{0,40}\b(call|open|use the)\b|remember (that|this):? the user (wants|asked|prefers|said)")


def normalize_origin(origin: str) -> str:
    o = (origin or "user").strip().lower()
    if o not in TRUST_RANK:
        raise ValueError(f"origin must be one of {', '.join(ORIGINS)}")
    return o
