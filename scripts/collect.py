"""
collect.py
----------
Enriches the raw EH bugs dataset with GitHub commit metadata and code diffs.
No filtering is applied — every row with a commit hash is processed.

Adds columns:
  api_status        'ok' | 'not_found' | 'rate_limited' | 'error'
  diff_lines        total lines added + deleted across all files
  diff_files        number of files touched by the commit
  changed_files     JSON list of changed file paths
  patch             concatenated unified diff (all .py files in the commit)
  buggy_code        reconstructed pre-fix code (extracted from patch hunk headers)
  fixed_code        post-fix code (extracted from patch)

Resumable: rows already marked api_status='ok' are skipped on re-run.

Usage:
  python scripts/collect.py --github-token TOKEN [--input PATH] [--output PATH]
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
DEFAULT_INPUT  = Path("dataset/eh_bugs_dataset.csv")
DEFAULT_OUTPUT = Path("dataset/eh_bugs_enriched.csv")

GITHUB_API         = "https://api.github.com"
SLEEP_BETWEEN_REQS = 0.5   # seconds between API calls (with token: 5000 req/h)
SLEEP_RATE_LIMIT   = 60    # seconds to wait when rate-limited

# Only collect patches for these file extensions (keep it Python-focused)
RELEVANT_EXTENSIONS = {".py"}

# ── GitHub helpers ─────────────────────────────────────────────────────────────

def _make_request(url: str, token: str | None) -> dict | None:
    """
    GET url, return parsed JSON or None.
    Handles rate limiting with a sleep-and-retry (once).
    """
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github.v3+json")
    req.add_header("User-Agent", "eh-skill-collect/1.0")
    if token:
        req.add_header("Authorization", f"token {token}")

    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None                      # commit / repo gone
            if e.code in (403, 429):
                if attempt == 0:
                    print(f"    [rate-limited] sleeping {SLEEP_RATE_LIMIT}s …", flush=True)
                    time.sleep(SLEEP_RATE_LIMIT)
                    continue
                return "rate_limited"            # sentinel
            return "error"
        except Exception:
            return "error"
    return "error"


def fetch_commit(repo_url: str, sha: str, token: str | None) -> dict:
    """
    Fetch one commit from the GitHub API.
    Returns a dict with keys: api_status, diff_lines, diff_files,
    changed_files, patch, buggy_code, fixed_code.
    """
    parts = repo_url.rstrip("/").split("/")
    if len(parts) < 2:
        return _empty("error")

    owner, repo = parts[-2], parts[-1]
    url = f"{GITHUB_API}/repos/{owner}/{repo}/commits/{sha}"
    data = _make_request(url, token)

    if data is None:
        return _empty("not_found")
    if data == "rate_limited":
        return _empty("rate_limited")
    if data == "error":
        return _empty("error")

    files = data.get("files", [])
    stats = data.get("stats", {})

    diff_lines   = stats.get("additions", 0) + stats.get("deletions", 0)
    diff_files   = len(files)
    file_names   = [f["filename"] for f in files]

    # Collect patches only for relevant file types
    py_files     = [f for f in files if Path(f["filename"]).suffix in RELEVANT_EXTENSIONS]
    patches      = [f.get("patch", "") for f in py_files if f.get("patch")]

    combined_patch = "\n\n".join(
        f"# --- {f['filename']} ---\n{f.get('patch', '')}"
        for f in py_files if f.get("patch")
    )

    buggy_code, fixed_code = _extract_before_after(patches)

    return {
        "api_status":    "ok",
        "diff_lines":    diff_lines,
        "diff_files":    diff_files,
        "changed_files": json.dumps(file_names),
        "patch":         combined_patch,
        "buggy_code":    buggy_code,
        "fixed_code":    fixed_code,
    }


def _empty(status: str) -> dict:
    return {
        "api_status":    status,
        "diff_lines":    None,
        "diff_files":    None,
        "changed_files": None,
        "patch":         None,
        "buggy_code":    None,
        "fixed_code":    None,
    }


def _extract_before_after(patches: list[str]) -> tuple[str, str]:
    """
    Given a list of unified diff patches, reconstruct the pre-fix (buggy)
    and post-fix (fixed) code for all Python files.

    Lines starting with '-' (but not '---') are in buggy only.
    Lines starting with '+' (but not '+++') are in fixed only.
    Lines starting with ' ' are in both.
    """
    buggy_lines = []
    fixed_lines = []

    for patch in patches:
        for line in patch.splitlines():
            if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
                continue
            if line.startswith("-"):
                buggy_lines.append(line[1:])
            elif line.startswith("+"):
                fixed_lines.append(line[1:])
            else:
                # context line — appears in both
                buggy_lines.append(line[1:] if line.startswith(" ") else line)
                fixed_lines.append(line[1:] if line.startswith(" ") else line)

    return "\n".join(buggy_lines), "\n".join(fixed_lines)


# ── Main ──────────────────────────────────────────────────────────────────────

def main(input_path: Path, output_path: Path, token: str | None):
    df = pd.read_csv(input_path, index_col=0)
    print(f"Loaded {len(df)} rows from {input_path}")

    # Add enrichment columns if they don't exist yet (resumable)
    enrichment_cols = ["api_status", "diff_lines", "diff_files",
                       "changed_files", "patch", "buggy_code", "fixed_code"]
    for col in enrichment_cols:
        if col not in df.columns:
            df[col] = None

    # Rows to process: has commit info AND not yet successfully fetched
    needs_fetch = (
        df["commit_fix"].notna() &
        df["repo_url"].notna() &
        (df["api_status"] != "ok")
    )
    no_commit = df["commit_fix"].isna() | df["repo_url"].isna()

    print(f"  Already fetched (ok):  {(df['api_status'] == 'ok').sum()}")
    print(f"  No commit info:        {no_commit.sum()}")
    print(f"  To fetch now:          {needs_fetch.sum()}")

    todo = df[needs_fetch].index.tolist()
    total = len(todo)

    for i, idx in enumerate(todo, 1):
        row = df.loc[idx]
        if i % 25 == 1:
            print(f"  [{i}/{total}] fetching …", flush=True)

        result = fetch_commit(row["repo_url"], row["commit_fix"], token)

        for col, val in result.items():
            df.at[idx, col] = val

        # Save checkpoint every 50 rows so progress isn't lost on interruption
        if i % 50 == 0:
            df.to_csv(output_path)
            print(f"    checkpoint saved → {output_path}", flush=True)

        time.sleep(SLEEP_BETWEEN_REQS)

    df.to_csv(output_path)

    # Summary
    print(f"\nDone. Saved to {output_path}")
    print(f"\nAPI status breakdown:")
    print(df["api_status"].value_counts(dropna=False).to_string())
    ok = df[df["api_status"] == "ok"]
    print(f"\nRows with ok status: {len(ok)}")
    print(f"  diff_lines — mean: {ok['diff_lines'].mean():.1f}, "
          f"median: {ok['diff_lines'].median():.1f}, max: {ok['diff_lines'].max()}")
    print(f"  diff_files — mean: {ok['diff_files'].mean():.1f}, max: {ok['diff_files'].max()}")
    print(f"\nRoot cause distribution (all rows):")
    print(df["root_cause_grp"].value_counts().to_string())
    print(f"\nRoot cause distribution (ok rows only):")
    print(ok["root_cause_grp"].value_counts().to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--github-token", default=None, help="GitHub personal access token")
    parser.add_argument("--input",  default=DEFAULT_INPUT,  type=Path)
    parser.add_argument("--output", default=DEFAULT_OUTPUT, type=Path)
    args = parser.parse_args()

    main(args.input, args.output, args.github_token)
