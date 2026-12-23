"""Recreate the self-contained application archive. Use tools/host.py for the Worker and assets."""

from pathlib import Path
import json
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

root = Path(__file__).resolve().parent
src = root / "src"


def release_bytes(p):
    if p == src / "rules" / "mtm-uas.json":
        # Only the card and rules ship. Private reference annexes are not rules.
        library = json.loads(p.read_text("utf8"))
        if "ST10参考" in library:
            del library["ST10参考"]
            return json.dumps(library, ensure_ascii=False, indent=2).encode("utf8")
    return p.read_bytes()


(root / "dist" / "runtime").mkdir(exist_ok=True, parents=True)
with ZipFile(root / "dist" / "runtime" / "converter.zip", "w") as z:
    for p in sorted(src.rglob("*")):
        if p.suffix not in (".json", ".py"):
            continue
        z.writestr(
            ZipInfo(p.relative_to(src).as_posix()),
            release_bytes(p),
            compress_type=ZIP_DEFLATED,
            compresslevel=9,
        )

# A reproducible private download, without Git metadata, credentials or workspace data.
bundle = root / "dist" / "MTM-Converter-2.3.zip"
files = [root / ".openai" / "hosting.json", root / ".gitignore", root / "README.md", root / "build.py", root / "docs" / "V2.3.md"]
for folder in ("worker", "drizzle", "tools", "src", "dist/runtime", "dist/static"):
    files.extend(
        p
        for p in (root / folder).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )
files.append(root / "dist" / "index.html")

with ZipFile(bundle, "w") as z:
    for p in sorted(files):
        z.writestr(
            ZipInfo("MTM-Converter-2.3/" + p.relative_to(root).as_posix()),
            release_bytes(p),
            compress_type=ZIP_DEFLATED,
            compresslevel=9,
        )
