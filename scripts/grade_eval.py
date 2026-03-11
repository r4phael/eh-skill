"""
grade_eval.py
-------------
Grades the responses produced by run_eval.py using Claude as judge.

For each response it checks three things:
  1. root_cause_correct   — did the model identify the correct root cause?
  2. fix_pattern_correct  — did the model apply the correct fix pattern?
  3. fix_semantically_correct — is the proposed fix semantically equivalent
                                to the ground truth fix?

Produces:
  results/run_<ts>/grades/<id>_<config>_grade.json   — per-response grade
  results/run_<ts>/summary.json                       — aggregate metrics
  results/run_<ts>/summary.md                         — human-readable report

Usage:
  python scripts/grade_eval.py --run-dir results/run_<timestamp> --api-key KEY
"""

import argparse
import json
import time
from pathlib import Path

import anthropic
import pandas as pd

GRADER_MODEL  = "claude-sonnet-4-6"
MAX_TOKENS    = 1024
TEMPERATURE   = 0.0
SLEEP_BETWEEN = 0.5

# ── Grading prompt ─────────────────────────────────────────────────────────────

GRADE_PROMPT = """\
You are grading an AI model's response to a Python exception handling bug fix task.

## Original prompt given to the model
{prompt}

## Ground truth
- Root cause category: {ground_truth_root_cause}
- Fix pattern category: {ground_truth_fix_group}
- Ground truth fix (from the actual commit):
```python
{ground_truth_fix}
```

## Model's response
{response}

## Your task
Evaluate the model's response on three criteria. Answer with a JSON object only — no explanation outside the JSON.

```json
{{
  "root_cause_correct": true/false,
  "root_cause_evidence": "quote or reason",
  "fix_pattern_correct": true/false,
  "fix_pattern_evidence": "quote or reason",
  "fix_semantically_correct": true/false,
  "fix_semantic_evidence": "quote or reason"
}}
```

Grading criteria:
- root_cause_correct: The model correctly identifies the type of exception handling bug \
(e.g., unhandled exception, incorrect re-raising, wrong exception type, etc.). \
It does NOT need to use the exact category name — conceptual correctness counts.
- fix_pattern_correct: The model's proposed fix applies the right pattern \
(e.g., adds try/except, uses raise...from, improves error message, adds raise condition). \
The fix approach must match what the ground truth fix does.
- fix_semantically_correct: The model's actual code fix is semantically equivalent \
to the ground truth fix — it achieves the same result even if expressed differently. \
A partially correct fix that addresses the main issue but misses minor details counts as false.
"""

# ── Grader ────────────────────────────────────────────────────────────────────

def grade_response(client: anthropic.Anthropic, resp: dict) -> dict:
    prompt = GRADE_PROMPT.format(
        prompt=resp["prompt_used"][:3000],
        ground_truth_root_cause=resp["ground_truth_root_cause"],
        ground_truth_fix_group=resp["ground_truth_fix_group"],
        ground_truth_fix=resp.get("ground_truth_fix", "")[:1500],
        response=resp.get("response_text", "")[:3000],
    )

    message = client.messages.create(
        model=GRADER_MODEL,
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )

    text = message.content[0].text.strip()

    # Extract JSON from markdown code block if present
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0].strip()
    elif "```" in text:
        text = text.split("```")[1].split("```")[0].strip()

    grades = json.loads(text)
    return {
        "prompt_id":                 resp["prompt_id"],
        "config":                    resp["config"],
        "root_cause":                resp["root_cause"],
        "fix_group":                 resp["fix_group"],
        "project":                   resp["project"],
        "root_cause_correct":        grades["root_cause_correct"],
        "root_cause_evidence":       grades.get("root_cause_evidence", ""),
        "fix_pattern_correct":       grades["fix_pattern_correct"],
        "fix_pattern_evidence":      grades.get("fix_pattern_evidence", ""),
        "fix_semantically_correct":  grades["fix_semantically_correct"],
        "fix_semantic_evidence":     grades.get("fix_semantic_evidence", ""),
    }


# ── Summary report ─────────────────────────────────────────────────────────────

def build_summary(grades: list[dict]) -> dict:
    df = pd.DataFrame(grades)

    def agg(subset):
        return {
            "n":                         len(subset),
            "root_cause_acc":            round(subset["root_cause_correct"].mean(), 3),
            "fix_pattern_acc":           round(subset["fix_pattern_correct"].mean(), 3),
            "fix_semantic_acc":          round(subset["fix_semantically_correct"].mean(), 3),
        }

    overall = {}
    for config in ["with_skill", "without_skill"]:
        overall[config] = agg(df[df["config"] == config])

    by_rc = {}
    for rc in df["root_cause"].unique():
        by_rc[rc] = {}
        for config in ["with_skill", "without_skill"]:
            subset = df[(df["root_cause"] == rc) & (df["config"] == config)]
            by_rc[rc][config] = agg(subset) if len(subset) else {}

    return {"overall": overall, "by_root_cause": by_rc}


def build_markdown(summary: dict) -> str:
    lines = ["# Evaluation Summary", ""]

    lines += ["## Overall", ""]
    lines += ["| Metric | with_skill | without_skill | Δ |",
               "|---|---|---|---|"]
    ws  = summary["overall"]["with_skill"]
    wos = summary["overall"]["without_skill"]
    for key, label in [
        ("root_cause_acc",   "Root cause identification"),
        ("fix_pattern_acc",  "Fix pattern accuracy"),
        ("fix_semantic_acc", "Fix semantic correctness"),
    ]:
        delta = round(ws[key] - wos[key], 3)
        sign  = "+" if delta >= 0 else ""
        lines.append(f"| {label} | {ws[key]:.1%} | {wos[key]:.1%} | {sign}{delta:.1%} |")

    lines += ["", f"N (per config): {ws['n']}", ""]

    lines += ["## By Root Cause", ""]
    for rc, configs in summary["by_root_cause"].items():
        lines.append(f"### {rc}")
        lines += ["| Metric | with_skill | without_skill | Δ |",
                   "|---|---|---|---|"]
        ws_rc  = configs.get("with_skill", {})
        wos_rc = configs.get("without_skill", {})
        if ws_rc and wos_rc:
            for key, label in [
                ("root_cause_acc",   "Root cause id"),
                ("fix_pattern_acc",  "Fix pattern"),
                ("fix_semantic_acc", "Fix semantic"),
            ]:
                delta = round(ws_rc[key] - wos_rc[key], 3)
                sign  = "+" if delta >= 0 else ""
                lines.append(
                    f"| {label} | {ws_rc[key]:.1%} ({ws_rc['n']})"
                    f" | {wos_rc[key]:.1%} ({wos_rc['n']})"
                    f" | {sign}{delta:.1%} |"
                )
        lines.append("")

    return "\n".join(lines)


# ── Main ──────────────────────────────────────────────────────────────────────

def main(run_dir: Path, api_key: str):
    client    = anthropic.Anthropic(api_key=api_key)
    resp_dir  = run_dir / "responses"
    grade_dir = run_dir / "grades"
    grade_dir.mkdir(exist_ok=True)

    response_files = sorted(resp_dir.glob("*.json"))
    print(f"Found {len(response_files)} response files in {resp_dir}")

    all_grades = []
    for i, rf in enumerate(response_files, 1):
        resp = json.loads(rf.read_text())

        if resp.get("status") != "ok":
            print(f"  [{i}/{len(response_files)}] SKIP {rf.name} (status={resp.get('status')})")
            continue

        grade_path = grade_dir / rf.name.replace(".json", "_grade.json")
        if grade_path.exists():
            all_grades.append(json.loads(grade_path.read_text()))
            continue

        print(f"  [{i}/{len(response_files)}] grading {rf.name} …", end=" ", flush=True)
        try:
            grade = grade_response(client, resp)
            grade_path.write_text(json.dumps(grade, indent=2))
            all_grades.append(grade)
            rc  = "✓" if grade["root_cause_correct"]       else "✗"
            fp  = "✓" if grade["fix_pattern_correct"]      else "✗"
            sem = "✓" if grade["fix_semantically_correct"] else "✗"
            print(f"rc={rc} fp={fp} sem={sem}")
        except Exception as e:
            print(f"ERROR: {e}")

        time.sleep(SLEEP_BETWEEN)

    if not all_grades:
        print("No grades produced.")
        return

    summary    = build_summary(all_grades)
    report_md  = build_markdown(summary)

    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    (run_dir / "summary.md").write_text(report_md)

    print(f"\n{'─'*60}")
    print(report_md)
    print(f"\nSaved: {run_dir}/summary.json and summary.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--api-key", required=True)
    args = parser.parse_args()
    main(args.run_dir, args.api_key)
