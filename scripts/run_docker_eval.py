"""
run_docker_eval.py
------------------
Orchestrates one Docker container per (bug, config) pair and collects results.

Two evaluation modes (--eval-mode):
  test  (default) — clones repo, runs tests before/after Claude Code repair;
                    measures bug reproduction and fix plausibility via exit codes.
                    Input: dataset/eval_set_docker.csv
  judge           — skips repo/tests; Claude Code returns a text response;
                    results are graded afterwards by scripts/grade_docker.py.
                    Input: dataset/eval_set_judge.csv

Resumable: skips rows where result.json already exists.

Usage:
  # Claude Pro subscription (default) — mounts ~/.claude into each container
  python scripts/run_docker_eval.py \\
    [--eval-mode test|judge] \\
    [--input PATH] \\
    [--run-dir results/run_<timestamp>] \\
    [--limit N] \\
    [--concurrency 4]

  # Anthropic API key
  python scripts/run_docker_eval.py \\
    --backend api --api-key KEY \\
    [--eval-mode test|judge]
"""

import argparse
import base64
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd

DEFAULT_INPUT_TEST  = Path("dataset/eval_set_docker.csv")
DEFAULT_INPUT_JUDGE = Path("dataset/eval_set_judge.csv")
DOCKER_IMAGE        = "eh-eval-base:latest"
CONFIGS             = ["without_skill", "with_skill"]

MODEL_ALIASES = {
    "haiku":  "claude-haiku-4-5-20251001",
    "sonnet": "claude-sonnet-4-6",
    "opus":   "claude-opus-4-7",
}

# Prompt template used in judge mode when prompt_minimal column is absent
_PROMPT_MINIMAL_SINGLE = """\
Language: Python
Inspect the following code for an exception handling bug.

Issue description:
{issue_description}

[Code]
```python
{code}
```

Repair only the smallest buggy code region. \
Return only valid JSON using this schema:
{{
  "fix": "corrected code",
  "explanation": "brief description of the repair"
}}\
"""

_PROMPT_MINIMAL_MULTI = """\
Language: Python
Inspect the following code for an exception handling bug. \
The change spans multiple files.

Issue description:
{issue_description}

{code}

Repair only the smallest buggy code region in each file. \
Return only valid JSON using this schema:
{{
  "fixes": {{"<filename>": "corrected code", ...}},
  "explanation": "brief description of the repair"
}}\
"""


def _load_skill_content() -> str:
    parts = []
    for path in (
        Path("SKILL.md"),
        Path("references/catalog.md"),
        Path("examples/worked-examples.md"),
    ):
        if path.exists():
            parts.append(path.read_text())
    return "\n\n".join(parts)


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _build_prompt(row: dict) -> str:
    """Return prompt_minimal if present; otherwise build inline from issue+code."""
    pm = str(row.get("prompt_minimal") or "").strip()
    if pm:
        return pm
    issue = str(row.get("issue_description") or "no issue description available")
    code  = str(row.get("buggy_code") or "")
    # Multi-file if buggy_code contains multiple file sections
    if "# ---" in code:
        return _PROMPT_MINIMAL_MULTI.format(issue_description=issue, code=code)
    return _PROMPT_MINIMAL_SINGLE.format(issue_description=issue, code=code)


def _parse_test_results(log: str) -> tuple[int | None, int | None, bool]:
    pre        = re.search(r"pre_repair_exit=(\d+)",  log)
    post       = re.search(r"post_repair_exit=(\d+)", log)
    install_ok = bool(re.search(r"install_ok=1", log))
    return (
        int(pre.group(1))  if pre  else None,
        int(post.group(1)) if post else None,
        install_ok,
    )


def _parse_judge_results(log: str) -> bool:
    return bool(re.search(r"response_saved=1", log))


def run_one(
    row: dict,
    config: str,
    run_dir: Path,
    api_key: str | None,
    skill_content: str,
    eval_mode: str,
    model: str,
    backend: str = "subscription",
) -> dict:
    row_id   = row["id"]
    out_dir  = run_dir / str(row_id) / config
    result_f = out_dir / "result.json"

    if result_f.exists():
        return json.loads(result_f.read_text())

    out_dir.mkdir(parents=True, exist_ok=True)

    skill_b64  = _b64(skill_content) if config == "with_skill" else ""
    prompt_b64 = _b64(_build_prompt(row))

    # Auth flags: mount ~/.claude (subscription) or inject API key (api)
    if backend == "subscription":
        auth_flags = ["-v", f"{Path.home() / '.claude'}:/root/.claude"]
    else:
        auth_flags = ["-e", f"ANTHROPIC_API_KEY={api_key}"]

    fix_sha = str(row.get("commit_fix", "") or "")
    if eval_mode == "judge":
        env_flags = [
            "-e", f"EVAL_MODE=judge",
            "-e", f"REPO_CLONE_URL={row.get('repo_url', '')}",
            "-e", f"FIX_SHA={fix_sha}",
            "-e", f"PROMPT={prompt_b64}",
            "-e", f"CONFIG={config}",
            "-e", f"SKILL_CONTENT={skill_b64}",
            "-e", f"CLAUDE_MODEL={model}",
        ]
    else:
        env_flags = [
            "-e", f"EVAL_MODE=test",
            "-e", f"REPO_CLONE_URL={row['repo_clone_url']}",
            "-e", f"PARENT_SHA={row['parent_sha']}",
            "-e", f"FIX_SHA={fix_sha}",
            "-e", f"FAILING_TESTS={row['failing_tests']}",
            "-e", f"PROMPT={prompt_b64}",
            "-e", f"CONFIG={config}",
            "-e", f"SKILL_CONTENT={skill_b64}",
            "-e", f"CLAUDE_MODEL={model}",
        ]

    cmd = [
        "docker", "run", "--rm",
        "--network=host",
        "-v", f"{out_dir.resolve()}:/results",
        *auth_flags,
        *env_flags,
        DOCKER_IMAGE,
        "run_instance",
    ]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        log = proc.stdout + proc.stderr
    except subprocess.TimeoutExpired:
        log = "TIMEOUT"

    (out_dir / "container.log").write_text(log)

    if eval_mode == "judge":
        response_saved = _parse_judge_results(log)
        _, _, install_ok = _parse_test_results(log)
        result = {
            "id":             row_id,
            "config":         config,
            "root_cause":     row.get("root_cause_grp", ""),
            "project":        row.get("project", ""),
            "eval_mode":      "judge",
            "install_ok":     install_ok,
            "response_saved": response_saved,
        }
    else:
        pre_exit, post_exit, install_ok = _parse_test_results(log)
        reproduced = pre_exit is not None and pre_exit != 0
        plausible  = post_exit is not None and post_exit == 0
        result = {
            "id":               row_id,
            "config":           config,
            "root_cause":       row.get("root_cause_grp", ""),
            "project":          row.get("project", ""),
            "eval_mode":        "test",
            "install_ok":       install_ok,
            "pre_repair_exit":  pre_exit,
            "post_repair_exit": post_exit,
            "reproduced":       reproduced,
            "plausible":        plausible,
        }

    result_f.write_text(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backend",     default="subscription",
                        choices=["subscription", "api"],
                        help="'subscription' mounts ~/.claude into containers (default); "
                             "'api' injects ANTHROPIC_API_KEY (requires --api-key)")
    parser.add_argument("--api-key",     default=None,
                        help="Anthropic API key (only needed with --backend=api)")
    parser.add_argument("--eval-mode",   default="test", choices=["test", "judge"],
                        help="'test' (exit-code based) or 'judge' (LLM-as-judge)")
    parser.add_argument("--model",       default="sonnet",
                        choices=["haiku", "sonnet", "opus"],
                        help="Claude model for repair: haiku=claude-haiku-4-5-20251001, "
                             "sonnet=claude-sonnet-4-6 (default), opus=claude-opus-4-7")
    parser.add_argument("--input",       default=None, type=Path,
                        help="Input CSV (defaults to eval_set_docker.csv for test, "
                             "eval_set_judge.csv for judge)")
    parser.add_argument("--run-dir",     default=None, type=Path)
    parser.add_argument("--limit",       default=None, type=int)
    parser.add_argument("--concurrency", default=4, type=int)
    args = parser.parse_args()

    backend   = args.backend
    api_key   = args.api_key
    if backend == "api":
        if not api_key:
            import os
            api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise SystemExit("--api-key is required when --backend=api")
    else:
        claude_home = Path.home() / ".claude"
        if not claude_home.exists():
            raise SystemExit(f"~/.claude not found ({claude_home}). Is Claude Code logged in?")

    eval_mode = args.eval_mode
    model     = MODEL_ALIASES[args.model]
    input_path = args.input or (DEFAULT_INPUT_JUDGE if eval_mode == "judge" else DEFAULT_INPUT_TEST)

    df = pd.read_csv(input_path, index_col=0)
    df = df.reset_index(drop=False)
    if "id" not in df.columns:
        df["id"] = df.index

    if args.limit:
        df = df.head(args.limit)

    run_dir = args.run_dir or Path(f"results/run_{datetime.now().strftime('%Y%m%dT%H%M%S')}")
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"Backend:       {backend}" + (" (mounting ~/.claude)" if backend == "subscription" else ""))
    print(f"Eval mode:     {eval_mode}")
    print(f"Model:         {args.model}  ({model})")
    print(f"Input:         {input_path}  ({len(df)} bugs)")
    print(f"Run directory: {run_dir}")

    skill_content = _load_skill_content()

    rows  = df.to_dict("records")
    tasks = [(row, cfg) for row in rows for cfg in CONFIGS]
    total = len(tasks)
    done  = 0

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = {
            pool.submit(run_one, row, cfg, run_dir, api_key, skill_content, eval_mode, model, backend): (row, cfg)
            for row, cfg in tasks
        }
        for fut in as_completed(futures):
            row, cfg = futures[fut]
            done += 1
            try:
                result = fut.result()
                if eval_mode == "judge":
                    print(
                        f"[{done}/{total}] id={row['id']} config={cfg} "
                        f"→ install_ok={result.get('install_ok')} "
                        f"response_saved={result.get('response_saved')}",
                        flush=True,
                    )
                else:
                    print(
                        f"[{done}/{total}] id={row['id']} config={cfg} "
                        f"→ install_ok={result.get('install_ok')} "
                        f"reproduced={result.get('reproduced')} "
                        f"plausible={result.get('plausible')}",
                        flush=True,
                    )
            except Exception as exc:
                print(f"[{done}/{total}] id={row['id']} config={cfg} → ERROR: {exc}", flush=True)

    print(f"\nDone. Results in {run_dir}")
    if eval_mode == "judge":
        print(f"Next: python scripts/grade_docker.py --run-dir {run_dir}")
    else:
        print(f"Next: python scripts/summarize_docker.py --run-dir {run_dir}")


if __name__ == "__main__":
    main()
