"""Build the zip to upload to the Chrome Web Store, dist/keptello-extension-<version>.zip, and the one people
download from the website until then, docs/keptello-extension.zip.

The store assigns its own extension ID, so the fixed public key used for the unpacked extension is removed.
After the store approves the listing, put its ID in keptello/browser.py (STORE_EXTENSION_ID) so
`keptello setup` lets the store version connect too.
"""

import json
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
src = root / "extension"
manifest = json.loads((src / "manifest.json").read_text())
files = {f.relative_to(src).as_posix(): f.read_bytes() for f in sorted(src.rglob("*")) if f.is_file() and not f.name.startswith(".")}
files["LICENSE"] = (root / "LICENSE").read_bytes()


def build(out: Path, files: dict[str, bytes], folder: str = "") -> None:
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(folder + name, (2026, 1, 1, 0, 0, 0))  # a fixed date: same files, same zip
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, data)
    print(out)


# Loaded by hand, it keeps the fixed key, so its ID and its memory stay the same after an update.
build(root / "docs" / "keptello-extension.zip", files, "keptello-extension/")
manifest.pop("key", None)
files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
build(root / "dist" / f"keptello-extension-{manifest['version']}.zip", files)
