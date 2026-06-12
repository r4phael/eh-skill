"""
run_eval.py
-----------
Runs the 95 eval prompts through Claude in two configurations:
  - without_skill  : plain prompt, no skill context
  - with_skill     : prompt + SKILL.MD + catalog.md as system message

Results are saved to results/run_<timestamp>/responses/.
Resumable: already-completed prompt/config pairs are skipped on re-run.

Usage:
  # Claude Pro subscription (default)
  python scripts/run_eval.py [--run-dir PATH] [--prompt-variant minimal|hint]

  # Anthropic API key
  python scripts/run_eval.py --backend api --api-key KEY [--run-dir PATH]
"""

import argparse
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

import anthropic

# ── Configuration ─────────────────────────────────────────────────────────────
PROMPTS_FILE   = Path("dataset/eval_prompts.json")
SKILL_FILE     = Path("SKILL.md")
CATALOG_FILE   = Path("references/catalog.md")
EXAMPLES_FILE  = Path("examples/worked-examples.md")
RESULTS_ROOT   = Path("results")

MODEL          = "claude-sonnet-4-6"
MAX_TOKENS     = 2048
TEMPERATURE    = 0.0          # deterministic for reproducibility
SLEEP_BETWEEN  = 1.0          # seconds between API calls

# ── Backend ───────────────────────────────────────────────────────────────────
# "subscription" uses the `claude` CLI (Claude Pro / Max plan, no API key needed)
# "api"          uses the Anthropic Python SDK (requires --api-key)
BACKEND        = "subscription"

CONFIGURATIONS = ["without_skill", "with_skill"]

# ── Skill system prompt ────────────────────────────────────────────────────────

def load_skill_system_prompt() -> str:
    skill    = SKILL_FILE.read_text()
    catalog  = CATALOG_FILE.read_text()
    examples = EXAMPLES_FILE.read_text()
    return (
        f"{skill}\n\n"
        f"---\n\n"
        f"# Full Catalog Reference\n\n"
        f"{catalog}\n\n"
        f"---\n\n"
        f"{examples}"
    )

# ── Runner ────────────────────────────────────────────────────────────────────

def _run_subscription(prompt: str, system: str | None) -> dict:
    """Call the `claude` CLI using the user's Pro/Max subscription."""
    args = [
        "claude", "--print",
        "--output-format", "text",
        "--model", MODEL,
    ]
    if system:
        args += ["--system-prompt", system]

    t0 = time.time()
    proc = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=180)
    elapsed = round(time.time() - t0, 2)

    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"claude exited with code {proc.returncode}")

    return {
        "response_text": proc.stdout.strip(),
        "input_tokens":  0,
        "output_tokens": 0,
        "duration_s":    elapsed,
        "stop_reason":   "end_turn",
    }


def run_prompt(client: anthropic.Anthropic | None, prompt: str, system: str | None) -> dict:
    if BACKEND == "subscription":
        return _run_subscription(prompt, system)

    kwargs = dict(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )
    if system:
        kwargs["system"] = system

    t0 = time.time()
    response = client.messages.create(**kwargs)
    elapsed = round(time.time() - t0, 2)

    return {
        "response_text":  response.content[0].text,
        "input_tokens":   response.usage.input_tokens,
        "output_tokens":  response.usage.output_tokens,
        "duration_s":     elapsed,
        "stop_reason":    response.stop_reason,
    }


def main(api_key: str | None, run_dir: Path | None, prompt_variant: str, limit: int | None = None):
    global BACKEND
    if BACKEND == "api":
        if not api_key:
            api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise SystemExit("--api-key is required when --backend=api")
        client = anthropic.Anthropic(api_key=api_key)
    else:
        client = None
        print("Backend: Claude Pro subscription (claude CLI)")

    # Load prompts
    prompts = json.loads(PROMPTS_FILE.read_text())
    if limit:
        prompts = prompts[:limit]
        print(f"Dry-run: limiting to first {limit} prompts")
    print(f"Loaded {len(prompts)} prompts from {PROMPTS_FILE}")

    # Load skill system prompt
    skill_system = load_skill_system_prompt()
    print(f"Skill system prompt: {len(skill_system)} chars")

    # Set up run directory
    if run_dir is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_dir = RESULTS_ROOT / f"run_{ts}"
    resp_dir = run_dir / "responses"
    resp_dir.mkdir(parents=True, exist_ok=True)

    # Save run metadata
    meta_path = run_dir / "metadata.json"
    if not meta_path.exists():
        meta_path.write_text(json.dumps({
            "model":          MODEL,
            "max_tokens":     MAX_TOKENS,
            "temperature":    TEMPERATURE,
            "prompt_variant": prompt_variant,
            "configurations": CONFIGURATIONS,
            "n_prompts":      len(prompts),
            "skill_file":     str(SKILL_FILE),
            "catalog_file":   str(CATALOG_FILE),
            "examples_file":  str(EXAMPLES_FILE),
            "started_at":     datetime.now().isoformat(),
        }, indent=2))
    print(f"Run directory: {run_dir}")

    # Load checkpoint
    ckpt_path = run_dir / "checkpoint.json"
    completed = set(json.loads(ckpt_path.read_text()) if ckpt_path.exists() else [])
    print(f"Already completed: {len(completed)} / {len(prompts) * len(CONFIGURATIONS)}")

    total      = len(prompts) * len(CONFIGURATIONS)
    n_done     = len(completed)
    # Map CLI variant name to the key used in eval_prompts.json
    prompt_key = "prompt_with_hint" if prompt_variant == "hint" else f"prompt_{prompt_variant}"

    for entry in prompts:
        pid = entry["id"]
        prompt_text = entry[prompt_key]

        for config in CONFIGURATIONS:
            run_key = f"{pid}_{config}"
            if run_key in completed:
                continue

            system = skill_system if config == "with_skill" else None

            print(f"  [{n_done+1}/{total}] id={pid}  config={config}  "
                  f"rc={entry['root_cause'][:30]}", end=" ", flush=True)

            try:
                result = run_prompt(client, prompt_text, system)
                status = "ok"
            except Exception as e:
                result = {"error": str(e)}
                status = "error"

            # Save response
            out = {
                "prompt_id":    pid,
                "config":       config,
                "status":       status,
                "root_cause":   entry["root_cause"],
                "fix_group":    entry["fix_group"],
                "project":      entry["project"],
                "diff_lines":   entry["diff_lines"],
                "diff_files":   entry["diff_files"],
                "source_files_count":        entry.get("source_files_count"),
                "prompt_used":               prompt_text,
                "fixed_code":                entry.get("fixed_code"),
                "ground_truth_fix":          entry["ground_truth_fix"],
                "ground_truth_eh_fix":       entry.get("ground_truth_eh_fix"),
                "ground_truth_fix_group":    entry["ground_truth_fix_group"],
                "ground_truth_root_cause":   entry["ground_truth_root_cause"],
                "patch":                     entry["patch"],
                **result,
            }
            (resp_dir / f"{pid}_{config}.json").write_text(
                json.dumps(out, indent=2, ensure_ascii=False)
            )

            if status == "ok":
                completed.add(run_key)
                ckpt_path.write_text(json.dumps(sorted(completed)))
            n_done += 1

            tokens = result.get("input_tokens", 0) + result.get("output_tokens", 0)
            print(f"✓  {result.get('duration_s', '?')}s  {tokens} tokens")

            time.sleep(SLEEP_BETWEEN)

    print(f"\nAll done. Results in {run_dir}")
    print(f"Run grader next:  python scripts/grade_eval.py --run-dir {run_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backend",        default="subscription",
                        choices=["subscription", "api"],
                        help="'subscription' uses the claude CLI (default); "
                             "'api' uses the Anthropic SDK (requires --api-key)")
    parser.add_argument("--api-key",        default=None,
                        help="Anthropic API key (only needed with --backend=api)")
    parser.add_argument("--run-dir",        default=None, type=Path,
                        help="Resume an existing run directory")
    parser.add_argument("--prompt-variant", default="minimal",
                        choices=["minimal", "hint"],
                        help="Which prompt variant to use (default: minimal)")
    parser.add_argument("--limit", default=None, type=int,
                        help="Only run the first N prompts (for dry-runs)")
    args = parser.parse_args()
    BACKEND = args.backend
    main(args.api_key, args.run_dir, args.prompt_variant, args.limit)
