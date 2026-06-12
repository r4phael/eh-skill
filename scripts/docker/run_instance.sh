#!/usr/bin/env bash
# run_instance.sh — entrypoint for each eval container
# Environment variables consumed:
#   REPO_CLONE_URL   HTTPS git URL of the repo
#   PARENT_SHA       Commit SHA of the buggy version (test mode only)
#   FIX_SHA          Commit SHA of the fix (both modes)
#   FAILING_TESTS    Space-separated pytest node IDs (test mode only)
#   PROMPT           Base64-encoded eval prompt
#   ANTHROPIC_API_KEY
#   CONFIG           with_skill | without_skill
#   SKILL_CONTENT    Base64-encoded skill system prompt (empty when without_skill)
#   EVAL_MODE        test (default) | judge
#     test  — clone repo at PARENT_SHA, run tests before/after Claude Code repair
#     judge — clone repo at FIX_SHA^ (buggy state), run Claude Code with full tools,
#             save JSON text response; no tests
#   CLAUDE_MODEL     Claude model ID (default: claude-sonnet-4-6)

set -euo pipefail

mkdir -p /results

# ── Step 1: clone and checkout the buggy commit ──────────────────────────────
git clone --filter=blob:none --no-checkout "$REPO_CLONE_URL" /repo
cd /repo

if [ "${EVAL_MODE:-test}" = "judge" ]; then
    # Fetch the fix commit plus its parent (depth=2), then checkout the parent
    git fetch --depth=2 origin "$FIX_SHA" 2>&1 || true
    git checkout "${FIX_SHA}^" 2>/dev/null || git checkout FETCH_HEAD
else
    git fetch --depth=1 origin "$PARENT_SHA"
    git checkout FETCH_HEAD

    # Overlay test files from the fix commit so tests reflect expected behavior.
    # At parent_sha, tests either don't exist yet or test old behavior;
    # the fix-commit version makes them fail on buggy code and pass after repair.
    if [ -n "${FIX_SHA:-}" ]; then
        git fetch --depth=1 origin "$FIX_SHA" 2>&1 || true
        for test_spec in $FAILING_TESTS; do
            test_file="${test_spec%%::*}"   # strip ::method_name if present
            if git show "${FIX_SHA}:${test_file}" > "${test_file}" 2>/dev/null; then
                echo "overlay: applied test from fix commit → $test_file"
            else
                echo "overlay: could not apply $test_file from $FIX_SHA (skipping)"
            fi
        done
    fi
fi

# ── Step 2: best-effort dependency install ────────────────────────────────────
pip install -q pytest || true

_pip_install() {
    set +e
    pip install "$@" 2>&1
    local rc=$?
    set -e
    return $rc
}

INSTALL_OK=0
if   _pip_install -e ".[dev,test,testing]" \
  || _pip_install -e ".[dev,test]" \
  || _pip_install -e ".[test]" \
  || _pip_install -e "." \
  || _pip_install "." \
  || _pip_install --ignore-requires-python -e ".[dev,test]" \
  || _pip_install --ignore-requires-python -e "." \
  || _pip_install --ignore-requires-python "."; then
    INSTALL_OK=1
fi

for req in \
    requirements.txt \
    requirements-dev.txt    requirements_dev.txt \
    requirements-test.txt   requirements_test.txt \
    test-requirements.txt   dev-requirements.txt \
    requirements/test.txt   requirements/testing.txt \
    requirements/dev.txt    requirements/extras.txt; do
    [ -f "$req" ] && { pip install -q -r "$req" 2>&1 || true; }
done

echo "install_ok=$INSTALL_OK"

# ── Judge mode: run Claude Code with full repo access, save JSON response ─────
if [ "${EVAL_MODE:-test}" = "judge" ]; then
    PROMPT_DECODED=$(echo "$PROMPT" | base64 -d)

    CLAUDE_ARGS=(
        --print
        --allowedTools Bash,Edit,Write
        --output-format text
        --model "${CLAUDE_MODEL:-claude-sonnet-4-6}"
    )
    if [ "$CONFIG" = "with_skill" ] && [ -n "${SKILL_CONTENT:-}" ]; then
        SKILL_DECODED=$(echo "$SKILL_CONTENT" | base64 -d)
        CLAUDE_ARGS+=(--system-prompt "$SKILL_DECODED")
    fi

    echo "$PROMPT_DECODED" | claude "${CLAUDE_ARGS[@]}" \
        > /results/response.txt 2>/results/claude_stderr.log || true

    echo "eval_mode=judge"
    echo "response_saved=$([ -s /results/response.txt ] && echo 1 || echo 0)"
    exit 0
fi

# ── Step 3: pre-repair test run ───────────────────────────────────────────────
set +e
python -m pytest $FAILING_TESTS --tb=no -q 2>&1
PRE_EXIT=$?
set -e

# Smart retry: if collection failed (exit 4) try installing any missing modules
if [ "$PRE_EXIT" -eq 4 ]; then
    MISSING=$(python -m pytest $FAILING_TESTS --tb=no -q 2>&1 \
        | grep -oP "(?<=No module named ')[^']+" | sort -u || true)
    if [ -n "$MISSING" ]; then
        for mod in $MISSING; do
            pkg=$(echo "$mod" | tr '_' '-' | cut -d'.' -f1)
            echo "smart-retry: installing missing module '$pkg'"
            pip install -q "$pkg" 2>&1 || true
        done
        set +e
        python -m pytest $FAILING_TESTS --tb=no -q 2>&1
        PRE_EXIT=$?
        set -e
    fi
fi

echo "pre_repair_exit=$PRE_EXIT"

# ── Step 4: decode prompt ─────────────────────────────────────────────────────
PROMPT_DECODED=$(echo "$PROMPT" | base64 -d)

# ── Step 5: build Claude Code args ───────────────────────────────────────────
CLAUDE_ARGS=(
    --print
    --allowedTools Bash,Edit,Write
    --output-format stream-json
    --verbose
    --model "${CLAUDE_MODEL:-claude-sonnet-4-6}"
)
if [ "$CONFIG" = "with_skill" ] && [ -n "$SKILL_CONTENT" ]; then
    SKILL_DECODED=$(echo "$SKILL_CONTENT" | base64 -d)
    CLAUDE_ARGS+=(--system-prompt "$SKILL_DECODED")
fi

# ── Step 6: run Claude Code (prompt via stdin) ────────────────────────────────
echo "$PROMPT_DECODED" | claude "${CLAUDE_ARGS[@]}" \
    > /results/claude_stream.jsonl 2>&1 || true

# ── Step 7: post-repair test run ──────────────────────────────────────────────
set +e
python -m pytest $FAILING_TESTS --tb=short -q --junit-xml=/results/junit.xml 2>&1
POST_EXIT=$?
set -e
echo "post_repair_exit=$POST_EXIT"

# ── Step 8: full-suite regression check (non-fatal) ──────────────────────────
set +e
python -m pytest --tb=no -q 2>&1 | tail -3
set -e

exit $POST_EXIT
