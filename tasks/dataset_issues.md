# Dataset Issues Analysis
_Generated: 2026-04-10_

## Context

This analysis covers the 44-prompt eval set in `dataset/eval_prompts.json`, based on
examining all graded responses in `results/run_20260407_223431/` and auditing the
full patch content for every prompt.

---

## Issue 1 — Patches bundle large amounts of non-EH code (biggest problem)

**64% of prompts (28/44) span multiple files.** Many of those commits mixed in
completely unrelated logic alongside the EH change.

The grader's `fix_semantically_correct` requires matching the full ground truth.
A model that fixes only the EH part correctly will still fail semantic grading.

| id | Root cause | Total lines | Non-EH lines | What the noise is |
|----|------------|-------------|--------------|-------------------|
| 1  | Incorrect Handling Action | 90 | 54 (60%) | AWS IAM role/policy methods |
| 11 | Improper Exception Message | 67 | 48 (72%) | URL parsing + 40 lines of new tests |
| 4  | Improper Exception Message | 57 | 28 (49%) | Boto connection methods |
| 41 | Incorrect Handling Action | 49 | 30 (61%) | Tokenizer/parser logic |
| 31 | Missing Exception Raising Condition | 37 | 31 (84%) | Loop/isinstance logic |
| 13 | Improper Finally Block Usage | 50 | 29 (58%) | `threading`, `ContextVar` imports |
| 26 | Improper Exception Message | 68 | 30 (44%) | Django form fields |
| 39 | Incorrect Handling Action | 83 | 31 (37%) | Playbook path/file helpers |
| 22 | Import-Related Exception | 89 | 37 (42%) | matplotlib/scipy flag setup |
| 43 | Python Version Compatibility | 36 | 22 (61%) | Ansible env/path helpers |
| 15 | Unhandled Exception | 43 | 20 (47%) | SSH config helpers |
| 38 | Wrong Raise Type | 63 | 20 (32%) | numpy ediff1d test code |
| 23 | Missing Exception Raising Condition | 23 | 15 (65%) | String formatting logic |

**Root problem:** commits were collected at the commit level, not scoped to the
EH-relevant hunk. A single commit can fix an EH bug alongside unrelated refactors,
and the entire diff ends up as the ground truth.

---

## Issue 2 — Root cause labels don't match the actual fix

### id=0 — labeled "Incorrect Re-raising of Exceptions"
Actual fix: restructures `if/elif` into `if/elif/else: raise KeyError` and changes
`np.searchsorted` boundary logic (separate `side='left'` / `side='right'` calls).
No re-raising involved. Closest real category: **Missing Exception Raising Condition**
(raise was unconditional; fix makes it conditional via `else`).

### id=27 — labeled "Incorrect Re-raising of Exceptions"
Actual fix:
1. Changes type annotation `Mapping` → `MutableMapping` (two places)
2. Fixes two `raise IntegrationError(...)` calls where string concatenation was
   broken (missing period + space between two adjacent string literals)
3. Removes forward-reference quotes from type hints

No re-raising at all. Closest real category: **Improper Exception Message**.

### id=28 — labeled "Incorrect Re-raising of Exceptions"
Actual fix: removes a `_cache` field on `ResultSet` that was short-circuiting
error propagation. The "re-raising" is very indirect. Bulk of the diff is a new
`raise_error` integration test task — not an EH repair.

---

## Issue 3 — Label mapping inconsistency between files

`eval_set.csv` uses raw labels that were remapped to catalog names in
`eval_prompts.json`. Some mappings are lossy or wrong:

| `eval_set` raw label | `eval_prompts` mapped label | Problem |
|----------------------|-----------------------------|---------|
| `Missing Exception Type` | `Unhandled Exception` | Different concepts — missing handler ≠ wrong exception type |
| `Missing Finally Block` | `Improper Finally Block Usage` | Acceptable remap |
| `Finally Block Should not Exists` | `Improper Finally Block Usage` | Two **opposite** bugs collapsed into one category |
| `API Misuse` | `API-Related Exception Handling Errors` | Acceptable remap |
| `Import Error` | `Import-Related Exception` | Acceptable remap |

The `Finally Block Should not Exists` → `Improper Finally Block Usage` collapse is
the most dangerous: the repair for the first is "remove the finally block" and
for the second is "add/fix the finally block". A model trained on the catalog
would apply the wrong repair.

---

## Issue 4 — `ground_truth_fix` is not scoped to EH

The `ground_truth_fix` field is derived from the full commit patch, not just the
EH-relevant lines. Examples:

**id=11 (Improper Exception Message)** — ground truth requires:
- Fix typo "retrive" → "retrieve" (EH-adjacent)
- Change `display.vvvv()` → `display.warning()` (log level, not EH)
- Add `urlparse`-based URL construction fix (not EH at all)
- Add 40+ lines of new pytest parametrize test (not EH)

**id=1 (Incorrect Handling Action)** — ground truth requires:
- Fix the exception handling action (EH)
- Also rewrite AWS IAM policy/role methods across 5 files (not EH)

A model producing a correct EH fix will fail `fix_semantically_correct` because
the grader expects all non-EH changes too.

---

## Summary Table

| Issue | Affected prompts |
|-------|-----------------|
| Ground truth includes non-EH changes (>20 non-EH added lines) | 13 / 44 (30%) |
| Mislabeled root cause | at least 3 (ids 0, 27, 28) |
| Label mapping collapses opposite bugs into one category | 2 (`Finally Block` variants) |
| Large multi-file diffs making prompt context ambiguous | 28 / 44 (64%) |

---

## Recommended Fixes

1. **Scope ground truth to EH-only hunks**: filter `ground_truth_fix` to only the
   lines that touch `except`, `raise`, `try`, `finally` and their immediate context.
   Or add a separate `ground_truth_eh_fix` field.

2. **Re-label mislabeled cases**: audit ids 0, 27, 28 (and any other
   "Incorrect Re-raising" cases) against the catalog definition before the next eval run.

3. **Split the Finally Block category**: separate "Missing Finally Block" and
   "Finally Block Should not Exists" into two distinct catalog entries with
   opposite repair patterns.

4. **Add a `non_eh_noise_pct` field** to `eval_prompts.json` so the grader can
   apply a lenient semantic check for high-noise cases.

5. **Consider `prompt_with_hint` variant for high-noise cases**: the hint prompt
   includes the diff, giving the model a signal about which specific issue was
   committed rather than asking it to guess from noisy code snippets.
