"""
collect_test_info.py
--------------------
Extends the filtered eval set with the extra columns the Docker pipeline needs.

Input:  dataset/eval_set.csv   (output of filter.py)
Output: dataset/eval_set_docker.csv

New columns added per row:
  repo_clone_url   HTTPS git URL (repo_url + '.git')
  parent_sha       SHA of the commit before the fix (GitHub API)
  failing_tests    space-separated pytest node IDs parsed from the patch
  test_command     `python -m pytest {failing_tests} -x --tb=short`

Usage:
  python scripts/collect_test_info.py --github-token TOKEN [--input PATH] [--output PATH]
"""

import argparse
import json
import re
import time
import urllib.request
import urllib.error
from pathlib import Path

import pandas as pd

# ── Configuration ─────────────────────────────────────────────────────────────
DEFAULT_INPUT  = Path("dataset/eval_set.csv")
DEFAULT_OUTPUT = Path("dataset/eval_set_docker.csv")

GITHUB_API         = "https://api.github.com"
SLEEP_BETWEEN_REQS = 0.5
SLEEP_RATE_LIMIT   = 60


# ── Helpers (mirrored from collect.py) ────────────────────────────────────────

def _make_request(url: str, token: str | None, accept: str = "application/vnd.github.v3+json") -> dict | None:
    req = urllib.request.Request(url)
    req.add_header("Accept", accept)
    req.add_header("User-Agent", "eh-skill-collect/1.0")
    if token:
        req.add_header("Authorization", f"token {token}")

    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", errors="replace")
                api_msg = json.loads(body).get("message", body[:200])
            except Exception:
                api_msg = e.reason or "(no body)"

            if e.code == 404:
                return None
            if e.code in (403, 429):
                if attempt == 0:
                    print(
                        f"    [rate-limited] HTTP {e.code} — {api_msg} — "
                        f"sleeping {SLEEP_RATE_LIMIT}s …",
                        flush=True,
                    )
                    time.sleep(SLEEP_RATE_LIMIT)
                    continue
                return f"rate_limited:HTTP {e.code} — {api_msg}"
            return f"error:HTTP {e.code} — {api_msg}"
        except Exception as e:
            return f"error:{type(e).__name__}: {e}"
    return "error:max retries exceeded"


def _is_test_file(filename: str) -> bool:
    p = Path(filename)
    name = p.stem.lower()
    if name.startswith("test_") or name.endswith("_test") or name.endswith("_tests"):
        return True
    return any(part.lower() in ("test", "tests") for part in p.parts[:-1])


# ── Core logic ────────────────────────────────────────────────────────────────

def _repo_clone_url(repo_url: str) -> str:
    url = repo_url.rstrip("/")
    if not url.endswith(".git"):
        url += ".git"
    return url


def _fetch_parent_sha(repo_url: str, sha: str, token: str | None) -> str | None:
    url = repo_url.rstrip("/")
    if url.endswith(".git"):
        url = url[:-4]
    parts = url.split("/")
    if len(parts) < 2:
        return None
    owner, repo = parts[-2], parts[-1]
    url = f"{GITHUB_API}/repos/{owner}/{repo}/commits/{sha}"
    data = _make_request(url, token)
    if not isinstance(data, dict):
        return None
    parents = data.get("parents", [])
    if parents:
        return parents[0].get("sha")
    return None


def _parse_failing_tests(patch: str) -> str:
    """
    Parse added lines in test files for `def test_*` method names.
    Returns space-separated pytest node IDs: `test_file.py::test_method`.
    Falls back to the test file path alone if no methods found.
    """
    current_file: str | None = None
    in_test_file = False
    test_nodes: list[str] = []
    test_files_seen: list[str] = []

    _METHOD_RE = re.compile(r"^\+def (test_\w+)\s*\(")

    for raw_line in patch.splitlines():
        if raw_line.startswith("# --- ") and raw_line.endswith(" ---"):
            current_file = raw_line[6:-4]
            in_test_file = _is_test_file(current_file)
            if in_test_file and current_file not in test_files_seen:
                test_files_seen.append(current_file)
            continue

        if not in_test_file or current_file is None:
            continue

        m = _METHOD_RE.match(raw_line)
        if m:
            node_id = f"{current_file}::{m.group(1)}"
            if node_id not in test_nodes:
                test_nodes.append(node_id)

    if test_nodes:
        return " ".join(test_nodes)
    return " ".join(test_files_seen)


def _build_test_command(failing_tests: str) -> str:
    return f"python -m pytest {failing_tests} -x --tb=short"


# ── Main ──────────────────────────────────────────────────────────────────────

def main(input_path: Path, output_path: Path, token: str | None):
    if not token:
        print("WARNING: no --github-token provided. Unauthenticated requests are limited "
              "to 60/hour.", flush=True)

    df = pd.read_csv(input_path, index_col=0)
    print(f"Loaded {len(df)} rows from {input_path}")

    for col in ("repo_clone_url", "parent_sha", "failing_tests", "test_command"):
        if col not in df.columns:
            df[col] = None

    # repo_clone_url — derived, no API call needed
    mask_clone = df["repo_clone_url"].isna() & df["repo_url"].notna()
    if mask_clone.any():
        df.loc[mask_clone, "repo_clone_url"] = df.loc[mask_clone, "repo_url"].apply(_repo_clone_url)
        print(f"Populated repo_clone_url for {mask_clone.sum()} rows.")

    # failing_tests + test_command — parsed from patch, no API call needed
    mask_tests = df["failing_tests"].isna() & df["patch"].notna()
    if mask_tests.any():
        df.loc[mask_tests, "failing_tests"] = df.loc[mask_tests, "patch"].apply(_parse_failing_tests)
        df.loc[mask_tests, "test_command"] = df.loc[mask_tests, "failing_tests"].apply(_build_test_command)
        print(f"Populated failing_tests/test_command for {mask_tests.sum()} rows.")

    # parent_sha — requires GitHub API, resumable
    needs_parent = df["parent_sha"].isna() & df["repo_url"].notna() & df["commit_fix"].notna()
    todo = df[needs_parent].index.tolist()
    total = len(todo)
    consecutive_errors = 0

    print(f"Fetching parent_sha for {total} rows …")
    for i, idx in enumerate(todo, 1):
        row = df.loc[idx]
        sha = _fetch_parent_sha(str(row["repo_url"]), str(row["commit_fix"]), token)

        if sha is None:
            owner_repo = "/".join(str(row["repo_url"]).rstrip("/").split("/")[-2:])
            print(f"  [parent {i}/{total}] not found — {owner_repo} @ {str(row['commit_fix'])[:12]}", flush=True)
            consecutive_errors += 1
            if consecutive_errors >= 5:
                df.to_csv(output_path)
                raise SystemExit(
                    f"\n  Aborting: {consecutive_errors} consecutive API errors. "
                    f"Progress saved to {output_path}."
                )
        else:
            consecutive_errors = 0
            df.at[idx, "parent_sha"] = sha
            if i % 25 == 1:
                print(f"  [parent {i}/{total}] ok …", flush=True)

        if i % 50 == 0:
            df.to_csv(output_path)
            print(f"    checkpoint saved → {output_path}", flush=True)

        time.sleep(SLEEP_BETWEEN_REQS)

    df.to_csv(output_path)
    print(f"\nDone. Saved {len(df)} rows to {output_path}")
    print(f"  parent_sha populated:   {df['parent_sha'].notna().sum()}")
    print(f"  failing_tests populated: {df['failing_tests'].notna().sum()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--github-token", default=None)
    parser.add_argument("--input",  default=DEFAULT_INPUT,  type=Path)
    parser.add_argument("--output", default=DEFAULT_OUTPUT, type=Path)
    args = parser.parse_args()
    main(args.input, args.output, args.github_token)
