# eh-skill

A Claude Code skill for repairing Python exception handling bugs, built with an empirically derived catalog of root causes and fix patterns. The project includes dataset collection, eval infrastructure, and grading pipelines to measure skill effectiveness.

## Project Structure

```
SKILL.md              # The skill definition (loaded as system prompt during evals)
references/catalog.md # Full root-cause catalog with before/after Python examples
examples/worked-examples.md  # Worked fix examples for each root cause
dataset/              # Source data: raw bugs, enriched dataset, eval prompts
evals/evals.json      # Claude Code eval suite (used by /eval command)
scripts/              # Pipeline scripts (collect, filter, build_prompts, run_eval, grade_eval)
results/              # Eval run outputs (responses, grades, summary.md)
tasks/                # todo.md, lessons.md
tests/                # cases.md + run_eval.py (lightweight test runner)
```

## Key Files

- **SKILL.md** — skill loaded into system prompt; references `references/catalog.md` and `examples/worked-examples.md`
- **dataset/eval_prompts.json** — 95 eval prompts with `prompt_minimal` and `prompt_hint` variants
- **scripts/run_eval.py** — runs prompts through Claude in two configs: `without_skill` vs `with_skill`
- **scripts/grade_eval.py** — uses Claude-as-judge to score root cause ID, fix pattern, and fix semantics
- **results/run_<timestamp>/summary.md** — human-readable report with per-root-cause metrics

## Running Evals

```bash
# Run the full eval (95 prompts × 2 configs) — uses Claude Pro subscription by default
python scripts/run_eval.py

# Resume a previous run
python scripts/run_eval.py --run-dir results/run_<timestamp>

# Dry-run with first N prompts
python scripts/run_eval.py --limit 5

# Prompt variants: minimal (default) or hint
python scripts/run_eval.py --prompt-variant hint

# Grade results
python scripts/grade_eval.py --run-dir results/run_<timestamp>

# Use Anthropic API key instead (--backend=api)
python scripts/run_eval.py --backend api --api-key $ANTHROPIC_API_KEY
python scripts/grade_eval.py --run-dir results/run_<timestamp> --backend api --api-key $ANTHROPIC_API_KEY
```

## Eval Configuration

- **Model**: `claude-sonnet-4-6`
- **Temperature**: `0.0` (deterministic)
- **Grader model**: `claude-sonnet-4-6`
- **Configurations**: `without_skill` (no system prompt) vs `with_skill` (SKILL.md + catalog + examples)
- **Metrics**: root cause identification, fix pattern accuracy, fix semantic correctness

## Root Cause Catalog (12 categories)

| Root Cause | Repair Pattern |
|---|---|
| Unhandled Exception | Add exception handling block |
| Incorrect Handling Action | Modify exception handling logic |
| Missing Exception Raising Condition | Add raise condition |
| Improper Exception Message | Improve error message content |
| Incorrect Re-raising of Exceptions | Use `raise ... from e` |
| API-Related Exception Handling Errors | Update exception type handling |
| Wrong Exception Type | Replace with appropriate type |
| Unexpected Raising | Remove unnecessary raise |
| Wrong Raise Type | Replace with correct exception type |
| Import-Related Exception | Add handling around imports |
| Improper Finally Block Usage | Improve finally mechanism |
| Python Version Compatibility Issue | Adapt to Python version |

## Dependencies

- `anthropic` — Anthropic Python SDK
- `pandas` — used in `grade_eval.py`

No `requirements.txt` or `pyproject.toml` currently exists; install manually.