"""
build_human_eval.py
-------------------
Produces human-readable Markdown files for manual evaluation of LLM fix proposals.

For each prompt_id that has both a with_skill and without_skill response:
  - The two responses are labelled "Fix A" and "Fix B" in randomized order to avoid bias.
  - The original ground-truth patch is shown for reference.
  - A separate mapping file records which label corresponds to which config.

Outputs (inside <run-dir>/human_eval/):
  <id>.md          — one Markdown file per prompt, shown to human evaluators
  mapping.json     — { "<id>": {"A": "with_skill|without_skill", "B": "..."} }

Usage:
  python scripts/build_human_eval.py --run-dir results/run_<timestamp> [--limit N]
"""

import argparse
import json
import random
import re
from pathlib import Path


# ── Markdown helpers ──────────────────────────────────────────────────────────

def _fence(code: str, lang: str = "") -> str:
    """Wrap code in a fenced code block."""
    return f"```{lang}\n{code.strip()}\n```"


def _normalise_response(text: str) -> str:
    """
    Light cleanup of the LLM response text:
    - Already contains markdown; just ensure consistent fencing language tags.
    - Replace bare ``` diff blocks that lack a language tag with ```diff.
    """
    # Promote unlabelled fences that look like diffs to ```diff
    text = re.sub(r"```\s*\n((?:[+-@].*\n)+)", r"```diff\n\1", text)
    return text.strip()


def _build_markdown(pid: int, resp_a: dict, resp_b: dict, label_a: str, label_b: str) -> str:
    """Build the human-eval Markdown for one prompt_id.

    label_a / label_b are "Fix A" / "Fix B" — the config identity is hidden.
    """
    # Use the without_skill response as the canonical metadata source (both have the same meta)
    meta = resp_a  # both carry the same prompt_id / root_cause / project

    lines: list[str] = []

    # ── Header ──────────────────────────────────────────────────────────────
    lines += [
        f"# Case {pid} — Human Evaluation",
        "",
        f"**Project:** {meta['project']}  ",
        f"**Root cause category:** {meta['root_cause'].strip()}  ",
        f"**Fix pattern category:** {meta['fix_group'].strip()}  ",
        "",
        "> **Instructions for evaluators**",
        "> ",
        "> You will see the original buggy diff, the ground-truth patch from the",
        "> real commit, and two fix proposals (A and B) produced by an AI assistant.",
        "> For each proposal assess:",
        "> 1. Did it correctly identify the exception handling issue?",
        "> 2. Does the proposed fix apply the right repair pattern?",
        "> 3. Is the proposed code semantically correct?",
        "> 4. Does the fix introduce any exception handling anti-patterns?",
        "",
        "---",
        "",
    ]

    # ── Original buggy diff ──────────────────────────────────────────────────
    lines += [
        "## Original Buggy Diff",
        "",
        "The diff below is what was shown to the AI. It contains the exception handling bug.",
        "",
        _fence(meta["patch"], "diff"),
        "",
        "---",
        "",
    ]

    # ── Ground-truth fix ────────────────────────────────────────────────────
    gt_fix = meta.get("ground_truth_fix", "").strip()
    if gt_fix:
        lines += [
            "## Ground-Truth Fix (from the real commit)",
            "",
            "This is the actual fix applied by the developer in the commit.",
            "",
            _fence(gt_fix, "python"),
            "",
            "---",
            "",
        ]

    # ── Fix A ────────────────────────────────────────────────────────────────
    lines += [
        "## Fix Proposal A",
        "",
        _normalise_response(resp_a.get("response_text", "_No response._")),
        "",
        "---",
        "",
    ]

    # ── Fix B ────────────────────────────────────────────────────────────────
    lines += [
        "## Fix Proposal B",
        "",
        _normalise_response(resp_b.get("response_text", "_No response._")),
        "",
        "---",
        "",
    ]

    # ── Evaluation form ──────────────────────────────────────────────────────
    lines += [
        "## Your Evaluation",
        "",
        "Fill in this section after reading both proposals.",
        "",
        "### Fix A",
        "",
        "- [ ] Correctly identifies the exception handling issue",
        "- [ ] Applies the right repair pattern",
        "- [ ] Proposed code is semantically correct",
        "- [ ] Introduces exception handling anti-patterns  *(check if yes)*",
        "",
        "**Notes on Fix A:**",
        "",
        "> *(write your notes here)*",
        "",
        "### Fix B",
        "",
        "- [ ] Correctly identifies the exception handling issue",
        "- [ ] Applies the right repair pattern",
        "- [ ] Proposed code is semantically correct",
        "- [ ] Introduces exception handling anti-patterns  *(check if yes)*",
        "",
        "**Notes on Fix B:**",
        "",
        "> *(write your notes here)*",
        "",
        "### Overall preference",
        "",
        "- [ ] Fix A is better overall",
        "- [ ] Fix B is better overall",
        "- [ ] Both are equivalent",
        "",
        "**Reasoning:**",
        "",
        "> *(write your reasoning here)*",
        "",
    ]

    return "\n".join(lines)


# ── Main ──────────────────────────────────────────────────────────────────────

def main(run_dir: Path, limit: int | None, seed: int) -> None:
    rng = random.Random(seed)

    resp_dir    = run_dir / "responses"
    out_dir     = run_dir / "human_eval"
    out_dir.mkdir(exist_ok=True)

    # Collect prompt ids that have both configs
    with_skill_files    = {f.stem.replace("_with_skill", ""): f
                           for f in resp_dir.glob("*_with_skill.json")}
    without_skill_files = {f.stem.replace("_without_skill", ""): f
                           for f in resp_dir.glob("*_without_skill.json")}

    ids = sorted(
        with_skill_files.keys() & without_skill_files.keys(),
        key=lambda x: int(x),
    )

    if limit:
        ids = ids[:limit]
        print(f"Dry-run: limiting to first {limit} prompt ids")

    print(f"Building human-eval Markdown for {len(ids)} prompts → {out_dir}")

    mapping: dict[str, dict] = {}

    for pid_str in ids:
        pid = int(pid_str)

        ws  = json.loads(with_skill_files[pid_str].read_text())
        wos = json.loads(without_skill_files[pid_str].read_text())

        if ws.get("status") != "ok" or wos.get("status") != "ok":
            print(f"  SKIP {pid}: one or both responses have non-ok status")
            continue

        # Randomise which config is shown as A vs B
        if rng.random() < 0.5:
            resp_a, resp_b = ws, wos
            a_config, b_config = "with_skill", "without_skill"
        else:
            resp_a, resp_b = wos, ws
            a_config, b_config = "without_skill", "with_skill"

        mapping[str(pid)] = {"A": a_config, "B": b_config}

        md = _build_markdown(pid, resp_a, resp_b, "A", "B")
        (out_dir / f"{pid}.md").write_text(md, encoding="utf-8")

    # Write mapping (kept separate from the Markdown files shown to evaluators)
    mapping_path = out_dir / "mapping.json"
    mapping_path.write_text(json.dumps(mapping, indent=2))

    print(f"Done. {len(mapping)} files written.")
    print(f"  Markdowns : {out_dir}/<id>.md")
    print(f"  Mapping   : {mapping_path}  ← keep this hidden from evaluators")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--run-dir", required=True, type=Path,
                        help="Path to the eval run directory")
    parser.add_argument("--limit", default=None, type=int,
                        help="Only process the first N prompt ids (for testing)")
    parser.add_argument("--seed", default=42, type=int,
                        help="Random seed for A/B assignment (default: 42)")
    args = parser.parse_args()
    main(args.run_dir, args.limit, args.seed)
