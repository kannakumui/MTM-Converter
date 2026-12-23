"""Stage the existing application for Cloudflare Workers. No runtime npm packages."""

from pathlib import Path
import os
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
dist = root / "dist"
# These resources need response headers controlled by the Worker.
inline = {"index.html", "static/engine.worker.js", "static/bank/intake.worker.mjs", "static/embedded/model.worker.mjs"}


def stage():
    esbuild = os.environ.get("ESBUILD") or shutil.which("esbuild") or str(
        root / "node_modules" / ".bin" / ("esbuild.cmd" if os.name == "nt" else "esbuild")
    )
    if subprocess.check_output([esbuild, "--version"], text=True).strip() != "0.25.12":
        raise SystemExit("Use esbuild 0.25.12 to match the published bundle.")
    subprocess.run([
        esbuild, "worker/index.js", "--bundle", "--format=esm", "--platform=browser",
        "--target=es2022", "--charset=utf8", "--loader:.html=text",
        "--loader:.worker.js=text", "--loader:.worker.mjs=text",
        "--outfile=dist/server/index.js",
    ], cwd=root, check=True)
    for name in ("client", "drizzle", ".openai"):
        target = dist / name
        if target.is_dir():
            shutil.rmtree(target)
    (dist / ".openai").mkdir()
    shutil.copy2(root/".openai"/"hosting.json",dist/".openai"/"hosting.json")
    shutil.copytree(root/"drizzle", dist/"drizzle")
    # One UI module for this release. The Worker paths remain same-origin.
    # This avoids combining a cached preferences module with newer settings.
    subprocess.run([
        esbuild, "dist/static/app.js", "--bundle", "--format=esm", "--platform=browser",
        "--target=es2022", "--charset=utf8", "--outfile=dist/client/static/app.js",
    ], cwd=root, check=True)
    # Keep the modular source, send one versioned stylesheet on the site.
    subprocess.run([
        esbuild, "dist/static/interface110.css", "--bundle", "--target=es2022",
        "--charset=utf8", "--minify", "--outfile=dist/client/static/interface110.css",
    ], cwd=root, check=True)
    files = [p for name in ("static","runtime") for p in (dist/name).rglob("*") if p.is_file()]

    package = dist / "MTM-Converter-2.3.zip"
    if package.exists() or "--dev" not in sys.argv:
        files.append(package)
    for source in files:
        relative = source.relative_to(dist)
        if relative.as_posix() in inline or relative.as_posix() in {"static/app.js", "static/interface110.css"}:
            continue
        dest = dist/"client"/relative
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source,dest)


if __name__ == "__main__":
    stage()
