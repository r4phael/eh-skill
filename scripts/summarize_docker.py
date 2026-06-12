"""
summarize_docker.py
-------------------
Read all result.json files from a Docker eval run directory and print a summary.

Usage:
  python scripts/summarize_docker.py --run-dir results/run_<timestamp>
"""

import argparse
import json
from pathlib import Path

import pandas as pd


def _pp(num: int, den: int) -> str:
    pct = f"{num / den:.0%}" if den else "n/a"
    return f"{num:3d} / {den:<3d}  ({pct})"


def main(run_dir: Path):
    result_files = sorted(run_dir.glob("*/*/result.json"))
    if not result_files:
        print(f"No result.json files found in {run_dir}")
        return

    results = [json.loads(f.read_text()) for f in result_files]

    # Detect whether this is a pure judge run (no test metrics available)
    judge_only = all(r.get("eval_mode") == "judge" for r in results)

    lines = []

    if not judge_only:
        # Separate results where setup succeeded from those where it didn't
        # Legacy results (before install_ok field) are assumed valid
        valid   = [r for r in results if r.get("install_ok", True) and r.get("eval_mode") != "judge"]
        invalid = [r for r in results if not r.get("install_ok", True) and r.get("eval_mode") != "judge"]

        all_ids   = {r["id"] for r in results if r.get("eval_mode") != "judge"}
        n_bugs    = len(all_ids)
        n_invalid = len({r["id"] for r in invalid})

        without = [r for r in valid if r["config"] == "without_skill"]
        with_   = [r for r in valid if r["config"] == "with_skill"]

        reproduced_ids = {r["id"] for r in valid if r.get("reproduced")}
        n_reproduced   = len(reproduced_ids)

        def _plausible_rate(subset):
            n = len(subset)
            k = sum(1 for r in subset if r.get("plausible"))
            return k, n

        wo_k, wo_n = _plausible_rate(without)
        wi_k, wi_n = _plausible_rate(with_)
        lift_pp = round((wi_k / wi_n - wo_k / wo_n) * 100) if wo_n and wi_n else 0

        lines.append(f"Total bugs:              {n_bugs}")
        if n_invalid:
            lines.append(f"Setup failures:          {n_invalid}  (install_ok=0, excluded from rates below)")
            lines.append(f"Valid bugs:              {n_bugs - n_invalid}")
        lines.append(f"Bug reproduction rate:   {_pp(n_reproduced, n_bugs - n_invalid)}   [pre_repair_exit != 0]")
        lines.append(f"Plausibility rate:")
        lines.append(f"  without_skill:         {_pp(wo_k, wo_n)}")
        lines.append(f"  with_skill:            {_pp(wi_k, wi_n)}")
        lines.append(f"  skill lift:            {lift_pp:+d} pp")
        lines.append("")

        root_causes = sorted({r["root_cause"] for r in valid if r.get("root_cause")})
        if root_causes:
            col_w = max(len(rc) for rc in root_causes) + 2
            header = f"  {'Root Cause':<{col_w}} {'without':>7}  {'with':>6}  {'lift':>6}"
            divider = f"  {'─' * col_w} {'─' * 7}  {'─' * 6}  {'─' * 6}"
            lines.append("Plausibility by root cause:")
            lines.append(header)
            lines.append(divider)
            for rc in root_causes:
                wo_rc = [r for r in without if r.get("root_cause") == rc]
                wi_rc = [r for r in with_   if r.get("root_cause") == rc]
                wo_k2 = sum(1 for r in wo_rc if r.get("plausible"))
                wi_k2 = sum(1 for r in wi_rc if r.get("plausible"))
                wo_n2, wi_n2 = len(wo_rc), len(wi_rc)
                lift2 = round((wi_k2 / wi_n2 - wo_k2 / wo_n2) * 100) if wo_n2 and wi_n2 else 0
                lines.append(
                    f"  {rc:<{col_w}} {f'{wo_k2}/{wo_n2}':>7}  {f'{wi_k2}/{wi_n2}':>6}  {lift2:>+5} pp"
                )
            lines.append("")

        def _regression_rate(subset):
            baseline_pass = [r for r in subset if not r.get("reproduced")]
            regressions   = [r for r in baseline_pass if not r.get("plausible")]
            return len(regressions), len(subset)

        wo_reg, wo_tot = _regression_rate(without)
        wi_reg, wi_tot = _regression_rate(with_)
        lines.append("Regression rate (post-fix tests fail when they passed pre-fix):")
        lines.append(f"  without_skill:          {_pp(wo_reg, wo_tot)}")
        lines.append(f"  with_skill:             {_pp(wi_reg, wi_tot)}")
    else:
        n_bugs = len({r["id"] for r in results})
        lines.append(f"Total bugs (judge mode): {n_bugs}")
        saved = sum(1 for r in results if r.get("response_saved"))
        lines.append(f"Responses saved:         {saved} / {len(results)}")

    # ── Judge grades section (optional) ──────────────────────────────────────
    grade_files = sorted(run_dir.glob("*/*/grade.json"))
    if grade_files:
        grades = [json.loads(f.read_text()) for f in grade_files]
        df = pd.DataFrame(grades)

        lines.append("")
        lines.append("=" * 60)
        lines.append("LLM-as-Judge Grades")
        lines.append("=" * 60)

        def _acc(mask):
            n = mask.shape[0]
            return f"{mask.sum()}/{n}  ({mask.mean():.0%})" if n else "n/a"

        for config in ["without_skill", "with_skill"]:
            sub = df[df["config"] == config]
            if sub.empty:
                continue
            lines.append(f"\n  {config}  (n={len(sub)})")
            lines.append(f"    Root cause correct:       {_acc(sub['root_cause_correct'])}")
            lines.append(f"    Fix pattern correct:      {_acc(sub['fix_pattern_correct'])}")
            lines.append(f"    Fix semantically correct: {_acc(sub['fix_semantically_correct'])}")
            if "anti_patterns_introduced" in sub.columns:
                lines.append(f"    Anti-patterns introduced: {_acc(sub['anti_patterns_introduced'])}  (lower is better)")

        # Skill lift per metric
        wo = df[df["config"] == "without_skill"]
        wi = df[df["config"] == "with_skill"]
        if not wo.empty and not wi.empty:
            lines.append("\n  Skill lift (with − without):")
            for metric, label in [
                ("root_cause_correct",       "Root cause"),
                ("fix_pattern_correct",      "Fix pattern"),
                ("fix_semantically_correct", "Fix semantic"),
            ]:
                lift = round((wi[metric].mean() - wo[metric].mean()) * 100)
                lines.append(f"    {label:<26} {lift:+d} pp")
            if "anti_patterns_introduced" in df.columns:
                lift = round((wi["anti_patterns_introduced"].mean() - wo["anti_patterns_introduced"].mean()) * 100)
                lines.append(f"    {'Anti-patterns (lower=better)':<26} {lift:+d} pp")

    report = "\n".join(lines)
    print(report)

    summary_path = run_dir / "summary.md"
    summary_path.write_text(report)
    print(f"\nSaved to {summary_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    main(args.run_dir)
