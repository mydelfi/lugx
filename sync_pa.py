"""Sync changed files from the repo to PythonAnywhere and reload the web app.

Used by the daily GitHub Actions catalog refresh, or manually:

    PA_TOKEN=... python sync_pa.py --from HEAD~1 --to HEAD
    PA_TOKEN=... python sync_pa.py --files data/seed-games.json

The PythonAnywhere API token is read from the PA_TOKEN environment variable.
"""

import argparse
import io
import mimetypes
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.abspath(__file__))
PA_USER = os.environ.get("PA_USER", "mydelfi")
PA_DOMAIN = os.environ.get("PA_DOMAIN", "mydelfi.pythonanywhere.com")
PA_ROOT = os.environ.get("PA_ROOT", f"/home/{PA_USER}/lugx")
BASE = f"https://www.pythonanywhere.com/api/v0/user/{PA_USER}"


def api_call(req, label):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()[:300]
            if exc.code == 429:
                print(f"  429 rate limited on {label}, sleeping 22s", flush=True)
                time.sleep(22)
                continue
            raise RuntimeError(f"{label}: HTTP {exc.code} {body!r}")
    raise RuntimeError(f"{label}: too many 429s")


def upload(token, rel):
    path = os.path.join(ROOT, rel.replace("/", os.sep))
    with open(path, "rb") as fh:
        data = fh.read()
    boundary = uuid.uuid4().hex
    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="content"; filename="{os.path.basename(path)}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{BASE}/files/path{PA_ROOT}/{rel}",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Token {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    status, _ = api_call(req, rel)
    return status, len(data)


def remove(token, rel):
    req = urllib.request.Request(
        f"{BASE}/files/path{PA_ROOT}/{rel}",
        method="DELETE",
        headers={"Authorization": f"Token {token}"},
    )
    status, _ = api_call(req, rel)
    return status


def reload_webapp(token):
    req = urllib.request.Request(
        f"{BASE}/webapps/{PA_DOMAIN}/reload/",
        data=b"",
        method="POST",
        headers={"Authorization": f"Token {token}"},
    )
    return api_call(req, "reload")


def git_changed(old, new):
    def run(args):
        out = subprocess.run(["git"] + args, cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return [line.strip() for line in out.splitlines() if line.strip()]

    changed = run(["diff", "--name-only", "--diff-filter=ACMR", f"{old}..{new}"])
    deleted = run(["diff", "--name-only", "--diff-filter=D", f"{old}..{new}"])
    return changed, deleted


def skip_path(rel):
    return rel.startswith(".github/") or rel in (".gitignore", "sync_pa.py") or rel.endswith(".py")


def main():
    parser = argparse.ArgumentParser(description="Upload catalog changes to PythonAnywhere and reload.")
    parser.add_argument("--from", dest="old", help="git revision to diff from")
    parser.add_argument("--to", dest="new", default="HEAD", help="git revision to diff to (default HEAD)")
    parser.add_argument("--files", nargs="*", help="explicit list of files to upload instead of a git diff")
    args = parser.parse_args()

    token = os.environ.get("PA_TOKEN", "").strip()
    if not token:
        print("PA_TOKEN is not set - skipping live sync")
        return 0

    if args.files:
        changed, deleted = list(args.files), []
    elif args.old:
        changed, deleted = git_changed(args.old, args.new)
    else:
        print("nothing to sync (pass --from REV or --files ...)")
        return 0

    changed = [rel for rel in changed if not skip_path(rel) and os.path.exists(os.path.join(ROOT, rel))]
    if not changed and not deleted:
        print("no changed files to sync")
        return 0

    failures = []
    for index, rel in enumerate(changed, 1):
        try:
            status, size = upload(token, rel)
            print(f"{index}/{len(changed)} upload {rel} {size} ({status})", flush=True)
        except Exception as exc:
            print(f"{index}/{len(changed)} FAIL {rel}: {exc}", flush=True)
            failures.append(rel)
        time.sleep(1.6)

    for rel in deleted:
        if skip_path(rel):
            continue
        try:
            status = remove(token, rel)
            print(f"delete {rel} ({status})", flush=True)
        except Exception as exc:
            print(f"FAIL delete {rel}: {exc}", flush=True)
            failures.append(rel)
        time.sleep(1.6)

    if failures:
        print(f"{len(failures)} file(s) failed, not reloading: {failures}")
        return 1
    status, body = reload_webapp(token)
    print("reload", status, body[:100])
    return 0


if __name__ == "__main__":
    sys.exit(main())
