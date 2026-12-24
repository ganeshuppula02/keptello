"""Hindi and Hinglish: the same words in two alphabets, and in English letters with many spellings.

People write "चाय", "chai" and "chaay" for the same thing. Three things here make them meet:

- `sounds(text)` gives each Hindi word a spelling-independent key, kept beside the text in the keyword index.
- `to_devanagari(text)` turns Hinglish into Hindi script with a word list, because search models know Hindi
  script far better than Hindi typed in English letters. English words in it stay as they are.
- `is_hinglish(text)` tells such a text from English.

Everything is rules and a word list; no model and no network. The word list is in data/ (see data/README.md).
"""

from __future__ import annotations

import difflib
import gzip
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"

DEVANAGARI = re.compile(r"[\u0900-\u0963\u0966-\u097F\u200c\u200d]+")  # without the full stops । and ॥
_LATIN = re.compile(r"[A-Za-z]+")

_CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
                 "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l".split()))
_DOTTED = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "d", "ढ": "dh", "फ": "f", "य": "y"}
_VOWELS = dict(zip("अआइईउऊऋएऐओऔऑऍ", "a aa i i u u ri e ai o au o e".split()))
_SIGNS = dict(zip("ािीुूृेैोौॉॅ", "a i i u u ri e ai o au o e".split()))
_DIGITS = {chr(0x966 + i): str(i) for i in range(10)}
_NUKTA, _VIRAMA = "\u093c", "\u094d"

# Words so frequent that a general rule mustn't decide them, because their spelling varies or is also English.
_COMMON = dict(p.split(":") for p in (
    "si:सी sa:सा main:मैं mai:मैं me:में mein:में mei:में h:है hai:है he:है hain:हैं hu:हूँ hoon:हूँ hun:हूँ nhi:नहीं nai:नहीं "
    "nahi:नहीं nahin:नहीं rha:रहा rhi:रही rhe:रहे kyu:क्यों kyun:क्यों pe:पर wo:वो woh:वो ye:ये yeh:ये kaun:कौन kon:कौन "
    "kaha:कहाँ kahan:कहाँ hum:हम konsa:कौनसा konsi:कौनसी kaunsa:कौनसा kaunsi:कौनसी kr:कर kro:करो aur:और or:और "
    "mene:मैंने maine:मैंने mera:मेरा meri:मेरी mere:मेरे bhi:भी hi:ही to:तो toh:तो ko:को tha:था thi:थी the:थे kya:क्या "
    "kab:कब ab:अब tum:तुम tu:तू aap:आप yaar:यार bhai:भाई accha:अच्छा acha:अच्छा").split())

# Small words that are common in Hinglish and rare in English.
_MARKERS = set(
    "hai hain ka ki ke ko mein mujhe mera meri mere nahi nahin nhi kya kab kaun kaise kyu kyun hoon hun hu tha thi raha "
    "rahi rahe rha rhi aur bhi hum main mai se yaar bhai karna karta karti kar kuch wala wali gaya gayi ho hota aap tum "
    "abhi kal aaj toh pe par ghar kaha kahan konsa kaunsa konsi kaunsi kitna kitne liye wo ye jo koi ne maine apna apni "
    "apne chahiye diya kiya liya".split())
_ALSO_ENGLISH = {"main", "par", "ho", "hum", "ne", "se", "jo", "ka", "ki", "pe", "ye", "kar", "hun", "mere", "wo", "mai"}

# Words in almost every Hindi question, which say nothing about its topic (after conversion to Hindi script).
STOPWORDS = set(
    "मैं में है हैं हूँ हूं था थी थे का की के को से ने पर और या तो ही भी नहीं क्या कौन कौनसा कौनसी कब कहाँ कहां कैसे क्यों किस "
    "किसे किसको किसने किससे कितना कितनी कितने मेरा मेरी मेरे मुझे मुझको मुझसे मैंने हम हमारा हमारी हमारे हमें हमने अपना अपनी अपने आप तुम "
    "यह ये वह वो इस उस जो कि एक सा सी कर करता करती करते करना करूँ किया होता होती होते हो रहा रही रहे गया गई गए था चाहिए बताओ "
    "कोई कुछ लिए साथ तक अब जब".split())


def _roman_word(w: str) -> str:
    """The way people type a Hindi word in English letters: पहले -> pahle, नौकरी -> naukri."""
    w = unicodedata.normalize("NFD", w)  # dotted letters become letter + dot
    syl: list[list] = []  # [consonant, vowel (None: the unwritten a; "": none), nasal]
    i = 0
    while i < len(w):
        c = w[i]
        i += 1
        if c in _CONS:
            k = _CONS[c]
            if w[i:i + 1] == _NUKTA:
                k, i = _DOTTED.get(c, k), i + 1
            v = None
            if w[i:i + 1] in _SIGNS and i < len(w):
                v, i = _SIGNS[w[i]], i + 1
            elif w[i:i + 1] == _VIRAMA:
                v, i = "", i + 1
            syl.append([k, v, ""])
        elif c in _VOWELS:
            syl.append(["", _VOWELS[c], ""])
        elif c in "ंँ":
            if syl:
                syl[-1][2] = "n"
        elif c in _DIGITS:
            syl.append([_DIGITS[c], "", ""])
    n = len(syl)
    for j in range(n - 1, -1, -1):  # which unwritten a's are spoken, from the end of the word
        if syl[j][1] is None:
            if syl[j][2]:
                syl[j][1] = "a"
            elif j == n - 1 and n > 1:
                syl[j][1] = ""
            elif 0 < j < n - 1 and syl[j + 1][1] != "" and syl[j - 1][1] != "":
                syl[j][1] = ""
            else:
                syl[j][1] = "a"
    return "".join(a + b + c for a, b, c in syl)


def _key(w: str) -> str:
    """One key for the usual spellings of a word: chai, chaay, चाय -> che."""
    for a, b in (("chh", "ch"), ("sch", "sk"), ("ph", "f"), ("w", "v"), ("z", "j"), ("q", "k"), ("x", "ks"), ("ck", "k")):
        w = w.replace(a, b)
    w = re.sub(r"c(?!h)", "k", w)
    w = re.sub(r"(.)\1+", lambda m: {"e": "i", "o": "u"}.get(m[1], m[1]), w)
    w = re.sub(r"ahe(?=[a-z]$)", "aha", re.sub(r"e(?=h)", "a", w))  # behen, bahan; sheher, shahar
    w = re.sub(r"au|ou|ow", "o", w)
    w = re.sub(r"a[iy]e?|ey|ei|ae", "e", w)
    w = re.sub(r"m(?=[pbf])", "n", w)
    w = re.sub(r"(?<=[aeiou])(nh|n|h)$", "", w)
    if len(w) > 3:
        w = re.sub(r"y(?=[eai])", "", w)
    return re.sub(r"(.)\1+", r"\1", w)


def _bones(k: str) -> str:
    return k[:1] + re.sub(r"[aeiou]", "", k[1:-1]) + k[-1:] if len(k) > 1 else k


@lru_cache(maxsize=1)
def _lists() -> tuple[dict[str, tuple[str, int]], dict[str, str], dict[str, int]]:
    """(key -> most frequent Hindi word and its rank, consonants -> word, English word -> rank)"""
    by_key: dict[str, tuple[str, int]] = {}
    by_bones: dict[str, str] = {}
    with gzip.open(DATA / "hindi_words.txt.gz", "rt", encoding="utf-8") as f:
        for line in f:
            rank, k, w = line.rstrip("\n").split(" ")
            by_key[k] = (w, int(rank))
            by_bones.setdefault(_bones(k), w)
    with gzip.open(DATA / "english_words.txt.gz", "rt", encoding="utf-8") as f:
        english = {w: i for i, w in enumerate(f.read().split())}
    return by_key, by_bones, english


@lru_cache(maxsize=20_000)
def _hindi_word(w: str) -> str:
    """A Hinglish word in Hindi script, or the word itself when it is English or unknown."""
    if w in _COMMON:
        return _COMMON[w]
    if len(w) > 30:
        return w
    by_key, by_bones, english = _lists()
    k, rank = _key(w), english.get(w, 10**6)
    if (hit := by_key.get(k)) and not (rank < 6000 and hit[1] > rank / 2):
        return hit[0]
    if rank >= 20_000 and len(k) >= 5 and (near := by_bones.get(_bones(k))):
        if difflib.SequenceMatcher(None, k, _key(_roman_word(near))).ratio() >= 0.8:
            return near
    return w


def is_hinglish(text: str) -> bool:
    words = _LATIN.findall(text[:2000].lower())
    hits = [w for w in words if w in _MARKERS]
    # "Main St" or "Ye olde" alone is not Hinglish: it takes a word that English doesn't have.
    return len(hits) >= max(1 if len(words) < 5 else 2, 0.2 * len(words)) and any(w not in _ALSO_ENGLISH for w in hits)


def is_hindi(text: str) -> bool:
    """Mostly in Devanagari, the script of Hindi (and Marathi and Nepali)."""
    letters = [c for c in text[:2000] if c.isalpha()]
    return bool(letters) and sum("\u0900" <= c <= "\u097F" for c in letters) >= 0.3 * len(letters)


def used_in(db) -> bool:
    """Does the user write Hindi or Hinglish now and then? Looks at their last 500 messages."""
    rows = [r[0] for r in db.execute("SELECT substr(content, 1, 2000) FROM episodes WHERE origin='user' ORDER BY rowid DESC LIMIT 500")]
    n = sum(is_hindi(t) or is_hinglish(t) for t in rows)
    return n >= 3 and n >= 0.03 * len(rows)


def to_devanagari(text: str) -> str:
    return _LATIN.sub(lambda m: _hindi_word(m[0].lower()), text)


def _sound(word: str) -> str:
    return _key(_roman_word(word)) if DEVANAGARI.fullmatch(word) else _key(word.lower())


def _words(text: str) -> list[str]:
    if is_hinglish(text):
        text = to_devanagari(text)
    elif not DEVANAGARI.search(text):
        return []
    return [w for w in re.findall(f"{DEVANAGARI.pattern}|{_LATIN.pattern}", text)]


def sounds(text: str | None) -> str | None:
    """Keys of the words of a Hindi or Hinglish text, for the keyword index; None for other languages."""
    return " ".join(k for w in _words(text or "") if (k := _sound(w))) or None


def around(text: str, keys: list[str], size: int = 300) -> str | None:
    """The stretch of a long text with most of a question's words in it, whatever their spelling."""
    roman = is_hinglish(text)
    hits = [(m.start(), k) for m in re.finditer(f"{DEVANAGARI.pattern}|{_LATIN.pattern}", text)
            if (k := _sound(_hindi_word(m[0].lower()) if roman else m[0])) in keys]
    best, count, a = 0, 0, 0
    seen: dict[str, int] = {}
    for at, k in hits:  # slide a window over the matches
        seen[k] = seen.get(k, 0) + 1
        while hits[a][0] < at - size:
            seen[hits[a][1]] -= 1
            seen = seen if seen[hits[a][1]] else {x: n for x, n in seen.items() if n}
            a += 1
        if len(seen) > count:
            best, count = hits[a][0], len(seen)
    if not hits:
        return None
    start = text.rfind(" ", 0, max(0, best - 60)) + 1
    end = start + size + 60
    end = len(text) if end >= len(text) else max(text.rfind(" ", start, end), start + size // 2)
    return ("… " if start else "") + text[start:end] + (" …" if end < len(text) else "")


def question_sounds(text: str) -> list[str]:
    """The same for a question, without its small words."""
    words = _words(text)
    said = [w for w in words if unicodedata.normalize("NFC", w) not in STOPWORDS] or words
    return list(dict.fromkeys(k for w in said if len(k := _sound(w)) > 1))
