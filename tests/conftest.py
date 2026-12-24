import os

import pytest

# Tests must not pick up a developer's real ~/.keptello/config.json.
os.environ["KEPTELLO_CONFIG"] = os.path.join(os.path.dirname(__file__), "no-such-config.json")

# Nor download the search model, or touch a real one.
os.environ["KEPTELLO_MODEL_DOWNLOAD"] = "0"
os.environ["KEPTELLO_MODEL_DIR"] = os.path.join(os.path.dirname(__file__), "no-such-models")

# Nor save keys in the real keychain. On a Mac that can also open a window that waits for a password.
os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.fail.Keyring"


@pytest.fixture(autouse=True)
def _restore_keptello_env():
    """Some code (keptello setup, config.load) sets KEPTELLO_* variables for the rest of the process on
    purpose. Put them back after each test so one test's settings can't leak into the next."""
    before = {k: v for k, v in os.environ.items() if k.startswith("KEPTELLO_")}
    yield
    for k in [k for k in os.environ if k.startswith("KEPTELLO_")]:
        if k not in before:
            del os.environ[k]
    os.environ.update(before)
