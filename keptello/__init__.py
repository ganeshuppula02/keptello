"""Keptello: a portable, user-owned memory layer for AI apps."""

__version__ = "0.11.0"

import os as _os

# This project was called memlayer. Settings made under the old name still count.
for _k, _v in list(_os.environ.items()):
    if _k.startswith("MEMLAYER_"):
        _os.environ.setdefault("KEPTELLO_" + _k[9:], _v)
