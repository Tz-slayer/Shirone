#!/usr/bin/env python3
"""Update the local code-only main mirror; never merge raw upstream history."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

UPSTREAM = "https://github.com/LyraVoid/Shirone.git"
MEDIA_SUFFIXES = {
    b".mp3", b".flac", b".ogg", b".oga", b".wav", b".m4a", b".aac",
    b".opus", b".mid", b".midi", b".aif", b".aiff", b".wma", b".mka",
    b".mp4", b".webm", b".mov", b".mpeg", b".mpg", b".m4v",
}


def git(*args, data=None, env=None):
    return subprocess.run(
        ["git", *args], input=data, stdout=subprocess.PIPE, check=True,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", **(env or {})},
    ).stdout


def excluded(path):
    lower = path.lower()
    return (
        lower.startswith((b"public/assets/audio/", b"public/assets/music/url/",
                          b".github/workflows/"))
        or lower == b".github/dependabot.yml"
        or any(lower.endswith(suffix) for suffix in MEDIA_SUFFIXES)
    )


def filtered_tree(source):
    # List metadata only. Build a separate index from permitted paths; excluded
    # objects are never read or materialized, and the real index is untouched.
    entries = git("ls-tree", "-r", "-z", "--full-tree", source).split(b"\0")
    kept = [entry for entry in entries if entry and not excluded(entry.split(b"\t", 1)[1])]
    with tempfile.TemporaryDirectory(prefix="shirone-upstream-") as directory:
        env = {"GIT_INDEX_FILE": str(Path(directory) / "index")}
        git("read-tree", "--empty", env=env)
        git("update-index", "-z", "--index-info", data=b"\0".join(kept) + b"\0", env=env)
        return git("write-tree", "--missing-ok", env=env).decode().strip()


def ensure_objects(tree):
    # The filtered tree may contain missing non-media blobs from the partial
    # clone. Ask only for those exact object IDs, never for the excluded files.
    missing = [line[1:] for line in git("rev-list", "--objects", "--missing=print", tree).splitlines()
               if line.startswith(b"?")]
    if missing:
        git("fetch", "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no",
            "--filter=blob:none", "upstream", "--stdin", data=b"\n".join(missing) + b"\n")
    if any(line.startswith(b"?") for line in git("rev-list", "--objects", "--missing=print", tree).splitlines()):
        raise RuntimeError("Some allowed objects are still missing; main was not updated.")


def main():
    if git("branch", "--show-current").decode().strip() != "blog":
        raise SystemExit("Switch to blog before syncing the mirror.")
    if git("status", "--porcelain"):
        raise SystemExit("Commit or stash your blog edits first.")
    if b"branch refs/heads/main\n" in git("worktree", "list", "--porcelain"):
        raise SystemExit("main is checked out in another worktree; stop.")
    if b"upstream\n" not in git("remote"):
        git("remote", "add", "upstream", UPSTREAM)
    if git("remote", "get-url", "upstream").decode().strip() != UPSTREAM:
        raise SystemExit("upstream is not the expected official Shirone repository.")
    git("config", "remote.upstream.promisor", "true")
    git("config", "remote.upstream.partialclonefilter", "blob:none")
    try:
        current = git("rev-parse", "--verify", "refs/heads/main").decode().strip()
    except subprocess.CalledProcessError:
        current = git("rev-parse", "--verify", "refs/remotes/origin/main").decode().strip()
        git("branch", "--track", "main", "origin/main")
    message = git("log", "-1", "--format=%B", current).decode()
    match = re.search(r"^Upstream-Commit: ([0-9a-f]{40,64})$", message, re.MULTILINE)
    if not match:
        raise SystemExit("main is not a managed upstream mirror; stop.")
    previous = match.group(1)
    git("fetch", "--filter=blob:none", "--no-tags", "upstream",
        "refs/heads/main:refs/remotes/upstream/main")
    source = git("rev-parse", "refs/remotes/upstream/main").decode().strip()
    if source == previous:
        print("Already synced:", source[:12])
        return
    git("merge-base", "--is-ancestor", previous, source)
    tree = filtered_tree(source)
    ensure_objects(tree)
    commit = git("commit-tree", tree, "-p", current,
                 "-m", "chore: sync Shirone upstream " + source[:12],
                 "-m", "Upstream-Commit: " + source).decode().strip()
    git("update-ref", "-m", "sync filtered upstream", "refs/heads/main", commit, current)
    print("Updated main:", commit[:12], "(upstream", source[:12] + ")")
    print("Review diff: git diff blog main")
    print("Merge: git merge main")
    print("Push after testing: git push origin main blog")


if __name__ == "__main__":
    main()
