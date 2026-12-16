import os

# Tests must not pick up a developer's real ~/.memlayer/config.json.
os.environ["MEMLAYER_CONFIG"] = os.path.join(os.path.dirname(__file__), "no-such-config.json")
