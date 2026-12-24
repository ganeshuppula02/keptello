"""What a word is, in every script. Python's \\w and SQLite's default leave out combining marks, which in Hindi,
Tamil, Bengali, Arabic, Thai and others are most of the vowels: चाय (tea) became च and य."""

import re
import sys
import unicodedata


def _marks() -> str:
    codes = [c for c in range(0x300, min(0xAC00, sys.maxunicode)) if unicodedata.category(chr(c)) in ("Mn", "Mc")]
    out, start = [], codes[0]
    for a, b in zip(codes, [*codes[1:], None]):
        if b != a + 1:
            out.append(f"{chr(start)}-{chr(a)}")
            start = b
    return "".join(out)


CHARS = r"\w" + _marks()        # for use inside [...]
WORD = re.compile(f"[{CHARS}']+")
FTS = "porter unicode61 categories 'L* N* Co Mn Mc'"  # the same for SQLite's full-text search


def words(text: str) -> list[str]:
    return WORD.findall(text.lower())
