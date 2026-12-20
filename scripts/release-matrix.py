#!/usr/bin/env python3
"""Require the exact-commit host, phone and Android TV matrix before publishing.

The integration pipeline (`android.yml`) runs the host build and both emulator
jobs on a push to the default branch. This check waits for that evidence for the
exact release commit and refuses without it; a green host job alone is not a
device qualification.
"""
import argparse
import json
import os
import subprocess
import sys
import time

WORKFLOW = "android.yml"
REQUIRED = {
    "Unit tests, lint and APKs",
    "Instrumented tests · phone-api35",
    "Instrumented tests · androidtv-api36",
}


def gh(path):
    return json.loads(subprocess.run(
        ["gh", "api", "--paginate", path], check=True, text=True,
        stdout=subprocess.PIPE).stdout)


def matrix_run(repository, commit):
    """Return the first successful run whose jobs cover every required leg."""
    runs = gh(f"repos/{repository}/actions/workflows/{WORKFLOW}/runs"
              f"?head_sha={commit}&per_page=100")["workflow_runs"]
    for run in runs:
        if run["event"] not in {"push", "workflow_dispatch", "workflow_call"}:
            continue
        jobs = gh(f"repos/{repository}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
        if REQUIRED <= {job["name"] for job in jobs if job["conclusion"] == "success"}:
            return run["html_url"]
    return None


def pending(repository, commit):
    """Report whether an unfinished run for this commit could still qualify."""
    runs = gh(f"repos/{repository}/actions/workflows/{WORKFLOW}/runs"
              f"?head_sha={commit}&per_page=100")["workflow_runs"]
    return [run for run in runs
            if run["status"] != "completed"
            or run["conclusion"] == "success"]


def wait_for(repository, commit, minutes):
    deadline = time.monotonic() + 60 * minutes
    while True:
        found = matrix_run(repository, commit)
        if found:
            return found
        if time.monotonic() >= deadline or not pending(repository, commit):
            return None
        time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--wait-minutes", type=int, default=0,
                        help="Wait for an already-started matrix run for this commit")
    args = parser.parse_args()
    found = matrix_run(args.repository, args.commit)
    if not found and args.wait_minutes:
        print(f"No finished matrix run for {args.commit}; waiting up to {args.wait_minutes} minutes.")
        found = wait_for(args.repository, args.commit, args.wait_minutes)
    if not found:
        print("No successful host + phone API35 + Android TV API36 matrix exists for "
              f"{args.commit}; publication is refused.", file=sys.stderr)
        return 1
    print(f"Device matrix evidence for {args.commit}: {found}")
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a") as output:
            output.write(f"OTTPLAY_VALIDATED_MATRIX={found}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
