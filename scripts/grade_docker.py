"""
grade_docker.py
---------------
LLM-as-judge grader for Docker eval runs in judge mode.

Reads response.txt files written by run_docker_eval.py --eval-mode judge,
loads ground truth from the dataset CSV, and grades each response using
Claude. Produces grade.json per (bug_id, config) pair and summary_judge.md.

Resumable: skips (id, config) pairs where grade.json already exists.

Usage:
  # Claude Pro subscription (default)
  python scripts/grade_docker.py \\
    --run-dir results/run_<timestamp>

  # Anthropic API key
  python scripts/grade_docker.py \\
    --run-dir results/run_<timestamp> \\
    --backend api --api-key KEY
"""

import argparse
import json
import time
from pathlib import Path

import anthropic
import pandas as pd

import grade_eval
from grade_eval import (
    SLEEP_BETWEEN,
    ANTI_PATTERNS_DOC,
    _call_grader,
    _extract_model_fix,
    _extract_buggy_code,
    grade_response,
    grade_anti_patterns,
    build_summary,
    build_markdown,
    GRADE_PROMPT,
    ANTI_PATTERN_GRADE_PROMPT,
)

_PROJECT_ROOT = Path(__file__).parent.parent
DEFAULT_INPUT = _PROJECT_ROOT / "dataset/eval_set_judge.csv"

MODEL_ALIASES = {
    "haiku":  "claude-haiku-4-5-20251001",
    "sonnet": "claude-sonnet-4-6",
    "opus":   "claude-opus-4-7",
}


def _load_dataset(input_path: Path) -> dict[int, dict]:
    """Return {bug_id: row_dict} from the dataset CSV."""
    df = pd.read_csv(input_path, index_col=0)
    df = df.reset_index(drop=False)
    if "id" not in df.columns:
        df["id"] = df.index
    return {int(row["id"]): row.to_dict() for _, row in df.iterrows()}


def _build_prompt(row: dict) -> str:
    """Reconstruct the prompt text for a dataset row (mirrors run_docker_eval.py)."""
    pm = str(row.get("prompt_minimal") or "").strip()
    if pm:
        return pm

    PROMPT_SINGLE = (
        "Language: Python\n"
        "Inspect the following code for an exception handling bug.\n\n"
        "Issue description:\n{issue}\n\n"
        "[Code]\n```python\n{code}\n```\n\n"
        "Repair only the smallest buggy code region. "
        "Return only valid JSON using this schema:\n"
        '{{\n  "fix": "corrected code",\n  "explanation": "brief description of the repair"\n}}'
    )
    PROMPT_MULTI = (
        "Language: Python\n"
        "Inspect the following code for an exception handling bug. "
        "The change spans multiple files.\n\n"
        "Issue description:\n{issue}\n\n"
        "{code}\n\n"
        "Repair only the smallest buggy code region in each file. "
        "Return only valid JSON using this schema:\n"
        '{{\n  "fixes": {{"<filename>": "corrected code", ...}},\n  "explanation": "brief description of the repair"\n}}'
    )

    issue = str(row.get("issue_description") or "no issue description available")
    code  = str(row.get("buggy_code") or "")
    if "# ---" in code:
        return PROMPT_MULTI.format(issue=issue, code=code)
    return PROMPT_SINGLE.format(issue=issue, code=code)


def _build_resp_dict(
    bug_id: int,
    config: str,
    response_text: str,
    row: dict,
) -> dict:
    """Build the resp dict expected by grade_response() and grade_anti_patterns()."""
    prompt_text = _build_prompt(row)
    eh_fix = str(row.get("eh_patch") or row.get("patch") or row.get("fixed_code") or "")
    return {
        "prompt_id":               bug_id,
        "config":                  config,
        "root_cause":              row.get("root_cause_grp", ""),
        "fix_group":               row.get("fix_grp", ""),
        "project":                 row.get("project", ""),
        "prompt_used":             prompt_text,
        "response_text":           response_text,
        "ground_truth_root_cause": row.get("root_cause_grp", ""),
        "ground_truth_fix_group":  row.get("fix_grp", ""),
        "ground_truth_fix":        str(row.get("patch") or row.get("fixed_code") or ""),
        "ground_truth_eh_fix":     eh_fix,
    }


def main(run_dir: Path, api_key: str | None, input_path: Path, model: str):
    grade_eval.GRADER_MODEL = model
    if grade_eval._BACKEND == "api":
        if not api_key:
            import os
            api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise SystemExit("--api-key is required when --backend=api")
        client = anthropic.Anthropic(api_key=api_key)
    else:
        client = None
        print("Backend: Claude Pro subscription (claude CLI)")
    dataset = _load_dataset(input_path)

    response_files = sorted(run_dir.glob("*/*/response.txt"))
    if not response_files:
        print(f"No response.txt files found in {run_dir}")
        print("Run: python scripts/run_docker_eval.py --eval-mode judge --run-dir <dir>")
        return

    print(f"Found {len(response_files)} response.txt files in {run_dir}")

    all_grades: list[dict] = []
    total = len(response_files)

    for i, rf in enumerate(response_files, 1):
        config  = rf.parent.name          # with_skill | without_skill
        bug_id  = int(rf.parent.parent.name)
        grade_f = rf.parent / "grade.json"

        if grade_f.exists():
            raw = grade_f.read_text().strip()
            if raw:
                cached = json.loads(raw)
                if "anti_patterns_introduced" not in cached:
                    print(f"  [{i}/{total}] id={bug_id} {config} — back-fill anti-patterns …",
                          end=" ", flush=True)
                    if bug_id not in dataset:
                        print(f"SKIP (bug_id {bug_id} not in dataset)")
                        all_grades.append(cached)
                        continue
                    row  = dataset[bug_id]
                    resp = _build_resp_dict(bug_id, config, rf.read_text(), row)
                    try:
                        ap = grade_anti_patterns(client, resp)
                        cached.update(ap)
                        grade_f.write_text(json.dumps(cached, indent=2))
                        print("!" if cached["anti_patterns_introduced"] else "✓")
                    except Exception as exc:
                        print(f"ERROR: {exc}")
                    time.sleep(SLEEP_BETWEEN)
                all_grades.append(cached)
                continue
            grade_f.unlink()

        if bug_id not in dataset:
            print(f"  [{i}/{total}] id={bug_id} {config} — SKIP (not in dataset {input_path})")
            continue

        response_text = rf.read_text().strip()
        if not response_text:
            print(f"  [{i}/{total}] id={bug_id} {config} — SKIP (empty response.txt)")
            continue

        row  = dataset[bug_id]
        resp = _build_resp_dict(bug_id, config, response_text, row)

        print(f"  [{i}/{total}] id={bug_id} {config} …", end=" ", flush=True)
        try:
            grade = grade_response(client, resp)
            time.sleep(SLEEP_BETWEEN)
            ap_grade = grade_anti_patterns(client, resp)
            grade.update(ap_grade)
            grade_f.write_text(json.dumps(grade, indent=2))
            all_grades.append(grade)
            rc  = "✓" if grade["root_cause_correct"]       else "✗"
            fp  = "✓" if grade["fix_pattern_correct"]      else "✗"
            sem = "✓" if grade["fix_semantically_correct"] else "✗"
            ap  = "!" if grade["anti_patterns_introduced"] else "✓"
            print(f"rc={rc} fp={fp} sem={sem} ap={ap}")
        except Exception as exc:
            print(f"ERROR: {exc}")

        time.sleep(SLEEP_BETWEEN)

    if not all_grades:
        print("No grades produced.")
        return

    summary   = build_summary(all_grades)
    report_md = build_markdown(summary)

    (run_dir / "summary_judge.json").write_text(json.dumps(summary, indent=2))
    (run_dir / "summary_judge.md").write_text(report_md)

    print(f"\n{'─' * 60}")
    print(report_md)
    print(f"\nSaved: {run_dir}/summary_judge.json and summary_judge.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--backend", default="subscription",
                        choices=["subscription", "api"],
                        help="'subscription' uses the claude CLI (default); "
                             "'api' uses the Anthropic SDK (requires --api-key)")
    parser.add_argument("--api-key", default=None,
                        help="Anthropic API key (only needed with --backend=api)")
    parser.add_argument("--model",   default="haiku",
                        choices=["haiku", "sonnet", "opus"],
                        help="Grader model: haiku=claude-haiku-4-5-20251001 (default), "
                             "sonnet=claude-sonnet-4-6, opus=claude-opus-4-7")
    parser.add_argument("--input",   default=DEFAULT_INPUT, type=Path,
                        help=f"Dataset CSV (default: {DEFAULT_INPUT})")
    args = parser.parse_args()
    grade_eval._BACKEND = args.backend
    model = MODEL_ALIASES[args.model]
    print(f"Grader model:  {args.model}  ({model})")
    main(args.run_dir, args.api_key, args.input, model)
