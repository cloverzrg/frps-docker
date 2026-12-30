"""Sync the latest stable upstream frp release to a downstream Git tag."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen

REPO = "cloverzrg/frps-docker"
REMOTE = "https://github.com/" + REPO + ".git"
RELEASE_API = "https://api.github.com/repos/fatedier/frp/releases/latest"
MASTER = "refs/heads/master"
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def version_tuple(value):
    match = VERSION_PATTERN.fullmatch(value)
    return tuple(map(int, match.groups())) if match else None


def fetch_release():
    request = Request(
        RELEASE_API,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "frps-docker-release-sync"},
    )
    # Reuse the repo-scoped token on the official API when running in Drone.
    # Authenticated requests avoid public-IP rate limits; do not forward the
    # Authorization header if GitHub redirects the request.
    token = os.environ.get("RELEASE_SYNC_TOKEN")
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def release_version(release):
    if not isinstance(release, dict):
        raise ValueError("Unexpected release API response")
    if release.get("draft") is True or release.get("prerelease") is True:
        return None
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError("Missing release status")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v") or version_tuple(tag[1:]) is None:
        raise ValueError("Unexpected upstream release tag format")
    return tag[1:]


def git(*args, env=None):
    # Never put credentials in the command line, URL or Git config.
    child_env = dict(os.environ if env is None else env)
    child_env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", "-c", "credential.helper=", "-c", "http.followRedirects=false", *args],
        env=child_env, check=True, capture_output=True, text=True, timeout=120,
    ).stdout.strip()


def remote_refs():
    output = git("ls-remote", "--refs", REMOTE, MASTER, "refs/tags/*")
    refs = {}
    for line in output.splitlines():
        sha, ref = line.split("\t", 1)
        refs[ref] = sha
    if MASTER not in refs:
        raise ValueError("Remote master ref not found")
    return refs


def needs_tag(tag, refs):
    target = version_tuple(tag)
    for ref in refs:
        if ref.startswith("refs/tags/"):
            existing = version_tuple(ref[len("refs/tags/"):])
            if existing is not None and existing >= target:
                return False
    return True


def check_push_context():
    expected = {
        "DRONE_REPO": REPO,
        "DRONE_BUILD_EVENT": "cron",
        "DRONE_COMMIT_REF": MASTER,
    }
    if any(os.environ.get(key) != value for key, value in expected.items()):
        raise ValueError("--push is only allowed in this repository's master cron build")


def push_tag(tag, sha):
    token = os.environ.get("RELEASE_SYNC_TOKEN")
    if not token:
        raise ValueError("Missing Drone secret release-sync-token")
    # A short-lived askpass file contains no secret. The token is passed in the
    # environment only, and repo-scoped Git credentials are not stored.
    with tempfile.TemporaryDirectory() as directory:
        askpass = Path(directory) / "askpass"
        askpass.write_text(
            '#!/bin/sh\ncase "$1" in\n'
            '  *Username*) printf "%s\\n" cloverzrg ;;\n'
            '  *Password*) printf "%s\\n" "$RELEASE_SYNC_TOKEN" ;;\n'
            '  *) exit 1 ;;\nesac\n',
            encoding="utf-8",
        )
        askpass.chmod(0o700)
        env = dict(os.environ, GIT_ASKPASS=str(askpass), LC_ALL="C")
        git("push", REMOTE, f"{sha}:refs/tags/{tag}", env=env)


def sync(push=False):
    if push:
        check_push_context()
    tag = release_version(fetch_release())
    if tag is None:
        print("Ignoring draft or prerelease")
        return
    refs = remote_refs()
    if not needs_tag(tag, refs):
        print(f"Skipping {tag}: same or newer stable tag already exists")
        return
    sha = refs[MASTER]
    if not push:
        print(f"Dry run: would create refs/tags/{tag} at {sha}")
        return

    # Tag the checked-out, reviewed master revision; if master changed during
    # the cron build, retry on the next run rather than tag untested code.
    if git("rev-parse", "HEAD") != sha:
        raise ValueError("Master advanced since checkout; retry on the next cron run")
    push_tag(tag, sha)
    print(f"Published Git tag {tag} at {sha}; Drone tag build should follow")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--push", action="store_true", help="Create tag (Drone cron only)")
    args = parser.parse_args()
    try:
        sync(args.push)
    except subprocess.CalledProcessError as exc:
        # Do not print subprocess output or environment, which could contain
        # credentials from a misconfigured Git helper.
        print(f"Git command failed (exit {exc.returncode}); check network/credentials/ref permissions",
              file=sys.stderr)
        return 1
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Release sync failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
