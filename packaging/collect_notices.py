"""Collect installed distributions' license files alongside the executable."""
from importlib.metadata import distribution
from pathlib import Path
from shutil import copy2

root = Path(__file__).resolve().parents[1]
out = root / "dist" / "LCStencilStudio" / "third-party"
out.mkdir(parents=True, exist_ok=True)
copy2(root / "packaging" / "THIRD_PARTY_NOTICES.txt", out)
for name in ("PySide6-Essentials", "shiboken6", "shapely", "numpy", "pyinstaller"):
    dist = distribution(name)
    count = 0
    for entry in dist.files or []:
        parts = [p.lower() for p in entry.parts]
        if not (any(p in ("licenses", "license", "licences") for p in parts) or
                Path(entry.name).name.lower().startswith(("license", "copying", "notice", "copyright"))):
            continue
        src = Path(dist.locate_file(entry))
        if not src.is_file():
            continue
        target = out / name / f"{count:03d}-{src.name}"
        target.parent.mkdir(parents=True, exist_ok=True)
        copy2(src, target)
        count += 1
    if not count:
        print(f"Notice: no packaged license file found for {name}; see source links")
# CPython installer normally has LICENSE.txt at the base interpreter location.
import sys
license_file = Path(sys.base_prefix) / "LICENSE.txt"
if license_file.is_file():
    copy2(license_file, out / "Python-LICENSE.txt")
