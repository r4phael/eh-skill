"""
grade_eval.py
-------------
Grades the responses produced by run_eval.py using Claude as judge.

For each response it checks four things:
  1. root_cause_correct        — did the model identify the correct root cause?
  2. fix_pattern_correct       — did the model apply the correct fix pattern?
  3. fix_semantically_correct  — is the proposed fix semantically equivalent
                                 to the ground truth fix?
  4. anti_patterns_introduced  — does the fix introduce exception handling
                                 anti-patterns (swallowing, bare except, etc.)?

Produces:
  results/run_<ts>/grades/<id>_<config>_grade.json   — per-response grade
  results/run_<ts>/summary.json                       — aggregate metrics
  results/run_<ts>/summary.md                         — human-readable report

Usage:
  # Claude Pro subscription (default)
  python scripts/grade_eval.py --run-dir results/run_<timestamp>

  # Anthropic API key
  python scripts/grade_eval.py --run-dir results/run_<timestamp> --backend api --api-key KEY
"""

import argparse
import json
import subprocess
import time
from pathlib import Path

import anthropic
import pandas as pd

# ── Backend ───────────────────────────────────────────────────────────────────
# "subscription" uses the `claude` CLI (Claude Pro / Max plan, no API key needed)
# "api"          uses the Anthropic Python SDK (requires --api-key)
_BACKEND = "subscription"

GRADER_MODEL  = "claude-sonnet-4-6"
MAX_TOKENS    = 1024
TEMPERATURE   = 0.0
SLEEP_BETWEEN = 0.5

# ── Reference documents ────────────────────────────────────────────────────────

_REFERENCES_DIR = Path(__file__).parent.parent / "references"

def _load_reference(filename: str) -> str:
    path = _REFERENCES_DIR / filename
    return path.read_text() if path.exists() else ""

ANTI_PATTERNS_DOC = _load_reference("anti_patterns.md")

# ── Grading prompts ─────────────────────────────────────────────────────────────

GRADE_PROMPT = """\
You are grading an AI model's response to a Python exception handling bug fix task.

## Original prompt given to the model
{prompt}

## Ground truth
- Root cause category: {ground_truth_root_cause}
- Fix pattern category: {ground_truth_fix_group}
- Ground truth fix (EH-scoped — only the lines that touch except/raise/try/finally \
and their immediate context, test files excluded):
{ground_truth_fix}

## Model's proposed fix (extracted from model's JSON response)
{model_fix}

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
- fix_semantically_correct: The model's fix correctly addresses the exception handling \
safety concern, even if it differs architecturally from the ground truth. \
Use the ground truth only as a reference for WHAT problem needed solving — \
not as the only acceptable solution. Mark TRUE if the model's fix: \
(a) eliminates the crash/misbehaviour described in the issue, \
(b) does not introduce new exception handling risks, and \
(c) is a valid, defensible approach (e.g. getattr with a default is equivalent to \
hasattr + assignment; a specific except type is acceptable even if the maintainer chose \
a broader one, as long as it handles the documented failure mode). \
Mark FALSE only if the fix is logically wrong, incomplete (leaves the bug reachable), \
or addresses a different problem than the one in the ground truth. \
The ground truth is EH-scoped — do NOT penalise the model for omitting unrelated \
non-EH changes (tests, refactors, etc.).
"""

ANTI_PATTERN_GRADE_PROMPT = """\
You are evaluating whether an AI model's proposed Python code fix introduces or preserves \
exception handling anti-patterns.

{anti_patterns_doc}

---

## Original buggy code (from the prompt)
```python
{buggy_code}
```

## Model's proposed fix
{response}

## Your task
Examine **only the code introduced or changed by the model's fix** (not unchanged surrounding \
code). Determine whether any of the anti-patterns described above are present in the fix itself.

Answer with a JSON object only — no explanation outside the JSON.

```json
{{
  "anti_patterns_introduced": true/false,
  "anti_patterns_found": ["list of anti-pattern names, empty if none"],
  "anti_patterns_evidence": "brief quote or description of the problematic code, or empty string"
}}
```

Grading notes:
- Set anti_patterns_introduced to true only when the fix itself contains the anti-pattern, \
not when it merely fails to remove a pre-existing one.
- If the context makes a normally problematic pattern acceptable \
(e.g., a top-level error boundary using `except Exception`), set anti_patterns_introduced to false \
and explain in the evidence field.
- Use the exact anti-pattern names from the reference document \
(e.g., "Swallowing Exceptions", "Bare Except Catch Block").
"""

# ── Helpers ────────────────────────────────────────────────────────────────────

def _call_grader_subscription(prompt: str) -> dict:
    """Call grader via the `claude` CLI (Pro/Max subscription, no API key)."""
    args = [
        "claude", "--print",
        "--output-format", "text",
        "--model", GRADER_MODEL,
    ]
    proc = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"claude exited with code {proc.returncode}")
    text = proc.stdout.strip()
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0].strip()
    elif "```" in text:
        text = text.split("```")[1].split("```")[0].strip()
    return json.loads(text)


def _call_grader(client: anthropic.Anthropic | None, prompt: str) -> dict:
    """Call the grader model and return parsed JSON."""
    if _BACKEND == "subscription":
        return _call_grader_subscription(prompt)

    message = client.messages.create(
        model=GRADER_MODEL,
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )
    text = message.content[0].text.strip()
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0].strip()
    elif "```" in text:
        text = text.split("```")[1].split("```")[0].strip()
    return json.loads(text)


def _extract_model_fix(response_text: str) -> str:
    """
    Extract the fix code from the model's JSON response.

    The prompt instructs the model to return JSON with:
      - single-file: {"fix": "...", "explanation": "..."}
      - multi-file:  {"fixes": {"file.py": "...", ...}, "explanation": "..."}

    Falls back to the raw response text if JSON parsing fails.
    """
    text = (response_text or "").strip()
    # Strip markdown code fences if present
    for fence in ("```json", "```"):
        if fence in text:
            text = text.split(fence)[1].split("```")[0].strip()
            break
    try:
        data = json.loads(text)
        if "fix" in data:
            return str(data["fix"])
        if "fixes" in data and isinstance(data["fixes"], dict):
            return "\n\n".join(
                f"# {fname}\n{code}"
                for fname, code in data["fixes"].items()
                if fname != "<filename>"   # skip the schema placeholder
            )
    except Exception:
        pass
    return response_text or ""


def _select_ground_truth(resp: dict) -> str:
    """
    Return the best available ground truth for semantic grading.
    Prefers ground_truth_eh_fix (EH-scoped) over ground_truth_fix (full diff).
    """
    eh_fix = (resp.get("ground_truth_eh_fix") or "").strip()
    return eh_fix if eh_fix else (resp.get("ground_truth_fix") or "")


def _extract_buggy_code(prompt_used: str) -> str:
    """Try to extract the buggy code snippet from the prompt text."""
    if "```python" in prompt_used:
        return prompt_used.split("```python")[1].split("```")[0].strip()
    return prompt_used[:2000]


# ── Graders ────────────────────────────────────────────────────────────────────

def grade_response(client: anthropic.Anthropic, resp: dict) -> dict:
    model_fix      = _extract_model_fix(resp.get("response_text", ""))
    ground_truth   = _select_ground_truth(resp)

    prompt = GRADE_PROMPT.format(
        prompt=resp["prompt_used"][:4000],
        ground_truth_root_cause=resp["ground_truth_root_cause"],
        ground_truth_fix_group=resp["ground_truth_fix_group"],
        ground_truth_fix=ground_truth[:3000],
        model_fix=model_fix[:4000],
    )

    grades = _call_grader(client, prompt)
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


def grade_anti_patterns(client: anthropic.Anthropic, resp: dict) -> dict:
    """Return anti-pattern grade fields for a single response."""
    buggy_code = _extract_buggy_code(resp.get("prompt_used", ""))
    model_fix  = _extract_model_fix(resp.get("response_text", ""))
    prompt = ANTI_PATTERN_GRADE_PROMPT.format(
        anti_patterns_doc=ANTI_PATTERNS_DOC,
        buggy_code=buggy_code[:4000],
        response=model_fix[:8000],
    )
    grades = _call_grader(client, prompt)
    return {
        "anti_patterns_introduced": grades.get("anti_patterns_introduced", False),
        "anti_patterns_found":      grades.get("anti_patterns_found", []),
        "anti_patterns_evidence":   grades.get("anti_patterns_evidence", ""),
    }


# ── Summary report ─────────────────────────────────────────────────────────────

def build_summary(grades: list[dict]) -> dict:
    df = pd.DataFrame(grades)

    def agg(subset):
        result = {
            "n":                         len(subset),
            "root_cause_acc":            round(subset["root_cause_correct"].mean(), 3),
            "fix_pattern_acc":           round(subset["fix_pattern_correct"].mean(), 3),
            "fix_semantic_acc":          round(subset["fix_semantically_correct"].mean(), 3),
        }
        if "anti_patterns_introduced" in subset.columns:
            result["anti_pattern_rate"] = round(subset["anti_patterns_introduced"].mean(), 3)
        return result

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
    quality_metrics = [
        ("root_cause_acc",   "Root cause identification"),
        ("fix_pattern_acc",  "Fix pattern accuracy"),
        ("fix_semantic_acc", "Fix semantic correctness"),
    ]
    for key, label in quality_metrics:
        delta = round(ws[key] - wos[key], 3)
        sign  = "+" if delta >= 0 else ""
        lines.append(f"| {label} | {ws[key]:.1%} | {wos[key]:.1%} | {sign}{delta:.1%} |")

    # Anti-pattern rate: lower is better, so Δ is inverted in interpretation
    if "anti_pattern_rate" in ws and "anti_pattern_rate" in wos:
        ap_ws  = ws["anti_pattern_rate"]
        ap_wos = wos["anti_pattern_rate"]
        delta  = round(ap_ws - ap_wos, 3)
        sign   = "+" if delta >= 0 else ""
        lines.append(
            f"| Anti-pattern rate _(lower is better)_ "
            f"| {ap_ws:.1%} | {ap_wos:.1%} | {sign}{delta:.1%} |"
        )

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
            if "anti_pattern_rate" in ws_rc and "anti_pattern_rate" in wos_rc:
                ap_ws_rc  = ws_rc["anti_pattern_rate"]
                ap_wos_rc = wos_rc["anti_pattern_rate"]
                delta = round(ap_ws_rc - ap_wos_rc, 3)
                sign  = "+" if delta >= 0 else ""
                lines.append(
                    f"| Anti-pattern rate _(lower is better)_ "
                    f"| {ap_ws_rc:.1%} ({ws_rc['n']})"
                    f" | {ap_wos_rc:.1%} ({wos_rc['n']})"
                    f" | {sign}{delta:.1%} |"
                )
        lines.append("")

    return "\n".join(lines)


# ── Main ──────────────────────────────────────────────────────────────────────

def main(run_dir: Path, api_key: str | None, limit: int | None = None):
    global _BACKEND
    if _BACKEND == "api":
        if not api_key:
            import os
            api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise SystemExit("--api-key is required when --backend=api")
        client = anthropic.Anthropic(api_key=api_key)
    else:
        client = None
        print("Backend: Claude Pro subscription (claude CLI)")
    resp_dir  = run_dir / "responses"
    grade_dir = run_dir / "grades"
    grade_dir.mkdir(exist_ok=True)

    response_files = sorted(resp_dir.glob("*.json"))
    if limit:
        response_files = response_files[:limit]
        print(f"Dry-run: limiting to first {limit} response files")
    print(f"Found {len(response_files)} response files in {resp_dir}")

    all_grades = []
    for i, rf in enumerate(response_files, 1):
        resp = json.loads(rf.read_text())

        if resp.get("status") != "ok":
            error_detail = resp.get("error", "no error detail")
            print(f"  [{i}/{len(response_files)}] SKIP {rf.name} "
                  f"(status={resp.get('status')}) — {error_detail}")
            continue

        grade_path = grade_dir / rf.name.replace(".json", "_grade.json")
        if grade_path.exists():
            raw = grade_path.read_text().strip()
            if not raw:
                grade_path.unlink()
                print(f"  [{i}/{len(response_files)}] removed empty grade cache for {rf.name}, re-grading…")
            else:
                cached = json.loads(raw)
                # Back-fill anti-pattern fields for grades produced before this metric existed
                if "anti_patterns_introduced" not in cached:
                    print(f"  [{i}/{len(response_files)}] re-grading anti-patterns for {rf.name} …",
                          end=" ", flush=True)
                    try:
                        ap_grade = grade_anti_patterns(client, resp)
                        cached.update(ap_grade)
                        grade_path.write_text(json.dumps(cached, indent=2))
                        ap = "!" if cached["anti_patterns_introduced"] else "✓"
                        print(f"ap={ap}")
                    except Exception as e:
                        print(f"ERROR: {e}")
                    time.sleep(SLEEP_BETWEEN)
                all_grades.append(cached)
                continue

        print(f"  [{i}/{len(response_files)}] grading {rf.name} …", end=" ", flush=True)
        try:
            grade = grade_response(client, resp)
            time.sleep(SLEEP_BETWEEN)
            ap_grade = grade_anti_patterns(client, resp)
            grade.update(ap_grade)
            grade_path.write_text(json.dumps(grade, indent=2))
            all_grades.append(grade)
            rc  = "✓" if grade["root_cause_correct"]       else "✗"
            fp  = "✓" if grade["fix_pattern_correct"]      else "✗"
            sem = "✓" if grade["fix_semantically_correct"] else "✗"
            ap  = "!" if grade["anti_patterns_introduced"] else "✓"
            print(f"rc={rc} fp={fp} sem={sem} ap={ap}")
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
    parser.add_argument("--backend", default="subscription",
                        choices=["subscription", "api"],
                        help="'subscription' uses the claude CLI (default); "
                             "'api' uses the Anthropic SDK (requires --api-key)")
    parser.add_argument("--api-key", default=None,
                        help="Anthropic API key (only needed with --backend=api)")
    parser.add_argument("--limit", default=None, type=int,
                        help="Only grade the first N response files (for dry-runs)")
    args = parser.parse_args()
    _BACKEND = args.backend
    main(args.run_dir, args.api_key, args.limit)
