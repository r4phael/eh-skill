"""
filter.py
---------
Filters the enriched EH bugs dataset.

Two modes (--mode flag):
  test  (default) — strict filters; requires exception assertions in tests;
                    output: dataset/eval_set.csv
  judge           — relaxed filters; no test requirement; larger dataset;
                    output: dataset/eval_set_judge.csv

With --split: also produces a skill-examples subset:
  - dataset/skill_examples.csv   (used to build/illustrate the skill)

All thresholds and balancing strategy are defined as CONSTANTS below —
edit them here before running, no need to touch the logic.

Usage:
  python scripts/filter.py [--mode test|judge] [--input PATH] [--split]
"""

import argparse
from pathlib import Path

import pandas as pd

# ══════════════════════════════════════════════════════════════════════════════
# CONSTANTS — defaults for 'test' mode (strict)
# ══════════════════════════════════════════════════════════════════════════════

# ── Input / output ────────────────────────────────────────────────────────────
INPUT_PATH   = Path("dataset/eh_bugs_enriched.csv")
TRAIN_OUT    = Path("dataset/skill_examples.csv")
EVAL_OUT     = Path("dataset/eval_set.csv")         # overridden in judge mode

# ── Diff size thresholds ──────────────────────────────────────────────────────
# Commits with diffs larger than these are dropped (too complex to benchmark).
MAX_DIFF_LINES        = 150  # total lines added + deleted across all files
MAX_DIFF_FILES        = 5    # number of files touched by the commit (including tests/docs)
MAX_SOURCE_FILES      = 2    # non-test Python source files modified (None = no limit)

# ── Commit type filter ────────────────────────────────────────────────────────
# Keep only rows whose commit_type matches one of the allowed values.
# Set to None to disable this filter and keep all commit types.
#   'fix_commit' — direct fix commits (no PR merge)
#   'pr_merge'   — merge commits that only reference a PR
#   'both'       — merge commits that also close/fix an issue
FILTER_COMMIT_TYPE: str | None = "fix_commit"

# ── Issue description filter ──────────────────────────────────────────────────
# If True, drop rows where issue_description is null or empty/whitespace.
# Requires collect.py to have been run with a GitHub token to fetch descriptions.
REQUIRE_ISSUE_DESCRIPTION: bool = True

# ── Exception test filter ─────────────────────────────────────────────────────
# If True, drop rows where no test file in the diff has an exception assertion.
# Requires collect.py to have populated the has_exception_test column.
REQUIRE_EXCEPTION_TEST: bool = True

# ── Root cause inclusion threshold ───────────────────────────────────────────
# Root causes with fewer examples than this (after diff filtering) are dropped.
# Keeps the evaluation from being driven by near-empty categories.
MIN_RC_COUNT = 1

# ── 1:1 root-cause → fix mapping ─────────────────────────────────────────────
# If True, for each root cause keep only rows whose fix_grp matches the most
# common fix for that root cause. This mirrors how the skill is designed.
# If False, all fix types per root cause are kept.
ENFORCE_DOMINANT_FIX = True

# ── Class balancing ───────────────────────────────────────────────────────────
# Strategy for handling the heavy class imbalance (Unhandled Exception >> rest).
#
#   'none'      — keep natural distribution as-is (reflects real-world freq.)
#   'cap'       — cap each root cause at MAX_EXAMPLES_PER_RC examples
#   'equal'     — downsample every root cause to the size of the smallest one
#
# For the paper: 'none' is most ecologically valid; 'cap' is a good compromise.
BALANCE_STRATEGY    = "cap"
MAX_EXAMPLES_PER_RC = 5     # used only when BALANCE_STRATEGY = 'cap'

# ── Train / eval split ────────────────────────────────────────────────────────
# Fraction of examples (per root cause, stratified) used for skill building.
# The rest goes to the evaluation set.
TRAIN_RATIO  = 0.30   # 30% → skill examples, 70% → evaluation
RANDOM_SEED  = 17

# ══════════════════════════════════════════════════════════════════════════════
# MODE OVERRIDES — applied when --mode judge is passed
# ══════════════════════════════════════════════════════════════════════════════

JUDGE_MODE_OVERRIDES = {
    "EVAL_OUT":                    Path("dataset/eval_set_judge.csv"),
    "REQUIRE_EXCEPTION_TEST":      False,
    "REQUIRE_ISSUE_DESCRIPTION":   False,
    "MAX_DIFF_LINES":              300,
    "MAX_DIFF_FILES":              10,
    "BALANCE_STRATEGY":            "none",
}

# ══════════════════════════════════════════════════════════════════════════════


def separator(title=""):
    width = 70
    if title:
        print(f"\n{'─' * 3} {title} {'─' * (width - len(title) - 5)}")
    else:
        print("─" * width)


def print_dist(series, label):
    counts = series.value_counts()
    print(f"\n{label} ({counts.sum()} rows, {len(counts)} categories):")
    for val, cnt in counts.items():
        bar = "█" * (cnt // 5)
        print(f"  {cnt:4d}  {bar}  {val}")


def build_dominant_fix_map(df: pd.DataFrame) -> dict:
    """Return {root_cause_grp: most_common_fix_grp}."""
    return {
        rc: grp["fix_grp"].value_counts().idxmax()
        for rc, grp in df.groupby("root_cause_grp")
    }


def apply_balance(df: pd.DataFrame, strategy: str, max_per_rc: int, seed: int) -> pd.DataFrame:
    if strategy == "none":
        return df

    groups = [grp for _, grp in df.groupby("root_cause_grp")]

    if strategy == "cap":
        return pd.concat(
            [g.sample(min(len(g), max_per_rc), random_state=seed) for g in groups]
        ).sort_index()

    if strategy == "equal":
        min_size = min(len(g) for g in groups)
        return pd.concat(
            [g.sample(min_size, random_state=seed) for g in groups]
        ).sort_index()

    raise ValueError(f"Unknown BALANCE_STRATEGY: {strategy!r}. Use 'none', 'cap', or 'equal'.")


def stratified_split(df: pd.DataFrame, train_ratio: float, seed: int):
    train_parts, eval_parts = [], []
    for _, grp in df.groupby("root_cause_grp"):
        shuffled = grp.sample(frac=1, random_state=seed)
        n_train = max(1, round(len(shuffled) * train_ratio))
        train_parts.append(shuffled.iloc[:n_train])
        eval_parts.append(shuffled.iloc[n_train:])
    return pd.concat(train_parts).sort_index(), pd.concat(eval_parts).sort_index()


def main(input_path: Path, no_split: bool = True, mode: str = "test"):
    # ── Apply mode overrides ──────────────────────────────────────────────────
    global EVAL_OUT, REQUIRE_EXCEPTION_TEST, REQUIRE_ISSUE_DESCRIPTION
    global MAX_DIFF_LINES, MAX_DIFF_FILES, BALANCE_STRATEGY

    if mode == "judge":
        ovr = JUDGE_MODE_OVERRIDES
        EVAL_OUT                  = ovr["EVAL_OUT"]
        REQUIRE_EXCEPTION_TEST    = ovr["REQUIRE_EXCEPTION_TEST"]
        REQUIRE_ISSUE_DESCRIPTION = ovr["REQUIRE_ISSUE_DESCRIPTION"]
        MAX_DIFF_LINES            = ovr["MAX_DIFF_LINES"]
        MAX_DIFF_FILES            = ovr["MAX_DIFF_FILES"]
        BALANCE_STRATEGY          = ovr["BALANCE_STRATEGY"]
        print(f"Mode: judge — relaxed filters, output → {EVAL_OUT}")
    else:
        print(f"Mode: test — strict filters, output → {EVAL_OUT}")

    # ── Load ──────────────────────────────────────────────────────────────────
    separator("Step 0 — Load enriched dataset")
    df = pd.read_csv(input_path, index_col=0)
    print(f"Loaded {len(df)} rows from {input_path}")
    print_dist(df["root_cause_grp"], "Raw root cause distribution")

    # ── Step 1: Keep only successfully fetched rows ───────────────────────────
    separator("Step 1 — Keep rows with successful GitHub fetch (api_status = ok)")
    before = len(df)
    df = df[df["api_status"] == "ok"].copy()
    print(f"Dropped {before - len(df)} rows (not fetched / errors). Remaining: {len(df)}")

    # ── Step 2: Commit type filter ────────────────────────────────────────────
    if FILTER_COMMIT_TYPE is not None:
        separator(f"Step 2 — Commit type filter (keep commit_type = {FILTER_COMMIT_TYPE!r})")
        before = len(df)
        df = df[df["commit_type"] == FILTER_COMMIT_TYPE].copy()
        print(f"Dropped {before - len(df)} rows (commit_type ≠ {FILTER_COMMIT_TYPE!r}). Remaining: {len(df)}")
    else:
        separator("Step 2 — Commit type filter skipped (FILTER_COMMIT_TYPE = None)")
        print(f"  Commit type distribution:\n{df['commit_type'].value_counts(dropna=False).to_string()}")

    # ── Step 3: Issue description filter ─────────────────────────────────────
    if REQUIRE_ISSUE_DESCRIPTION:
        separator("Step 3 — Issue description filter (drop null / empty descriptions)")
        before = len(df)
        df = df[df["issue_description"].notna() & (df["issue_description"].str.strip() != "")].copy()
        print(f"Dropped {before - len(df)} rows (missing issue description). Remaining: {len(df)}")
    else:
        separator("Step 3 — Issue description filter skipped (REQUIRE_ISSUE_DESCRIPTION = False)")

    # ── Step 3b: Exception test filter ───────────────────────────────────────
    if REQUIRE_EXCEPTION_TEST and "has_exception_test" in df.columns:
        separator("Step 3b — Exception test filter (drop rows without exception assertions in tests)")
        before = len(df)
        df = df[df["has_exception_test"] == True].copy()
        print(f"Dropped {before - len(df)} rows (no exception test). Remaining: {len(df)}")
    elif REQUIRE_EXCEPTION_TEST:
        separator("Step 3b — Exception test filter skipped (has_exception_test column missing — re-run collect.py)")
    else:
        separator("Step 3b — Exception test filter skipped (REQUIRE_EXCEPTION_TEST = False)")

    # ── Step 4: Diff size filter ──────────────────────────────────────────────
    separator(f"Step 4 — Diff size filter (≤{MAX_DIFF_LINES} lines, ≤{MAX_DIFF_FILES} files)")
    before = len(df)
    df = df[
        (df["diff_lines"] <= MAX_DIFF_LINES) &
        (df["diff_files"] <= MAX_DIFF_FILES)
    ].copy()
    print(f"Dropped {before - len(df)} rows (diff too large). Remaining: {len(df)}")
    print(f"\ndiff_lines — mean: {df['diff_lines'].mean():.1f}, "
          f"median: {df['diff_lines'].median():.1f}, max: {df['diff_lines'].max()}")
    print(f"diff_files — mean: {df['diff_files'].mean():.1f}, max: {df['diff_files'].max()}")

    # ── Step 5: Source file count filter ─────────────────────────────────────
    if MAX_SOURCE_FILES is not None and "source_files_count" in df.columns:
        separator(f"Step 5 — Source file count filter (≤{MAX_SOURCE_FILES} non-test Python files)")
        before = len(df)
        df = df[df["source_files_count"].isna() | (df["source_files_count"] <= MAX_SOURCE_FILES)].copy()
        print(f"Dropped {before - len(df)} rows (source_files_count > {MAX_SOURCE_FILES}). Remaining: {len(df)}")
        if df["source_files_count"].notna().any():
            print(f"source_files_count — mean: {df['source_files_count'].mean():.1f}, "
                  f"max: {df['source_files_count'].max()}")
    elif MAX_SOURCE_FILES is not None:
        separator("Step 5 — Source file count filter skipped (column not yet in dataset — re-run collect.py)")
    else:
        separator("Step 5 — Source file count filter skipped (MAX_SOURCE_FILES = None)")

    # ── Step 6: 1:1 root cause → dominant fix mapping ────────────────────────
    if ENFORCE_DOMINANT_FIX:
        separator("Step 6 — Enforce dominant fix per root cause (1:1 mapping)")
        rc_to_fix = build_dominant_fix_map(df)
        print("\nDominant fix per root cause:")
        for rc, fx in sorted(rc_to_fix.items(),
                              key=lambda x: -(df["root_cause_grp"] == x[0]).sum()):
            n_total = (df["root_cause_grp"] == rc).sum()
            n_match = ((df["root_cause_grp"] == rc) & (df["fix_grp"] == fx)).sum()
            print(f"  {rc}\n    → {fx}  ({n_match}/{n_total}, {n_match/n_total:.0%})")
        df["_dominant_fix"] = df["root_cause_grp"].map(rc_to_fix)
        before = len(df)
        df = df[df["fix_grp"] == df["_dominant_fix"]].drop(columns=["_dominant_fix"])
        print(f"\nDropped {before - len(df)} rows (non-dominant fix). Remaining: {len(df)}")
    else:
        separator("Step 6 — Skipped (ENFORCE_DOMINANT_FIX = False)")

    # ── Step 7: Drop rare root causes ─────────────────────────────────────────
    separator(f"Step 7 — Drop root causes with < {MIN_RC_COUNT} examples")
    rc_counts = df["root_cause_grp"].value_counts()
    kept  = rc_counts[rc_counts >= MIN_RC_COUNT].index
    dropped_rcs = rc_counts[rc_counts < MIN_RC_COUNT]
    if not dropped_rcs.empty:
        print("Dropped categories:")
        for rc, cnt in dropped_rcs.items():
            print(f"  {cnt:3d}  {rc}")
    df = df[df["root_cause_grp"].isin(kept)].copy()
    print(f"Remaining: {len(df)} rows")
    print_dist(df["root_cause_grp"], "Kept root causes")

    # ── Step 8: Class balancing ───────────────────────────────────────────────
    separator(f"Step 8 — Class balancing (strategy={BALANCE_STRATEGY!r}"
              + (f", cap={MAX_EXAMPLES_PER_RC}" if BALANCE_STRATEGY == "cap" else "") + ")")
    before = len(df)
    df = apply_balance(df, BALANCE_STRATEGY, MAX_EXAMPLES_PER_RC, RANDOM_SEED)
    print(f"Rows before: {before}  →  after: {len(df)}")
    print_dist(df["root_cause_grp"], "Distribution after balancing")

    # ── Step 9: Stratified train / eval split (opt-in via --split) ───────────
    if no_split:
        separator("Step 9 — No split: full filtered dataset written to eval set")
        df_eval = df
    else:
        separator(f"Step 9 — Stratified split ({TRAIN_RATIO:.0%} skill / {1-TRAIN_RATIO:.0%} eval)")
        df_train, df_eval = stratified_split(df, TRAIN_RATIO, RANDOM_SEED)
        df_train.to_csv(TRAIN_OUT)

    df_eval.to_csv(EVAL_OUT)

    # ── Summary report ────────────────────────────────────────────────────────
    separator("Summary")
    total_raw = pd.read_csv(input_path, index_col=0)
    print(f"\n{'Dataset':<35} {'Rows':>5}  {'Root causes':>12}")
    print(f"{'─'*35} {'─'*5}  {'─'*12}")
    print(f"{'Raw (enriched input)':<35} {len(total_raw):>5}  {total_raw['root_cause_grp'].nunique():>12}")
    print(f"{'After all filters + balancing':<35} {len(df):>5}  {df['root_cause_grp'].nunique():>12}")

    if no_split:
        print(f"\nExamples per root cause ({len(df_eval)} total):")
        rc_counts = df_eval["root_cause_grp"].value_counts()
        for rc, cnt in rc_counts.items():
            bar = "█" * (cnt // 5)
            print(f"  {cnt:4d}  {bar}  {rc}")
        print(f"\nSaved: {EVAL_OUT}")
    else:
        print(f"{'  → skill examples (train)':<35} {len(df_train):>5}")
        print(f"{'  → evaluation set (eval)':<35} {len(df_eval):>5}")
        print(f"\nSaved:")
        print(f"  {TRAIN_OUT}")
        print(f"  {EVAL_OUT}")
        print_dist(df_train["root_cause_grp"], "Skill examples by root cause")
        print_dist(df_eval["root_cause_grp"],  "Evaluation set by root cause")

    separator()
    print(f"\nActive constants:")
    print(f"  FILTER_COMMIT_TYPE        = {FILTER_COMMIT_TYPE!r}")
    print(f"  REQUIRE_ISSUE_DESCRIPTION = {REQUIRE_ISSUE_DESCRIPTION}")
    print(f"  REQUIRE_EXCEPTION_TEST    = {REQUIRE_EXCEPTION_TEST}")
    print(f"  MAX_DIFF_LINES            = {MAX_DIFF_LINES}")
    print(f"  MAX_DIFF_FILES            = {MAX_DIFF_FILES}")
    print(f"  MAX_SOURCE_FILES          = {MAX_SOURCE_FILES}")
    print(f"  MIN_RC_COUNT              = {MIN_RC_COUNT}")
    print(f"  ENFORCE_DOMINANT_FIX      = {ENFORCE_DOMINANT_FIX}")
    print(f"  BALANCE_STRATEGY          = {BALANCE_STRATEGY!r}")
    if BALANCE_STRATEGY == "cap":
        print(f"  MAX_EXAMPLES_PER_RC       = {MAX_EXAMPLES_PER_RC}")
    if not no_split:
        print(f"  TRAIN_RATIO               = {TRAIN_RATIO}")
        print(f"  RANDOM_SEED               = {RANDOM_SEED}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", default=INPUT_PATH, type=Path,
                        help="Path to enriched CSV (output of collect.py)")
    parser.add_argument("--split", action="store_true",
                        help="Perform stratified train/eval split (produces skill_examples.csv)")
    parser.add_argument("--mode", default="test", choices=["test", "judge"],
                        help="'test' (strict, requires exception tests) or "
                             "'judge' (relaxed, LLM-as-judge mode)")
    args = parser.parse_args()
    main(args.input, no_split=not args.split, mode=args.mode)
