"""Build the zip to upload to the Chrome Web Store: dist/memlayer-extension-<version>.zip

The store assigns its own extension ID, so the fixed public key used for the unpacked extension is removed.
After the store approves the listing, put its ID in memlayer/browser.py (STORE_EXTENSION_ID) so
`memlayer setup` lets the store version connect too.
"""

import json
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
src = root / "extension"
manifest = json.loads((src / "manifest.json").read_text())
manifest.pop("key", None)
out = root / "dist" / f"memlayer-extension-{manifest['version']}.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(src.rglob("*")):
        if f.is_file() and f.name != "manifest.json" and not f.name.startswith("."):
            z.write(f, f.relative_to(src).as_posix())
    z.write(root / "LICENSE", "LICENSE")
    z.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
print(out)
sys.exit(0)
