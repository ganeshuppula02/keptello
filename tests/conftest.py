import os

import pytest

# Tests must not pick up a developer's real ~/.memlayer/config.json.
os.environ["MEMLAYER_CONFIG"] = os.path.join(os.path.dirname(__file__), "no-such-config.json")

# Nor download the search model, or touch a real one.
os.environ["MEMLAYER_MODEL_DOWNLOAD"] = "0"
os.environ["MEMLAYER_MODEL_DIR"] = os.path.join(os.path.dirname(__file__), "no-such-models")


@pytest.fixture(autouse=True)
def _restore_memlayer_env():
    """Some code (memlayer setup, config.load) sets MEMLAYER_* variables for the rest of the process on
    purpose. Put them back after each test so one test's settings can't leak into the next."""
    before = {k: v for k, v in os.environ.items() if k.startswith("MEMLAYER_")}
    yield
    for k in [k for k in os.environ if k.startswith("MEMLAYER_")]:
        if k not in before:
            del os.environ[k]
    os.environ.update(before)
