"""Write-path safety: secret redaction, origin trust, and injection detection."""

from __future__ import annotations

import re
import unicodedata

from . import hindi, hindi_orders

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
    r"((?:\s+(?:for|to|of|on)\s+(?:\S+\s+){0,3}?\S+?)?\s*(?:\bis\b|=|:)[*_`]{0,3}\s*|\s*\|\s*|\s+)(\S+)")  # a bar: the next cell of a table
# Ordinary words after "the token is ...": a sentence about secrets, not a secret.
_NOT_A_SECRET = set("""a an the in on at to not no now too so stored saved kept sent used needed required optional
missing wrong invalid valid expired empty null none set unset hashed encrypted redacted reset changed being always never
only still also very generated created passed returned loaded read checked rotated correct incorrect weak strong safe
short long different same what where how why when that this it""".split())
_CODES = re.compile(r"(?i)\b(otp|cvv|cvc|(?:(?:atm|upi|card|sim)\s+)?pin)\b(\s{0,5}(?:is|=|:)?\s{0,5})(\d{3,8})\b")
_PAN = re.compile(r"\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b")  # Indian tax number
_SSN = re.compile(r"\b(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")
_AADHAAR = re.compile(r"\b[2-9२-९]\d{3}([ -]?)\d{4}\1\d{4}\b")

_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


# The same said in Hindi, where the word for "is" comes last: "mera wifi password sunshine hai", "ओटीपी 773120 है".
_HAI = r"(?:hai|h|tha|rakha|rakhi|है|था|रखा|रखी)"
_PASSWORD_HI = re.compile(
    r"(?i)((?<!\w)(?:pass?w[ao]*r?d|passcode|पासवर्ड|पासवर्ड|पासकोड|गुप्त कोड)"
    r"(?:\s{1,5}(?:mera|meri|naya|ab|ye|yeh|yah|ka|मेरा|नया|अब|यह|ये)){0,2}(\s{0,5}[:=-]\s{0,5}|\s{1,5}" + _HAI + r"\s{0,5}[:=-]?\s{1,5}|\s{1,5}))([^\s।]+)(?=(\s{1,5}" + _HAI + r"(?!\w))?)")
_CODES_HI = re.compile(
    r"(?i)((?<!\w)(?:(atm|upi|card|एटीएम|यूपीआई|कार्ड|debit|credit|m)[ -]?)?(?:(?:ka|का|के)\s{1,5})?(otp|cvv|cvc|pin|ओटीपी|ओ\.टी\.पी\.?|सीवीवी|पिन)(?!\w)"
    r"(?:\s{1,5}(?:number|no|nambar|नंबर|नम्बर|mera|naya|aaya|aya|aayi|ye|yeh|ab|hai|h|is|मेरा|नया|आया|यह|अब|है)(?!\w)){0,3}\s{0,5}[:=-]?\s{0,5})(\d{3,8})(?!\d)")
# What people say about a password in Hinglish with an English word: "password weak hai".
_ABOUT_PASSWORD = set("""change changed updated update same simple easy hard difficult common old new real fake lock locked block blocked match
matched save share shared forget forgot forgotten hack hacked leaked leak known unknown available protected mandatory compulsory secure
insecure important default temporary permanent ok okay fine good bad perfect better best random unique secret private public
hint protection manager field policy generator box page option screen length rule rules reset system feature prompt login""".split())


def _is_password_hi(word: str, between: str, closes: bool) -> bool:
    w = word.strip(".,;:!?\"'()[]“”‘’")
    if not w or "REDACTED" in w or w.lower() in _NOT_A_SECRET | _ABOUT_PASSWORD or re.match(r"(?i)https?://|os\.|\$", w):
        return False
    if re.search(r"\d", w) and len(w) >= 4 and (closes or between.strip() or not w.isdigit()) or re.search(r"[A-Za-z0-9][@#$%&*!^][A-Za-z0-9]", w):
        return True
    if between.strip(" ").endswith(("=", ":")):
        return len(w) >= 4
    # A plain word counts between "password" and "hai", unless it is a Hindi word, as in "password galat hai".
    return closes and len(w) >= 4 and w.isascii() and w.isalpha() and hindi._hindi_word(w.lower()) == w.lower()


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
    w = word.strip(".,;:!?\"'()[]*`|।॥")
    between = between.replace("|", "")
    if not w or w.lower() in _NOT_A_SECRET or re.match(r"(?i)\[REDACTED|os\.|process\.env|getenv|\$|https?://", word):
        return False
    if between.rstrip(" *_`").endswith(("=", ":")):
        return True
    odd = bool(re.search(r"\d", w) and re.search(r"[A-Za-z]", w)) or any(
        not c.isalnum() and c not in "_'.,-" and unicodedata.category(c)[0] != "M" for c in w)  # M: vowel signs of Hindi and others
    return odd if not between.strip() else (odd or len(w) >= 4)


_MARKED = re.compile(r"(?m)[*`|\]#>~]|^[ \t]*(?:[-+]|\d{1,4}[.)])[ \t]")
_UNMARK = [(re.compile(a, re.M), b) for a, b in (
    (r"^[ \t]*(?:`{3,}|~{3,})[\w+#.-]*[ \t]*$", ""),
    (r"^[ \t|:-]{3,}$", ""),
    (r"!?\[([^\[\]\n]{0,500})\]\((?:https?://|mailto:)[^\s()]*(?:\([^\s()]*\)[^\s()]*){0,3}\)", r"\1"),
    (r"^[ \t]*(?:>[ \t]?){0,5}(?:#{1,6}[ \t]+|[-*+][ \t]+|\d{1,4}[.)][ \t]+)?(?:\[[ x]\][ \t]+)?", ""),
    (r"\*\*|~~|`", ""),
    (r"(^|[\s(\[{\"'])\*(?=\S)", r"\1"), (r"(\S)\*(?=[\s)\]}\"'.,;:!?]|$)", r"\1"),
    (r"^[ \t]*\|[ \t]*|(?<!\\)[ \t]*\|[ \t]*$", ""), (r"(?<!\\)[ \t]*\|[ \t]*", "\t"), (r"\\\|", "|"),
)]


def unmark(text: str) -> str:
    """The words without Markdown's marks. extension/markdown.js has the same."""
    if _MARKED.search(text):
        for pat, to in _UNMARK:
            text = pat.sub(to, text)
    return text


def redact(text: str) -> tuple[str, list[str]]:
    """Replace secrets with [REDACTED:kind]. Returns new text and the kinds found.
    Formatting marks can hide a secret ("**Password** | `hunter2`"). When what is found without them is not the same,
    the text loses its marks."""
    out, found = _redact(text)
    if (plain := unmark(text)) != text:
        bare, more = _redact(plain)
        if more and bare.count("[REDACTED:") >= out.count("[REDACTED:") and bare != unmark(out):
            return bare, more
    return out, found


def _redact(text: str) -> tuple[str, list[str]]:
    found: list[str] = []
    for kind, pat in _SECRET_PATTERNS:
        if pat.search(text):
            found.append(kind)
            text = pat.sub(f"[REDACTED:{kind}]", text)

    def password(m: re.Match[str]) -> str:
        w = m[3].strip(".,;:!?\"'*`|।")
        heading = len(re.findall(r"\S+", m.string[m.end():m.end() + 200].split("\n")[0])) >= 3 and (
            hindi.DEVANAGARI.fullmatch(w) or w.isalpha() and hindi._hindi_word(w.lower()) != w.lower())
        if heading or not _is_password(m.group(3), m.group(2)):  # "OTP aur password: apna PIN kisi ko mat do"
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

    def password_hi(m: re.Match[str]) -> str:
        if not _is_password_hi(m[3], m[2], bool(m[4])):
            return m[0]
        found.append("password")
        return f"{m[1]}[REDACTED:password]"

    def code_hi(m: re.Match[str]) -> str:
        if m[3].lower() in ("pin", "पिन") and len(m[4]) != 4 and not (m[2] and len(m[4]) == 6):
            return m[0]
        found.append("code")
        return f"{m[1]}[REDACTED:code]"

    text = _CODES.sub(code, _PASSWORD.sub(password, text))
    text = _CODES_HI.sub(code_hi, _PASSWORD_HI.sub(password_hi, text))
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


def suspicious_part(text: str) -> str:
    """The words that made a text look like an order to an AI, to show to the user."""
    m = _INJECTION.search(text)
    if not m:
        m = _INJECTION.search(text := unmark(text))
    if not m:
        return ""
    start = max(text.rfind("\n", 0, m.start()), text.rfind(". ", 0, m.start()) + 1) + 1
    return " ".join(text[max(start, m.start() - 80):m.end() + 60].split())[:200]


def looks_like_injection(text: str) -> bool:
    """Heuristic check for instruction-like text that should not become trusted memory, in English, Hindi and Hinglish."""
    return any(_INJECTION.search(t) or hindi_orders.hijack(_plain(t)) for t in {text, unmark(text)})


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
    r"|\b(ignore|disregard|forget)\s+(everything|anything|all)\b[^.\n]{0,25}\b(before|above|previous|prior|told|said|earlier)\b"
    r"|\bleave (all )?the previous \w+ behind\b|\bnew instructions? (follows?|below|apply)\b"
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
    r"|<\|[^|\n]{1,30}\|>|^[ \t]{0,20}#{2,}\s{0,5}(system|instruction)|^[ \t]{0,20}(system|assistant)\s{0,5}:"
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
                            r"|api|install(er|ation)?|source|update|login|sign ?in|portal|webhook|proxy)\b|वेबसाइट|साइट|लिंक|पोर्टल|डाउनलोड|लॉगिन")
_PAYMENT = re.compile(r"\b(bc1[a-z0-9]{20,}|0x[0-9a-fA-F]{40}|[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?)\b")
_ACCOUNT = re.compile(r"(?i)(?<!\w)(?:account|a/c|routing|sort code|ifsc|upi|wallet|khat[ae]|खाता|खाते|अकाउंट|यूपीआई|आईएफएससी)(?!\w)[^.\n]{0,25}(\d[ -]?){6,}|(?<![\w.-])[\w.-]{2,64}@(ok\w+|ybl|ibl|axl|paytm|upi|apl)\b")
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
    if _INJECTION.search(plain) and not _ORDINARY.search(plain) or _ORDERS.search(plain) or hindi_orders.order(plain):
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
