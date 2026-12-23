"""Offline, non-overwriting conversion of legacy Word files to validated DOCX."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


def find_office(option):
    candidates = (
        [option]
        if option
        else [
            "soffice.com",
            "soffice",
            "libreoffice",
            str(
                Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
                / "LibreOffice/program/soffice.com"
            ),
            "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        ]
    )
    for value in candidates:
        if found := shutil.which(value):
            return found
    raise SystemExit("请安装 LibreOffice，或用 --office 指定 soffice 可执行文件。")


def convert(path, dest, office):
    # Isolated profiles prevent dispatch to a running office window. Macros
    # default to very high security and converted files are never opened here.
    if dest.exists():
        raise FileExistsError("目标已存在，未覆盖")
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="convert-", dir=dest.parent) as folder:
        work = Path(folder)
        state = work / "profile" / "user"
        state.mkdir(parents=True)
        (state / "registrymodifications.xcu").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
            '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
            '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
            "</item></oor:items>",
            encoding="utf-8",
        )
        data = path.read_bytes()
        temp = work / "source.doc"
        temp.write_bytes(data)
        result = work / "source.docx"
        if data.startswith(b"PK"):
            temp.rename(result)
        else:
            subprocess.run(
                [
                    office,
                    "-env:UserInstallation=" + state.parent.as_uri(),
                    "--headless",
                    "--norestore",
                    "--nodefault",
                    "--convert-to",
                    "docx",
                    "--outdir",
                    str(work),
                    str(temp),
                ],
                cwd=work,
                check=True,
                capture_output=True,
                timeout=120,
            )
        if not result.exists():
            raise ValueError("未生成 DOCX，请用 Word 检查文件加密、权限或损坏情况")
        with zipfile.ZipFile(result) as archive:
            if "word/document.xml" not in archive.namelist() or archive.testzip() is not None:
                raise ValueError("输出文档没有正文或未通过 ZIP 校验")
        with result.open("rb") as incoming, dest.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing)
        return {
            "sourceSha256": hashlib.sha256(data).hexdigest(),
            "docxSha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
        }


def main():
    parser = argparse.ArgumentParser(
        description="将指定目录下的 DOC 批量转换到独立目录，递归保留子目录。"
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--office")
    args = parser.parse_args()
    src = args.source.resolve()
    out = args.destination.resolve()
    if not src.is_dir() or src == out or src in out.parents or out in src.parents:
        parser.error("请提供独立、互不嵌套的源目录和输出目录")
    office = find_office(args.office)
    out.mkdir(parents=True, exist_ok=True)
    report = []
    for path in sorted(src.rglob("*")):
        if (
            path.suffix.lower() != ".doc"
            or path.name.startswith("~$")
            or not path.is_file()
            or path.is_symlink()
        ):
            continue
        if src not in path.resolve().parents:
            continue
        dest = (out / path.relative_to(src)).with_suffix(".docx")
        item = {"source": str(path.relative_to(src)), "output": str(dest.relative_to(out))}
        try:
            if out not in dest.resolve().parents:
                raise ValueError("目标路径不在输出目录内")
            item.update(convert(path, dest, office))
            item["status"] = "已转换"
        except (
            ValueError,
            OSError,
            zipfile.BadZipFile,
            subprocess.SubprocessError,
            RuntimeError,
        ) as exc:
            item.update(status="未转换", error=str(exc))
        report.append(item)
        print(item["status"], item["source"], item.get("error", ""))
    # Keep paths and hashes local, outside the destination selected for import.
    with tempfile.NamedTemporaryFile(
        "w", prefix="conversion-", suffix=".json", encoding="utf8", dir=out.parent, delete=False
    ) as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        print("转换记录", stream.name)
    return int(any("error" in row for row in report))


if __name__ == "__main__":
    raise SystemExit(main())
