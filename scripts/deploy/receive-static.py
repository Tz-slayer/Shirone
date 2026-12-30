#!/usr/bin/env python3
"""Forced SSH command: accept only a bounded, validated static blog archive."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ROOT = Path("/home/vps/docker/blog")
HEALTH = "http://127.0.0.1:18766/"
MAX_COMPRESSED = 80 * 1024**2
MAX_EXPANDED = 200 * 1024**2
MAX_FILE = 25 * 1024**2
MAX_ENTRIES = 12000
MARKER = "_deployment.json"
MEDIA = {".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus", ".aac", ".m4a",
         ".wma", ".mid", ".midi", ".aif", ".aiff", ".mp4", ".webm", ".mov",
         ".mpeg", ".mpg", ".m4v", ".mka"}


def receive(stream, archive):
    total = 0
    with archive.open("xb") as out:
        while chunk := stream.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_COMPRESSED:
                raise ValueError("Compressed archive is too large")
            out.write(chunk)


def extract(archive, target):
    total = count = 0
    with tarfile.open(archive, mode="r:gz") as tar:
        for member in tar:
            count += 1
            if count > MAX_ENTRIES:
                raise ValueError("Too many archive entries")
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or any(
                part.startswith(".") or any(ord(ch) < 32 for ch in part)
                for part in path.parts
            ):
                raise ValueError("Invalid archive path")
            if not path.parts:
                if member.isdir():
                    continue
                raise ValueError("Invalid root entry")
            if path.name == MARKER or path.suffix.lower() in MEDIA:
                raise ValueError("Reserved or excluded file")
            dst = target.joinpath(*path.parts)
            if member.isdir():
                dst.mkdir(parents=True, exist_ok=True, mode=0o755)
            elif member.isfile():
                total += member.size
                if member.size > MAX_FILE or total > MAX_EXPANDED:
                    raise ValueError("Expanded archive is too large")
                dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                with dst.open("xb") as out, tar.extractfile(member) as src:
                    shutil.copyfileobj(src, out, 1024 * 1024)
                dst.chmod(0o644)
            else:
                raise ValueError("Archive contains a link or special file")
    if not (target / "index.html").is_file() or (target / "index.html").stat().st_size < 100:
        raise ValueError("Expected static homepage missing")


def mirror(source, destination):
    subprocess.run(
        ["/usr/bin/rsync", "-rlt", "--delay-updates", "--delete-delay",
         "--chmod=Du=rwx,Dgo=rx,Fu=rw,Fgo=r", str(source) + "/", str(destination) + "/"],
        timeout=120, check=True,
    )


def get_hash(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=10) as resp:
        if resp.status != 200:
            raise RuntimeError("Unexpected HTTP health result")
        return hashlib.sha256(resp.read()).hexdigest()


def verify_live(staged, health):
    for name, uri in (("index.html", ""), (MARKER, MARKER)):
        expected = hashlib.sha256((staged / name).read_bytes()).hexdigest()
        if get_hash(health + uri) != expected:
            raise RuntimeError("Live response differs from staged release")


def deploy(stream, root, health, sha, run_id, attempt):
    site, releases = root / "site", root / "releases"
    for path in (root, site, releases):
        if path.is_symlink() or not path.is_dir():
            raise RuntimeError("Unexpected blog directory")
    if any(p.is_symlink() for p in site.rglob("*")):
        raise RuntimeError("Unexpected symlink in existing site")
    tag = f"ci-{run_id}-{attempt}-{sha[:12]}"
    final = releases / tag
    backup = releases / ("before-" + tag)
    with tempfile.TemporaryDirectory(prefix=".incoming-", dir=releases) as tmp:
        tmp = Path(tmp)
        archive, staged = tmp / "site.tar.gz", tmp / "static"
        staged.mkdir()
        receive(stream, archive)
        extract(archive, staged)
        marker = {"commit": sha, "run_id": run_id, "attempt": attempt}
        (staged / MARKER).write_text(json.dumps(marker) + "\n")
        with (root / ".deploy.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if final.exists() or backup.exists():
                raise RuntimeError("This deployment identifier already exists")
            final.mkdir()
            mirror(staged, final)
            backup.mkdir()
            mirror(site, backup)
            try:
                mirror(final, site)
                verify_live(final, health)
            except BaseException:
                mirror(backup, site)
                raise
            # Keep recent CI-managed backups only; leave earlier/manual releases alone.
            managed = sorted(
                (p for p in releases.iterdir() if p.is_dir() and not p.is_symlink()
                 and re.fullmatch(r"ci-[0-9]+-[0-9]+-[0-9a-f]{12}", p.name)),
                key=lambda p: p.stat().st_mtime, reverse=True,
            )
            for old in managed[5:]:
                old_backup = releases / ("before-" + old.name)
                if old_backup.is_dir() and not old_backup.is_symlink():
                    shutil.rmtree(old_backup)
                shutil.rmtree(old)
    print(f"Deployed {sha} (run {run_id}, attempt {attempt})", flush=True)


def main():
    match = re.fullmatch(r"deploy ([0-9a-f]{40}) ([0-9]{1,20}) ([0-9]{1,6})",
                         os.environ.get("SSH_ORIGINAL_COMMAND", ""))
    if not match:
        print("Only the static blog deploy command is authorized.", file=sys.stderr)
        raise SystemExit(2)
    os.umask(0o022)
    try:
        deploy(sys.stdin.buffer, ROOT, HEALTH, *match.groups())
    except Exception as error:
        print(f"Deployment refused or rolled back: {error}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
