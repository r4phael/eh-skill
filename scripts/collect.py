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
  has_test          True if any changed file has 'test' in its path, else False
  url_type          'issue' | 'pull_request' — type of the url_issue_x link
  issue_description body text of the linked GitHub issue (follows PR → issue)
  commit_type       'pr_merge' | 'fix_commit' | 'both' — commit message pattern

Resumable: rows already marked api_status='ok' with all new columns populated
are skipped on re-run.

Notes on rows with no data (api_status=NaN):
  These rows have no commit_fix or repo_url in the source dataset.
  They cannot be enriched from GitHub and are intentionally skipped.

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

def _make_request(url: str, token: str | None, accept: str = "application/vnd.github.v3+json") -> dict | None:
    """
    GET url, return parsed JSON or None.
    Handles rate limiting with a sleep-and-retry (once).
    On error returns a sentinel string that includes the HTTP details.
    """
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
                return None                      # commit / repo gone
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


def resolve_commit_from_issue(issue_url: str, token: str | None) -> tuple[str | None, str | None]:
    """
    Given a GitHub issue URL, discover the fix commit SHA via the issue timeline.

    Returns (repo_url, sha) where repo_url is the canonical repo of the fix
    (may differ from the issue repo if the project was renamed or the fix lives
    in a related repo).
    Returns (None, None) if nothing could be found.

    Resolution priority (from the issue timeline):
      1. 'merged'       — commit_url gives canonical repo + SHA; most reliable
      2. 'referenced'   — commit_url gives canonical repo + SHA
      3. 'cross-referenced' with a merged PR → PR base repo + merge_commit_sha

    Using commit_url (not just commit_id + original repo) handles repos that
    were renamed after the issue was filed (e.g. gamestonkterminal → OpenBB).
    """
    if not issue_url or not isinstance(issue_url, str):
        return None, None

    match = re.match(r"https://github\.com/([^/]+)/([^/]+)/issues/(\d+)", issue_url.strip())
    if not match:
        return None, None

    owner, repo, issue_number = match.groups()
    fallback_repo_url = f"https://github.com/{owner}/{repo}"

    timeline_url = f"{GITHUB_API}/repos/{owner}/{repo}/issues/{issue_number}/timeline"
    events = _make_request(
        timeline_url,
        token,
        accept="application/vnd.github.mockingbird-preview+json",
    )

    if not isinstance(events, list):
        print(f"    [timeline] could not fetch — {events}", flush=True)
        return None, None

    def _repo_and_sha_from_commit_url(commit_url: str) -> tuple[str, str] | None:
        """
        Extract (repo_html_url, sha) from a GitHub commits API URL.
        e.g. https://api.github.com/repos/OpenBB-finance/OpenBB/commits/<sha>
        """
        m = re.match(r"https://api\.github\.com/repos/([^/]+)/([^/]+)/commits/([0-9a-f]+)", commit_url)
        if m:
            return f"https://github.com/{m.group(1)}/{m.group(2)}", m.group(3)
        return None

    pr_api_urls: list[str] = []

    for event in events:
        etype = event.get("event", "")
        commit_url = event.get("commit_url") or ""
        commit_id  = event.get("commit_id")  or ""

        # ── 1. merged: PR was merged — commit_url points to the canonical repo ──
        if etype == "merged" and commit_url:
            result = _repo_and_sha_from_commit_url(commit_url)
            if result:
                return result

        # ── 2. referenced: direct commit reference ────────────────────────────
        if etype == "referenced" and commit_id:
            if commit_url:
                result = _repo_and_sha_from_commit_url(commit_url)
                if result:
                    return result
            # fallback: assume issue repo (may 422 on renamed repos)
            return fallback_repo_url, commit_id

        # ── 3. cross-referenced: collect PR links for later ───────────────────
        if etype == "cross-referenced":
            src_issue  = (event.get("source") or {}).get("issue") or {}
            pr_api_url = (src_issue.get("pull_request") or {}).get("url")
            if pr_api_url:
                pr_api_urls.append(pr_api_url)

    # ── Fallback: try cross-referenced PRs, prefer merged ones ────────────────
    for pr_api_url in pr_api_urls:
        pr_data = _make_request(pr_api_url, token)
        if not isinstance(pr_data, dict):
            continue
        if pr_data.get("merged") and pr_data.get("merge_commit_sha"):
            base_html = (pr_data.get("base") or {}).get("repo", {}).get("html_url") or fallback_repo_url
            return base_html, pr_data["merge_commit_sha"]

    return None, None


def fetch_commit(repo_url: str, sha: str, token: str | None) -> dict:
    """
    Fetch one commit from the GitHub API.
    Returns a dict with keys: api_status, diff_lines, diff_files,
    changed_files, patch, buggy_code, fixed_code, has_test.
    """
    parts = repo_url.rstrip("/").split("/")
    if len(parts) < 2:
        return _empty("error")

    owner, repo = parts[-2], parts[-1]
    url = f"{GITHUB_API}/repos/{owner}/{repo}/commits/{sha}"
    data = _make_request(url, token)

    if data is None:
        return _empty("not_found")
    if not isinstance(data, dict):
        # sentinel string from _make_request: "rate_limited:..." or "error:..."
        status = "rate_limited" if str(data).startswith("rate_limited") else "error"
        return _empty(f"{status} — {data}")

    files = data.get("files", [])
    stats = data.get("stats", {})

    diff_lines = stats.get("additions", 0) + stats.get("deletions", 0)
    diff_files = len(files)
    file_names = [f["filename"] for f in files]

    # Collect patches only for relevant file types
    py_files = [f for f in files if Path(f["filename"]).suffix in RELEVANT_EXTENSIONS]

    combined_patch = "\n\n".join(
        f"# --- {f['filename']} ---\n{f.get('patch', '')}"
        for f in py_files if f.get("patch")
    )

    # buggy/fixed code excludes test files; source_files_count = non-test py files
    buggy_code, fixed_code, source_files_count = _extract_before_after(py_files)
    has_test = _has_test_file(file_names)
    has_exception_test = _has_exception_test(combined_patch)

    return {
        "api_status":           "ok",
        "diff_lines":           diff_lines,
        "diff_files":           diff_files,
        "source_files_count":   source_files_count,
        "changed_files":        json.dumps(file_names),
        "patch":                combined_patch,
        "buggy_code":           buggy_code,
        "fixed_code":           fixed_code,
        "has_test":             has_test,
        "has_exception_test":   has_exception_test,
    }


def fetch_issue_description(issue_url: str, token: str | None) -> tuple[str, str]:
    """
    Fetch the description text for a GitHub issue or PR link.

    Returns (url_type, description) where:
      url_type    'issue' | 'pull_request'
      description body text of the linked issue (str or None)

    If the URL points to a PR, tries to find the linked issue via:
      1. Closes/fixes/resolves #N keywords in the PR body
      2. Falls back to using the PR body itself as the description.
    """
    if not issue_url or not isinstance(issue_url, str):
        return None, None

    match = re.match(
        r"https://github\.com/([^/]+)/([^/]+)/(issues|pull)/(\d+)",
        issue_url.strip(),
    )
    if not match:
        return None, None

    owner, repo, path_type, number = match.groups()
    url_type = "issue" if path_type == "issues" else "pull_request"

    if url_type == "issue":
        api_url = f"{GITHUB_API}/repos/{owner}/{repo}/issues/{number}"
        data = _make_request(api_url, token)
        if isinstance(data, dict):
            return url_type, data.get("body") or ""
        print(f"    [issue fetch] {data}", flush=True)
        return url_type, None

    # PR path: fetch the PR, then find the linked issue
    pr_url = f"{GITHUB_API}/repos/{owner}/{repo}/pulls/{number}"
    pr_data = _make_request(pr_url, token)
    if not isinstance(pr_data, dict):
        print(f"    [pr fetch] {pr_data}", flush=True)
        return url_type, None

    pr_body = pr_data.get("body") or ""

    # Look for "closes #123", "fixes #123", "resolves #123" patterns
    linked = re.search(
        r"(?:closes?|fixes?|resolves?)\s+#(\d+)",
        pr_body,
        re.IGNORECASE,
    )
    if linked:
        issue_number = linked.group(1)
        issue_api = f"{GITHUB_API}/repos/{owner}/{repo}/issues/{issue_number}"
        issue_data = _make_request(issue_api, token)
        if isinstance(issue_data, dict):
            return url_type, issue_data.get("body") or ""

    # No linked issue found — use the PR body as the description
    return url_type, pr_body


def _empty(status: str) -> dict:
    return {
        "api_status":           status,
        "diff_lines":           None,
        "diff_files":           None,
        "source_files_count":   None,
        "changed_files":        None,
        "patch":                None,
        "buggy_code":           None,
        "fixed_code":           None,
        "has_test":             None,
        "has_exception_test":   None,
    }


def _has_exception_test(patch: str) -> bool:
    """
    Two-tier detector: returns True if any test file in the patch has
    explicit exception-assertion patterns (tier 1) or exception-named test
    functions (tier 2).
    """
    _TIER1 = re.compile(
        r"pytest\.raises\s*\(|assertraises\s*\(|@raises\s*\("
        r"|assertraisesregex\s*\(|assertraisesregexp\s*\(|pytest\.warns\s*\(",
        re.IGNORECASE,
    )
    _TIER2 = re.compile(
        r"def test_.*(?:raise|error|exception|invalid|fail)\w*\s*\(",
        re.IGNORECASE,
    )

    current_file: str | None = None
    in_test_file = False

    for raw_line in patch.splitlines():
        # Track which file we're in (patch format: "# --- filename ---")
        if raw_line.startswith("# --- ") and raw_line.endswith(" ---"):
            current_file = raw_line[6:-4]
            in_test_file = _is_test_file(current_file)
            continue

        if not in_test_file:
            continue

        # Only look at added lines (skip diff markers and removed lines)
        if not raw_line.startswith("+") or raw_line.startswith("+++"):
            continue

        line = raw_line[1:]
        if _TIER1.search(line) or _TIER2.search(line):
            return True

    return False


def _has_test_file(file_names: list[str]) -> bool:
    """Return True if any changed file is a test file."""
    return any(_is_test_file(f) for f in file_names)


def _is_test_file(filename: str) -> bool:
    """
    True if the file is a test file, detected by:
      - filename starts with 'test_'  (e.g. test_core.py)
      - filename ends with '_test.py' or '_tests.py'
      - any directory component in the path is 'test' or 'tests'
    Case-insensitive. Avoids false positives like 'attestation.py'.
    """
    p = Path(filename)
    name = p.stem.lower()
    if name.startswith("test_") or name.endswith("_test") or name.endswith("_tests"):
        return True
    return any(part.lower() in ("test", "tests") for part in p.parts[:-1])


def _classify_commit_type(commit_msg: str) -> str:
    """
    Classify the commit based on its message:
      'pr_merge'   — merge commit that only references a PR (no fix reference)
      'fix_commit' — direct fix commit (no merge pull request header)
      'both'       — merge commit that also references a closes/fixes issue
    """
    if not commit_msg or not isinstance(commit_msg, str):
        return "unknown"

    msg_lower = commit_msg.lower()
    is_pr_merge = msg_lower.lstrip().startswith("merge pull request")
    has_fix_ref = bool(
        re.search(r"(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\s+#\d+", msg_lower)
    )

    if is_pr_merge and has_fix_ref:
        return "both"
    if is_pr_merge:
        return "pr_merge"
    return "fix_commit"


def _extract_before_after(
    py_files: list[dict],
) -> tuple[str, str, int]:
    """
    Given a list of GitHub file objects (each with 'filename' and 'patch' keys),
    reconstruct the pre-fix (buggy) and post-fix (fixed) source code.

    Test files (filename contains 'test') are excluded from the output so
    the result focuses on the actual source change, not the accompanying tests.

    Each file's code block is prefixed with its filename as a header.

    Returns:
        buggy_code          — pre-fix source with filename headers, tests excluded
        fixed_code          — post-fix source with filename headers, tests excluded
        source_files_count  — number of non-test Python source files included
    """
    buggy_blocks: list[str] = []
    fixed_blocks: list[str] = []
    source_count = 0

    for f in py_files:
        filename = f["filename"]
        patch    = f.get("patch", "")

        if _is_test_file(filename) or not patch:
            continue

        source_count += 1
        buggy_lines: list[str] = []
        fixed_lines: list[str] = []

        for line in patch.splitlines():
            if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
                continue
            if line.startswith("-"):
                buggy_lines.append(line[1:])
            elif line.startswith("+"):
                fixed_lines.append(line[1:])
            else:
                # context line — appears in both
                content = line[1:] if line.startswith(" ") else line
                buggy_lines.append(content)
                fixed_lines.append(content)

        buggy_blocks.append(f"# {filename}\n" + "\n".join(buggy_lines))
        fixed_blocks.append(f"# {filename}\n" + "\n".join(fixed_lines))

    return (
        "\n\n".join(buggy_blocks),
        "\n\n".join(fixed_blocks),
        source_count,
    )


# ── Main ──────────────────────────────────────────────────────────────────────

def main(input_path: Path, output_path: Path, token: str | None):
    if not token:
        print("WARNING: no --github-token provided. Unauthenticated requests are limited "
              "to 60/hour and will fail fast on large datasets.", flush=True)

    df = pd.read_csv(input_path, index_col=0)
    print(f"Loaded {len(df)} rows from {input_path}")

    # Add enrichment columns if they don't exist yet (resumable)
    enrichment_cols = [
        "api_status", "diff_lines", "diff_files", "source_files_count",
        "changed_files", "patch", "buggy_code", "fixed_code",
        "has_test", "has_exception_test", "url_type", "issue_description", "commit_type",
    ]
    for col in enrichment_cols:
        if col not in df.columns:
            df[col] = None

    # Rows with no commit info but with an issue URL to resolve from
    needs_resolution = (
        (df["commit_fix"].isna() | df["repo_url"].isna()) &
        df["url_issue_x"].notna() &
        (df["api_status"] != "ok")
    )

    # Rows to process: has commit info AND not yet successfully fetched
    needs_commit_fetch = (
        df["commit_fix"].notna() &
        df["repo_url"].notna() &
        (df["api_status"] != "ok")
    )

    # Rows already ok but missing issue description columns
    needs_issue_fetch = (
        df["commit_fix"].notna() &
        df["repo_url"].notna() &
        (df["api_status"] == "ok") &
        (df["issue_description"].isna() | df["url_type"].isna())
    )

    print(f"  Already fully enriched:  {(df['api_status'] == 'ok').sum() - needs_issue_fetch.sum()}")
    print(f"  Commit data to fetch:    {needs_commit_fetch.sum()}")
    print(f"  Issue desc to fetch:     {needs_issue_fetch.sum()}")
    print(f"  No commit (resolve via issue timeline): {needs_resolution.sum()}")

    # ── Phase 0: resolve commit SHA from issue timeline for rows with no commit ─
    todo_resolve = df[needs_resolution].index.tolist()
    total_resolve = len(todo_resolve)
    resolved_ok = 0

    for i, idx in enumerate(todo_resolve, 1):
        row = df.loc[idx]
        if i % 25 == 1:
            print(f"  [resolve {i}/{total_resolve}] looking up issue timeline …", flush=True)

        resolved_repo, resolved_sha = resolve_commit_from_issue(row["url_issue_x"], token)

        if resolved_repo and resolved_sha:
            # Fetch commit data using the discovered SHA
            result = fetch_commit(resolved_repo, resolved_sha, token)
            status = result["api_status"]
            if status != "ok":
                print(f"  [resolve {i}/{total_resolve}] commit fetch failed: {status}", flush=True)
            else:
                resolved_ok += 1
                # Persist the discovered commit info back into the dataframe
                df.at[idx, "repo_url"]    = resolved_repo
                df.at[idx, "commit_fix"]  = resolved_sha
                df.at[idx, "commit_type"] = _classify_commit_type(row.get("commit_msg"))
            for col, val in result.items():
                df.at[idx, col] = val
        else:
            print(f"  [resolve {i}/{total_resolve}] no commit found — {row['url_issue_x']}", flush=True)
            df.at[idx, "api_status"] = "no_commit_found"

        if i % 50 == 0:
            df.to_csv(output_path)
            print(f"    checkpoint saved → {output_path}", flush=True)

        time.sleep(SLEEP_BETWEEN_REQS)

    if total_resolve:
        print(f"  Resolution complete: {resolved_ok}/{total_resolve} commits found via issue timeline")

    # ── Phase 1: fetch commit data ─────────────────────────────────────────────
    todo_commits = df[needs_commit_fetch].index.tolist()
    total = len(todo_commits)
    consecutive_errors = 0

    for i, idx in enumerate(todo_commits, 1):
        row = df.loc[idx]
        result = fetch_commit(row["repo_url"], row["commit_fix"], token)
        status = result["api_status"]

        # Always print — show ok every 25 rows, errors/warnings immediately
        if status != "ok":
            owner_repo = "/".join(str(row["repo_url"]).rstrip("/").split("/")[-2:])
            print(f"  [commit {i}/{total}] {status} — {owner_repo} @ {str(row['commit_fix'])[:12]}", flush=True)
            consecutive_errors += 1
            if consecutive_errors >= 5:
                df.to_csv(output_path)
                raise SystemExit(
                    f"\n  Aborting: {consecutive_errors} consecutive API errors. "
                    f"Check your token/rate limit. Progress saved to {output_path}."
                )
        else:
            consecutive_errors = 0
            if i % 25 == 1:
                print(f"  [commit {i}/{total}] ok …", flush=True)

        for col, val in result.items():
            df.at[idx, col] = val

        # Compute commit_type from commit message
        df.at[idx, "commit_type"] = _classify_commit_type(row.get("commit_msg"))

        if i % 50 == 0:
            df.to_csv(output_path)
            print(f"    checkpoint saved → {output_path}", flush=True)

        time.sleep(SLEEP_BETWEEN_REQS)

    # Backfill commit_type for rows that were already ok (no re-fetch needed)
    needs_commit_type = (
        df["api_status"] == "ok") & df["commit_type"].isna()
    if needs_commit_type.any():
        df.loc[needs_commit_type, "commit_type"] = (
            df.loc[needs_commit_type, "commit_msg"].apply(_classify_commit_type)
        )

    # Backfill has_test for rows that were already ok (computed from existing data)
    needs_has_test = (df["api_status"] == "ok") & df["has_test"].isna() & df["changed_files"].notna()
    if needs_has_test.any():
        def _has_test_from_json(files_json):
            try:
                return _has_test_file(json.loads(files_json))
            except Exception:
                return None
        df.loc[needs_has_test, "has_test"] = (
            df.loc[needs_has_test, "changed_files"].apply(_has_test_from_json)
        )

    # Backfill has_exception_test for rows that were already ok (computed from patch)
    if "has_exception_test" not in df.columns:
        df["has_exception_test"] = None
    needs_exception_test = (
        (df["api_status"] == "ok") &
        df["has_exception_test"].isna() &
        df["patch"].notna()
    )
    if needs_exception_test.any():
        df.loc[needs_exception_test, "has_exception_test"] = (
            df.loc[needs_exception_test, "patch"].apply(_has_exception_test)
        )

    # Backfill source_files_count for already-ok rows using patch column
    needs_source_count = (
        (df["api_status"] == "ok") &
        df["source_files_count"].isna() &
        df["patch"].notna()
    )
    if needs_source_count.any():
        def _count_source_files_from_patch(patch: str) -> int:
            """Count non-test Python files in a combined patch string."""
            count = 0
            for line in str(patch).splitlines():
                if line.startswith("# --- ") and line.endswith(" ---"):
                    filename = line[6:-4]
                    if not _is_test_file(filename):
                        count += 1
            return count
        df.loc[needs_source_count, "source_files_count"] = (
            df.loc[needs_source_count, "patch"].apply(_count_source_files_from_patch)
        )

    # ── Phase 2: fetch issue descriptions ─────────────────────────────────────
    todo_issues = df[needs_issue_fetch | needs_commit_fetch].index.tolist()
    # For newly fetched commits, also grab their issue description
    todo_issues = df[
        (df["api_status"] == "ok") &
        (df["issue_description"].isna() | df["url_type"].isna()) &
        df["url_issue_x"].notna()
    ].index.tolist()
    total_issues = len(todo_issues)

    consecutive_errors = 0
    for i, idx in enumerate(todo_issues, 1):
        row = df.loc[idx]
        url_type, description = fetch_issue_description(row["url_issue_x"], token)

        # Log errors immediately; log ok progress every 25 rows
        if description is None and url_type is not None:
            print(f"  [issue {i}/{total_issues}] ERROR fetching — {row['url_issue_x']}", flush=True)
            consecutive_errors += 1
            if consecutive_errors >= 5:
                df.to_csv(output_path)
                raise SystemExit(
                    f"\n  Aborting: {consecutive_errors} consecutive API errors. "
                    f"Check your token/rate limit. Progress saved to {output_path}."
                )
        else:
            consecutive_errors = 0
            if i % 25 == 1:
                print(f"  [issue {i}/{total_issues}] ok …", flush=True)

        df.at[idx, "url_type"] = url_type
        df.at[idx, "issue_description"] = description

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
    print(f"  source_files_count (non-test py) — mean: {ok['source_files_count'].mean():.1f}, "
          f"max: {ok['source_files_count'].max()}")

    print(f"\nhas_test breakdown (ok rows):")
    print(ok["has_test"].value_counts(dropna=False).to_string())

    print(f"\nhas_exception_test breakdown (ok rows):")
    print(ok["has_exception_test"].value_counts(dropna=False).to_string())

    print(f"\nurl_type breakdown (ok rows):")
    print(ok["url_type"].value_counts(dropna=False).to_string())

    print(f"\ncommit_type breakdown (ok rows):")
    print(ok["commit_type"].value_counts(dropna=False).to_string())

    unresolved = (df["api_status"] == "no_commit_found") | (
        df["commit_fix"].isna() & df["repo_url"].isna() & df["api_status"].isna()
    )
    print(f"\nRows still without commit data: {unresolved.sum()}")
    print("  → Could not resolve a fix commit from the issue timeline.")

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
