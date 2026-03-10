---
name: exception-handling-repair
description: >
  Use this skill whenever the user asks to fix, repair, analyze, review, or improve
  exception handling bugs in Python code. Triggers include: code with try/except blocks,
  raise statements, exception propagation issues, error handling anti-patterns, swallowed
  exceptions, missing exception handling, wrong exception types, finally block issues,
  import errors, or any mention of fixing crashes, runtime errors, or unhandled exceptions.
  Also use when the user shares a Python traceback, mentions "exception", "error handling",
  "try/except", "raise", or asks why their code is crashing. Always consult this skill
  before generating any exception handling fix — do NOT rely on generic repair instincts.
---

# Exception Handling Repair Skill

This skill operationalizes an empirically derived catalog of exception handling root causes
and fix patterns. Before generating any patch, you MUST:

1. Identify the root cause from the catalog below
2. Apply ONLY the designated repair pattern for that root cause
3. Enforce the guardrails listed at the end of this file

---

## Repair Workflow

```
INPUT: Buggy Python code or description of exception handling issue
  ↓
STEP 1: Diagnose — match symptoms to a root cause in the catalog
  ↓
STEP 2: Select — use only the designated repair pattern for that root cause
  ↓
STEP 3: Apply — generate the fix following the before/after pattern examples
  ↓
STEP 4: Validate — check all guardrails before returning the patch
```

For detailed catalog with examples → read `references/catalog.md`

---

## Quick Reference: Root Cause → Repair Pattern Mapping

| Root Cause | Designated Repair Pattern |
|---|---|
| Unhandled Exception | **Add exception handling block** |
| Incorrect Handling Action | Modify exception handling logic |
| Missing Exception Raising Condition | Add raise condition |
| Improper Exception Message | Improve error message content |
| Incorrect Re-raising of Exceptions | Improve re-raising logic |
| API-Related Exception Handling Errors | Update exception type handling |
| Wrong Exception Type | Replace with appropriate exception type |
| Unexpected Raising | Remove unnecessary raise statement |
| Wrong Raise Type | Replace with correct exception type |
| Import-Related Exception | Add exception handling around imports |
| Improper Finally Block Usage | Improve finally mechanism |
| Python Version Compatibility Issue | Adapt exception handling to Python version |

---

## Exception-Specific Guardrails

Before returning ANY fix, verify:

- ✅ No empty `except` blocks (bare `except: pass` is never acceptable)
- ✅ No overly broad `except Exception` unless explicitly justified with a comment
- ✅ No silent exception suppression (catching and discarding without logging)
- ✅ Re-raises must preserve original cause (use `raise NewException(...) from original`)
- ✅ Stack traces must be preserved when re-raising
- ✅ `finally` blocks must guarantee resource cleanup

---

## Diagnosis Guide: Matching Symptoms to Root Causes

| Symptom | Likely Root Cause |
|---|---|
| Program crashes with unhandled traceback | Unhandled Exception |
| Code continues with wrong/corrupt state after error | Incorrect Handling Action |
| Silent failure, no exception raised for invalid input | Missing Exception Raising Condition |
| Confusing or unhelpful error message | Improper Exception Message |
| Stack trace cut off or context lost after rethrow | Incorrect Re-raising of Exceptions |
| Crashes after upgrading a library/dependency | API-Related Exception Handling Errors |
| Exception not caught by the intended handler | Wrong Exception Type |
| Valid execution path interrupted unnecessarily | Unexpected Raising |
| Error semantics confusing, wrong exception family | Wrong Raise Type |
| App crashes on startup / import failures | Import-Related Exception |
| Resource leaks, unclosed files/connections | Improper Finally Block Usage |
| Works on Python 3.8 but fails on 3.11+ | Python Version Compatibility Issue |

---

Read `references/catalog.md` for full descriptions, symptoms, and before/after Python examples for each root cause.