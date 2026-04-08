"""
build_prompts.py
----------------
Constructs evaluation prompts from the filtered eval and skill-examples sets.

Produces:
  dataset/eval_prompts.json        — prompts for skill vs no-skill evaluation
  dataset/skill_example_prompts.json — prompts used to illustrate the skill
                                       (skipped when --no-split is set)

Each entry has two prompt variants:
  'prompt_minimal'   — code only, no hints (harder; best for measuring skill value)
  'prompt_with_hint' — code + symptom description (closer to real-world usage)

And ground truth fields:
  'ground_truth_fix'       — fixed_code reconstructed from the patch
  'ground_truth_fix_group' — fix category label (e.g. "Improve the message error")
  'ground_truth_root_cause'— root cause label (e.g. "Improper Exception Message")
  'patch'                  — original unified diff (for graders to verify fixes)

Usage:
  python scripts/build_prompts.py [--split]

Flags:
  --split    Also build skill_example_prompts.json from skill_examples.csv.
             By default only eval_prompts.json is produced.
"""

import argparse
import json
from pathlib import Path

import pandas as pd

# ── I/O ────────────────────────────────────────────────────────────────────────
EVAL_CSV          = Path("dataset/eval_set.csv")
SKILL_EXAMPLES_CSV= Path("dataset/skill_examples.csv")
EVAL_OUT          = Path("dataset/eval_prompts.json")
SKILL_OUT         = Path("dataset/skill_example_prompts.json")

# ── Prompt templates ───────────────────────────────────────────────────────────

# Single-file: show clean buggy code block
PROMPT_MINIMAL_SINGLE = """\
I found an exception handling bug in a Python project. Here is the relevant code:

```python
{code}
```

Please identify the exception handling issue and provide the corrected code.\
"""

# Multi-file: show reconstructed buggy code per file (no diff markers)
PROMPT_MINIMAL_MULTI = """\
I found an exception handling bug in a Python project. \
The change spans multiple files — here are the relevant code sections:

{code}

Please identify the exception handling issue and provide the corrected code \
for each affected location.\
"""

PROMPT_WITH_HINT_SINGLE = """\
I found an exception handling bug in a Python project ({project}).
The bug is causing the following symptom: {symptom}

Here is the relevant code:

```python
{code}
```

Please identify the root cause of the exception handling issue and provide the corrected code.\
"""

PROMPT_WITH_HINT_MULTI = """\
I found an exception handling bug in a Python project ({project}).
The bug is causing the following symptom: {symptom}

The change spans multiple files — here are the relevant code sections:

{code}

Please identify the root cause of the exception handling issue and provide the corrected code \
for each affected location.\
"""

# ── Helpers ────────────────────────────────────────────────────────────────────

def clean_code(code: str) -> str:
    """Strip leading/trailing blank lines from extracted code fragments."""
    if not isinstance(code, str) or not code.strip():
        return ""
    lines = code.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def clean_patch(patch: str) -> str:
    """
    Strip the reconstructed '# --- filename ---' headers added by collect.py
    and keep the raw unified diff hunks, which are easier to read.
    """
    if not isinstance(patch, str) or not patch.strip():
        return ""
    lines = []
    for line in patch.splitlines():
        # Replace our custom header with a standard diff file header
        if line.startswith("# --- ") and line.endswith(" ---"):
            filename = line[6:-4]
            lines.append(f"--- a/{filename}")
            lines.append(f"+++ b/{filename}")
        else:
            lines.append(line)
    return "\n".join(lines).strip()


def extract_buggy_per_file(patch: str) -> str:
    """
    Reconstruct the pre-fix (buggy) code from a unified diff, grouped by file.
    Context lines and '-' (removed/buggy) lines are kept with markers stripped.
    '+' (added/fix) lines are dropped entirely — no leakage of the solution.
    Returns a markdown string with one labelled ```python block per file.
    """
    if not isinstance(patch, str) or not patch.strip():
        return ""

    files: dict[str, list[str]] = {}
    current_file: str | None = None

    for line in patch.splitlines():
        if line.startswith("--- a/"):
            current_file = line[6:]          # strip '--- a/'
            if current_file not in files:
                files[current_file] = []
        elif line.startswith("+++ b/") or line.startswith("--- /dev/null"):
            continue
        elif line.startswith("@@"):
            # Blank separator between hunks within the same file
            if current_file and files[current_file]:
                files[current_file].append("")
        elif line.startswith("+"):
            continue                         # fix line — drop
        elif line.startswith("-"):
            if current_file is not None:
                files[current_file].append(line[1:])   # strip '-'
        else:
            if current_file is not None:
                # context lines start with a space; strip it
                files[current_file].append(line[1:] if line.startswith(" ") else line)

    parts = []
    for filename, lines in files.items():
        code = "\n".join(lines).strip()
        if code:
            parts.append(f"### {filename}\n```python\n{code}\n```")

    return "\n\n".join(parts)


def build_entry(row: pd.Series, idx: int) -> dict:
    buggy   = clean_code(str(row.get("buggy_code", "")))
    fixed   = clean_code(str(row.get("fixed_code", "")))
    patch   = clean_patch(str(row.get("patch", "")))
    project = str(row.get("project", "unknown"))
    symptom = str(row.get("symptom_grp", "unexpected behavior"))
    n_files = int(row["diff_files"]) if pd.notna(row.get("diff_files")) else 1

    # Reconstruct buggy code per file for multi-file; plain buggy_code for single-file
    is_multi = n_files > 1
    code_for_prompt = extract_buggy_per_file(patch) if is_multi else buggy

    if is_multi:
        prompt_minimal   = PROMPT_MINIMAL_MULTI.format(code=code_for_prompt)
        prompt_with_hint = PROMPT_WITH_HINT_MULTI.format(
            code=code_for_prompt, project=project, symptom=symptom)
    else:
        prompt_minimal   = PROMPT_MINIMAL_SINGLE.format(code=code_for_prompt)
        prompt_with_hint = PROMPT_WITH_HINT_SINGLE.format(
            code=code_for_prompt, project=project, symptom=symptom)

    return {
        "id":                      idx,
        "project":                 project,
        "root_cause":              str(row.get("root_cause_grp", "")),
        "fix_group":               str(row.get("fix_grp", "")),
        "symptom":                 symptom,
        "commit_msg":              str(row.get("commit_msg", ""))[:200],
        "diff_lines":              int(row["diff_lines"]) if pd.notna(row.get("diff_lines")) else None,
        "diff_files":              int(row["diff_files"]) if pd.notna(row.get("diff_files")) else None,
        "prompt_minimal":          prompt_minimal,
        "prompt_with_hint":        prompt_with_hint,
        "ground_truth_fix":        fixed,
        "ground_truth_fix_group":  str(row.get("fix_grp", "")),
        "ground_truth_root_cause": str(row.get("root_cause_grp", "")),
        "patch":                   patch,
    }


def process(csv_path: Path, out_path: Path, label: str):
    df = pd.read_csv(csv_path, index_col=0)
    entries = [build_entry(row, i) for i, (_, row) in enumerate(df.iterrows())]

    out_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False))

    # Summary
    print(f"\n{label}")
    print(f"  {len(entries)} prompts → {out_path}")

    rc_counts = {}
    for e in entries:
        rc_counts[e["root_cause"]] = rc_counts.get(e["root_cause"], 0) + 1
    for rc, cnt in sorted(rc_counts.items(), key=lambda x: -x[1]):
        print(f"  {cnt:3d}  {rc}")

    # Warn about empty buggy_code
    empty = sum(1 for e in entries if not e["prompt_minimal"].strip() or "```python\n\n```" in e["prompt_minimal"])
    if empty:
        print(f"  ⚠  {empty} entries have empty buggy_code — review before evaluation")

    # Show one example
    sample = entries[0]
    print(f"\n  Sample prompt (minimal, id=0):")
    print("  " + "\n  ".join(sample["prompt_minimal"].splitlines()[:12]))
    if len(sample["prompt_minimal"].splitlines()) > 12:
        print("  …")


def main(no_split: bool = True):
    process(EVAL_CSV, EVAL_OUT, "Evaluation prompts")
    if not no_split:
        process(SKILL_EXAMPLES_CSV, SKILL_OUT, "Skill example prompts")
    print(f"\nDone.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", action="store_true",
                        help="Also build skill_example_prompts.json from skill_examples.csv")
    args = parser.parse_args()
    main(no_split=not args.split)
