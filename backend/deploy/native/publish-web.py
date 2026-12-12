#!/usr/bin/env python3
"""Publish an approved commit from the separate BioRadar web repository."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from uuid import uuid4

REQUIRED = {"index.html", "app.mjs", "radar-background.html", "report-lab-blue.webp"}


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def assets(repo: Path, revision: str) -> list[PurePosixPath]:
    if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", revision):
        raise ValueError("请提供已验收提交的完整 Git SHA")
    if git(repo, "cat-file", "-t", revision).strip() != b"commit":
        raise ValueError("SHA 必须指向 Git 提交")
    selected = []
    entries = git(repo, "ls-tree", "-r", "-z", revision).split(b"\0")
    for entry in filter(None, entries):
        metadata, raw_path = entry.split(b"\t", 1)
        path = PurePosixPath(raw_path.decode("utf-8"))
        if not (str(path) in REQUIRED or path.parts[0] == "situation"
                or (len(path.parts) == 1 and path.suffix in {".mjs", ".css"})):
            continue
        if metadata.split()[0] not in {b"100644", b"100755"} or any(part.startswith(".") for part in path.parts):
            raise ValueError(f"发布清单含不支持的文件：{path}")
        selected.append(path)
    if not REQUIRED.issubset(map(str, selected)) or not any(path.parts[0] == "situation" for path in selected):
        raise ValueError("该提交缺少网页端入口或 situation 静态资源")
    return selected


def publish(repo: Path, revision: str, root: Path) -> Path:
    paths = assets(repo, revision)
    index = git(repo, "show", f"{revision}:index.html")
    if not re.search(rb'<meta\s+name="bioradar-mobile-api"\s+content="/api/v1/mobile/"\s*/?>', index):
        raise ValueError("首页缺少同源移动网关配置")
    root = root.resolve()
    releases = root / "releases"
    for directory in (root, releases):
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True)
            directory.chmod(0o755)
    release = releases / revision
    if release.exists() or release.is_symlink():
        raise ValueError(f"发布目录已存在：{release}")
    current = root / "current"
    if current.exists() and not current.is_symlink():
        raise ValueError(f"当前入口必须是符号链接：{current}")

    stage = Path(tempfile.mkdtemp(prefix=".web-", dir=releases))
    temporary = root / f".current-{uuid4().hex}"
    try:
        temporary.symlink_to(Path("releases") / revision, target_is_directory=True)
        for path in paths:
            target = stage.joinpath(*path.parts)
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            with target.open("xb") as stream:
                subprocess.run(["git", "-C", str(repo), "show", f"{revision}:{path}"], stdout=stream, check=True)
            target.chmod(0o644)
        for directory in stage.rglob("*"):
            if directory.is_dir():
                directory.chmod(0o755)
        stage.chmod(0o755)
        stage.rename(release)
        temporary.replace(current)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
        temporary.unlink(missing_ok=True)
    return release


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="已获取指定提交的网页端 Git 仓库")
    parser.add_argument("commit", help="已验收提交的完整 SHA")
    parser.add_argument("--root", type=Path, default=Path("/var/www/bioradar-web"))
    args = parser.parse_args()
    try:
        release = publish(args.checkout, args.commit, args.root)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"网页端发布失败：{exc}\n")
    print(f"网页端已发布：{release}")


if __name__ == "__main__":
    main()
