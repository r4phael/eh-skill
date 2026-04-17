"""
build_prompts.py
----------------
Constructs evaluation prompts from the filtered eval and skill-examples sets.

Produces:
  dataset/eval_prompts.json          — prompts for skill vs no-skill evaluation
  dataset/skill_example_prompts.json — prompts used to illustrate the skill
                                       (skipped when --no-split is set)

Each entry has two prompt variants:
  'prompt_minimal'   — code only, no hints (harder; best for measuring skill value)
  'prompt_with_hint' — code + symptom + issue description (closer to real-world usage)

Ground truth fields:
  'ground_truth_fix'       — full fixed_code reconstructed from the patch
  'ground_truth_eh_fix'    — fix scoped to EH-relevant hunks only (except/raise/try/finally)
  'ground_truth_fix_group' — fix category label
  'ground_truth_root_cause'— root cause label
  'patch'                  — original unified diff

Prompts return JSON with 'fix'/'fixes' + 'explanation' fields.

Usage:
  python scripts/build_prompts.py [--split]

Flags:
  --split    Also build skill_example_prompts.json from skill_examples.csv.
             By default only eval_prompts.json is produced.
"""

import argparse
import json
import re
from pathlib import Path

import pandas as pd

# ── I/O ────────────────────────────────────────────────────────────────────────
EVAL_CSV           = Path("dataset/eval_set.csv")
SKILL_EXAMPLES_CSV = Path("dataset/skill_examples.csv")
EVAL_OUT           = Path("dataset/eval_prompts.json")
SKILL_OUT          = Path("dataset/skill_example_prompts.json")

# ── EH keyword detection ───────────────────────────────────────────────────────
_EH_PATTERN = re.compile(r"\b(except|raise|try|finally)\b")

# ── Prompt templates ───────────────────────────────────────────────────────────

PROMPT_MINIMAL_SINGLE = """\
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

PROMPT_MINIMAL_MULTI = """\
Language: Python
Inspect the following code for an exception handling bug. \
The change spans multiple files.

Issue description:
{issue_description}

{code}

Repair only the smallest buggy code region in each file. \
Return only valid JSON using this schema:
{{
  "fixes": {{
    "<filename>": "corrected code for this file (unchanged if no fix needed here)"
  }},
  "explanation": "brief description of the repair"
}}\
"""

PROMPT_WITH_HINT_SINGLE = """\
Language: Python
Inspect the following code for an exception handling bug in project '{project}'.

Issue description:
{issue_description}

Symptom: {symptom}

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

PROMPT_WITH_HINT_MULTI = """\
Language: Python
Inspect the following code for an exception handling bug in project '{project}'. \
The change spans multiple files.

Issue description:
{issue_description}

Symptom: {symptom}

{code}

Repair only the smallest buggy code region in each file. \
Return only valid JSON using this schema:
{{
  "fixes": {{
    "<filename>": "corrected code for this file (unchanged if no fix needed here)"
  }},
  "explanation": "brief description of the repair"
}}\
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
    and replace with standard diff file headers.
    """
    if not isinstance(patch, str) or not patch.strip():
        return ""
    lines = []
    for line in patch.splitlines():
        if line.startswith("# --- ") and line.endswith(" ---"):
            filename = line[6:-4]
            lines.append(f"--- a/{filename}")
            lines.append(f"+++ b/{filename}")
        else:
            lines.append(line)
    return "\n".join(lines).strip()


def _iter_hunks(patch: str):
    """
    Yield (filename, hunk_lines) for every hunk in the patch.
    hunk_lines is a list of (kind, content) where kind is
    'added', 'removed', or 'context'.
    """
    current_file = None
    current_hunk: list[tuple[str, str]] = []

    def emit():
        if current_hunk:
            yield current_file, list(current_hunk)

    for line in patch.splitlines():
        if line.startswith("# --- ") and line.endswith(" ---"):
            yield from emit()
            current_hunk = []
            current_file = line[6:-4]
        elif line.startswith("--- a/"):
            yield from emit()
            current_hunk = []
            current_file = line[6:]
        elif line.startswith("+++ b/") or line.startswith("--- /dev/null"):
            continue
        elif line.startswith("@@"):
            yield from emit()
            current_hunk = []
        elif line.startswith("+"):
            current_hunk.append(("added", line[1:]))
        elif line.startswith("-"):
            current_hunk.append(("removed", line[1:]))
        else:
            current_hunk.append(("context", line[1:] if line.startswith(" ") else line))

    yield from emit()


def extract_buggy_per_file(patch: str) -> str:
    """
    Reconstruct the pre-fix (buggy) code from a unified diff, grouped by file.
    Returns a string with [File: name] sections, one per file, each containing
    a ```python block. '+' lines are dropped so the fix is not leaked.
    """
    if not isinstance(patch, str) or not patch.strip():
        return ""

    files: dict[str, list[str]] = {}
    for filename, hunk in _iter_hunks(patch):
        if filename is None:
            continue
        if filename not in files:
            files[filename] = []
        elif files[filename]:
            files[filename].append("")      # blank separator between hunks
        for kind, content in hunk:
            if kind != "added":
                files[filename].append(content)

    parts = []
    for filename, lines in files.items():
        code = "\n".join(lines).strip()
        if code:
            parts.append(f"[File: {filename}]\n```python\n{code}\n```")

    return "\n\n".join(parts)


def extract_eh_fix(patch: str) -> str:
    """
    Extract the post-fix code scoped only to EH-relevant hunks.

    A hunk is EH-relevant when at least one changed line (added or removed)
    contains an EH keyword as a word token: except, raise, try, finally.

    Returns the fixed view of those hunks (context + added lines, no removed
    lines), grouped by file with [File: name] headers.
    """
    if not isinstance(patch, str) or not patch.strip():
        return ""

    files: dict[str, list[str]] = {}

    for filename, hunk in _iter_hunks(patch):
        if filename is None:
            continue

        changed = [content for kind, content in hunk if kind in ("added", "removed")]
        if not any(_EH_PATTERN.search(c) for c in changed):
            continue                        # hunk has no EH changes — skip

        if filename not in files:
            files[filename] = []
        elif files[filename]:
            files[filename].append("")      # blank separator between hunks

        for kind, content in hunk:
            if kind != "removed":           # fixed view: context + added
                files[filename].append(content)

    parts = []
    for filename, lines in files.items():
        code = "\n".join(lines).strip()
        if code:
            parts.append(f"[File: {filename}]\n{code}")

    return "\n\n".join(parts)


def _truncate_issue_description(text: str, max_chars: int = 800) -> str:
    """Truncate issue description to keep prompt sizes reasonable."""
    if not isinstance(text, str):
        return ""
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rsplit("\n", 1)[0] + "\n…"


def build_entry(row: pd.Series, idx: int) -> dict:
    buggy   = clean_code(str(row.get("buggy_code", "")))
    fixed   = clean_code(str(row.get("fixed_code", "")))
    patch   = clean_patch(str(row.get("patch", "")))
    project = str(row.get("project", "unknown"))
    symptom = str(row.get("symptom_grp", "unexpected behavior"))
    issue_desc = _truncate_issue_description(str(row.get("issue_description", "")))
    n_files = int(row["diff_files"]) if pd.notna(row.get("diff_files")) else 1

    is_multi = n_files > 1
    code_for_prompt = extract_buggy_per_file(patch) if is_multi else buggy
    eh_fix = extract_eh_fix(patch)

    # minimal falls back to symptom label when issue_description is missing
    minimal_desc = issue_desc if issue_desc else symptom

    if is_multi:
        prompt_minimal   = PROMPT_MINIMAL_MULTI.format(
            code=code_for_prompt, issue_description=minimal_desc)
        prompt_with_hint = PROMPT_WITH_HINT_MULTI.format(
            code=code_for_prompt, project=project,
            issue_description=minimal_desc, symptom=symptom)
    else:
        prompt_minimal   = PROMPT_MINIMAL_SINGLE.format(
            code=code_for_prompt, issue_description=minimal_desc)
        prompt_with_hint = PROMPT_WITH_HINT_SINGLE.format(
            code=code_for_prompt, project=project,
            issue_description=minimal_desc, symptom=symptom)

    return {
        "id":                      idx,
        "project":                 project,
        "root_cause":              str(row.get("root_cause_grp", "")),
        "fix_group":               str(row.get("fix_grp", "")),
        "symptom":                 symptom,
        "issue_description":       issue_desc,
        "commit_msg":              str(row.get("commit_msg", ""))[:200],
        "diff_lines":              int(row["diff_lines"]) if pd.notna(row.get("diff_lines")) else None,
        "diff_files":              int(row["diff_files"]) if pd.notna(row.get("diff_files")) else None,
        "source_files_count":      int(row["source_files_count"]) if pd.notna(row.get("source_files_count")) else None,
        "fixed_code":              fixed,
        "prompt_minimal":          prompt_minimal,
        "prompt_with_hint":        prompt_with_hint,
        "ground_truth_fix":        fixed,
        "ground_truth_eh_fix":     eh_fix,
        "ground_truth_fix_group":  str(row.get("fix_grp", "")),
        "ground_truth_root_cause": str(row.get("root_cause_grp", "")),
        "patch":                   patch,
    }


def process(csv_path: Path, out_path: Path, label: str):
    df = pd.read_csv(csv_path, index_col=0)
    entries = [build_entry(row, i) for i, (_, row) in enumerate(df.iterrows())]

    out_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False))

    print(f"\n{label}")
    print(f"  {len(entries)} prompts → {out_path}")

    rc_counts: dict[str, int] = {}
    for e in entries:
        rc_counts[e["root_cause"]] = rc_counts.get(e["root_cause"], 0) + 1
    for rc, cnt in sorted(rc_counts.items(), key=lambda x: -x[1]):
        print(f"  {cnt:3d}  {rc}")

    # Quality checks
    empty_code = sum(
        1 for e in entries
        if not e["prompt_minimal"].strip() or "```python\n\n```" in e["prompt_minimal"]
    )
    empty_eh = sum(1 for e in entries if not e["ground_truth_eh_fix"].strip())
    empty_desc = sum(1 for e in entries if not e["issue_description"].strip())

    if empty_code:
        print(f"  ⚠  {empty_code} entries have empty buggy_code")
    if empty_eh:
        print(f"  ⚠  {empty_eh} entries have no EH-scoped ground truth "
              f"(patch has no EH keyword changes — ground_truth_fix used as fallback)")
    if empty_desc:
        print(f"  ⚠  {empty_desc} entries have no issue_description "
              f"(prompt_with_hint falls back to symptom label)")

    # Show one example
    sample = entries[0]
    print(f"\n  Sample prompt_minimal (id=0):")
    print("  " + "\n  ".join(sample["prompt_minimal"].splitlines()[:15]))
    if len(sample["prompt_minimal"].splitlines()) > 15:
        print("  …")
    if sample["ground_truth_eh_fix"]:
        print(f"\n  Sample ground_truth_eh_fix (id=0):")
        print("  " + "\n  ".join(sample["ground_truth_eh_fix"].splitlines()[:8]))
        if len(sample["ground_truth_eh_fix"].splitlines()) > 8:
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
