# Worked Examples — Exception Handling Repair (Abstract Examples)

Each example describes a repair transformation using abstract Python.
The `⟹` symbol separates the **before** pattern (left) from the **after** pattern.

**Metavariable conventions:**
- `EXPR` — any expression; `STMT` — any statement; `BLOCK` — block of statements
- `EXC` — exception type; `MSG` — string message; `VAR` — variable name
- `FUNC` — function name; `ARG` / `ARGS` — argument(s); `PRED` — boolean predicate
- `*` after a symbol means zero or more occurrences

---

## Example 1 — Unhandled Exception → Add exception handling block

**Root cause:** Unhandled Exception

```python
# BEFORE
def FUNC(*ARGS):
    STMT*
    EXPR                        
    STMT*
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    STMT*
    try:
        EXPR
    except EXC:
        HANDLER
    STMT*
```

**provided**
- `(→)` `EXPR` can raise `EXC` and no enclosing handler catches it
- `(→)` `HANDLER` does not re-raise `EXC`

---

## Example 2 — Incorrect Handling Action → Modify exception handling logic

**Root cause:** Incorrect Handling Action

```python
# BEFORE
def FUNC(*ARGS):
    if COND:
        VAR = EXPR_RISKY        
    else:
        BLOCK_ALT
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    VAR = None
    if COND:
        try:
            VAR = EXPR_RISKY
        except EXC:
            pass

    if VAR is None:
        BLOCK_ALT
```

**provided**
- `(→)` `EXPR_RISKY` may raise `EXC` in a non-fatal way
- `(→)` `BLOCK_ALT` is a valid fallback when `VAR` is unavailable
- `(←)` the original `else` branch and the new `if VAR is None` branch are semantically equivalent

---

## Example 2b — Incorrect Handling Action (fallback swallowing) → Nest fallback; raise on total failure

**Root cause:** Incorrect Handling Action

```python
# BEFORE
def FUNC(*ARGS):
    try:
        return ATTEMPT_1(*ARGS)
    except EXC:
        pass                    # swallowed — execution falls through

    try:
        return ATTEMPT_2(*ARGS)
    except EXC:
        return EMPTY_VALUE      # silent failure: total failure returns empty
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    try:
        return ATTEMPT_1(*ARGS)
    except EXC:
        try:
            return ATTEMPT_2(*ARGS)
        except EXC as e:
            raise EXC_EXPLICIT(MSG) from e   # total failure is explicit
```

**provided**
- `(→)` `ATTEMPT_1` and `ATTEMPT_2` are ordered fallback strategies for the same operation
- `(→)` `except EXC: pass` in the first block silently discards the failure and gives no signal to callers
- `(→)` returning `EMPTY_VALUE` when all attempts fail hides a real error from the caller
- `(→)` nesting `ATTEMPT_2` inside the first `except` makes the fallback relationship explicit in the code structure
- `(→)` `EXC_EXPLICIT` signals total failure with enough context for the caller to diagnose the problem
- `(←)` when `ATTEMPT_1` succeeds its return value is unchanged; `ATTEMPT_2` is only tried on failure

---

## Example 3 — Missing Exception Raising Condition → Add raise condition

**Root cause:** Missing Exception Raising Condition

```python
# BEFORE
def FUNC(*ARGS):
    """DOCSTRING"""
    BODY
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    """DOCSTRING"""
    for ARG in ARGS:
        if not PRED(ARG):
            raise EXC(MSG.format(repr(ARGS)))
    BODY
```

**provided**
- `(→)` `PRED` is the validity predicate for elements of `ARGS`
- `(→)` `EXC` is the standard exception type for this kind of invalid input
- `(→)` `BODY` produces incorrect behaviour or raises obscure errors when `PRED(ARG)` is false

---

## Example 4 — Improper Exception Message → Improve error message content

**Root cause:** Improper Exception Message

```python
# BEFORE
def FUNC(*ARGS):
    raise EXC("... STALE_NAME ...")
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    raise EXC("... CORRECT_NAME ...")
```

**provided**
- `(→)` `STALE_NAME` refers to a renamed or removed identifier
- `(→)` `CORRECT_NAME` is the current correct identifier
- `(←)` exception type and control flow are unchanged
- `(←)` every occurrence of `STALE_NAME` in exception messages across the function is updated

---

## Example 5 — Incorrect Re-raising of Exceptions → Improve re-raising logic

**Root cause:** Incorrect Re-raising of Exceptions

```python
# BEFORE
def FUNC(*ARGS):
    try:
        STMT*
    except EXC as e:
        HANDLER_STMT*
        raise Exception(MSG)
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    try:
        STMT*
    except EXC as e:
        HANDLER_STMT*
        raise EXC(MSG) from e
```

**provided**
- `(→)` `raise Exception(MSG)` replaces the specific `EXC` with a generic type, hiding diagnostic detail
- `(→)` constructing a new exception object resets the traceback, making the true origin of the error hard to find
- `(→)` `raise EXC(MSG) from e` preserves the exception type and explicitly chains `e` as the cause
- `(←)` `HANDLER_STMT*` and control flow are unchanged; only the raise form is corrected

---

## Example 5b — Incorrect Re-raising (structural placement) → Move raise into else clause

**Root cause:** Incorrect Re-raising of Exceptions

```python
# BEFORE
def FUNC(*ARGS):
    if PRED_1(ARG):
        BLOCK_1
    elif PRED_2(ARG):
        BLOCK_2
    raise EXC(MSG)          # always executes — fires after BLOCK_1 or BLOCK_2 too
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    if PRED_1(ARG):
        BLOCK_1
    elif PRED_2(ARG):
        BLOCK_2
    else:
        raise EXC(MSG)      # fires only when no branch matched
```

**provided**
- `(→)` `BLOCK_1` and `BLOCK_2` do not `return` or `raise`, so execution falls through to the `raise` after any branch
- `(→)` the intent is to raise only on the unmatched path; the missing `else` makes it unconditional
- `(→)` adding `else:` makes the raise conditional on no branch matching, restoring the intended guard semantics
- `(←)` `BLOCK_1`, `BLOCK_2`, `PRED_1`, `PRED_2`, and `MSG` are unchanged; only the structural placement is fixed

---

## Example 6 — API-Related Exception Handling Errors → Update exception type handling

**Root cause:** API-Related Exception Handling Errors

```python
# BEFORE
def FUNC(*ARGS):
    try:
        OPERATION
    except BROAD_EXC:
        HANDLER
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    try:
        OPERATION
    except SPECIFIC_EXC_1:
        HANDLER_1
    except SPECIFIC_EXC_2 as e:
        HANDLER_2
```

**provided**
- `(→)` a dependency upgrade changed the exception hierarchy: `BROAD_EXC` no longer accurately represents the failure modes of `OPERATION`
- `(→)` `SPECIFIC_EXC_1` and `SPECIFIC_EXC_2` are the exception types the current API version actually raises
- `(→)` splitting into targeted handlers allows distinct recovery logic per failure mode
- `(←)` `OPERATION` and the overall control flow are unchanged; only the caught types and handlers are updated

---

## Example 7 — Wrong Exception Type → Replace with appropriate exception type

**Root cause:** Wrong Exception Type

```python
# BEFORE
def FUNC(*ARGS):
    if not PRED(ARG):
        raise Exception(MSG)
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    if not PRED(ARG):
        raise SPECIFIC_EXC(MSG)
```

**provided**
- `(→)` `Exception` is too broad: callers cannot catch this failure selectively without catching everything
- `(→)` `SPECIFIC_EXC` (e.g. `TypeError`, `ValueError`, `KeyError`) accurately represents the nature of the violation detected by `PRED`
- `(→)` downstream handlers that catch `SPECIFIC_EXC` will now trigger correctly; handlers for other types will not be affected
- `(←)` the guard condition, message, and surrounding logic are unchanged

---

## Example 8 — Unexpected Raising → Remove unnecessary raise

**Root cause:** Unexpected Raising

```python
# BEFORE
def FUNC(*ARGS):
    if PRED(ARG):
        raise EXC(MSG)
    BODY
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    if PRED(ARG):
        FALLBACK
    BODY
```

**provided**
- `(→)` the condition `PRED(ARG)` represents a valid, expected input state — not a programming error
- `(→)` raising `EXC` here interrupts callers that pass legitimate values satisfying `PRED`
- `(→)` `FALLBACK` is a safe, semantically correct response for this state (e.g. return a default, use an alternative path)
- `(←)` `BODY` and all other control flow are unchanged

---

## Example 9 — Wrong Raise Type → Replace with correct exception type

**Root cause:** Wrong Raise Type

```python
# BEFORE
def FUNC(*ARGS):
    if not PRED(ARG):
        raise WRONG_EXC(MSG)
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    if not PRED(ARG):
        raise CORRECT_EXC(MSG)
```

**provided**
- `(→)` `WRONG_EXC` is a concrete exception type but misclassifies the failure (e.g. `RuntimeError` for a type contract violation)
- `(→)` `CORRECT_EXC` reflects what actually went wrong and matches caller expectations (e.g. `TypeError`, `ValueError`)
- `(→)` handlers upstream that catch `CORRECT_EXC` will now trigger; handlers that catch `WRONG_EXC` will not be incorrectly activated
- `(←)` the guard condition, message, and surrounding logic are unchanged

---

## Example 10 — Import-Related Exception → Add exception handling around imports

**Root cause:** Import-Related Exception

```python
# BEFORE
import MODULE as ALIAS
```

⟹

```python
# AFTER
try:
    import MODULE as ALIAS
except ImportError:
    ALIAS = None
```

**provided**
- `(→)` `MODULE` is an optional dependency; its absence should not prevent the rest of the program from loading
- `(→)` wrapping the import guards against `ImportError` (missing module) or `ModuleNotFoundError`
- `(→)` callers check `if ALIAS is not None` before using it, so `None` is a valid sentinel
- `(←)` when `MODULE` is present the import succeeds and `ALIAS` is used normally

---

## Example 11 — Improper Finally Block Usage → Improve finally mechanism

**Root cause:** Improper Finally Block Usage

```python
# BEFORE
def FUNC(*ARGS):
    RESOURCE = ACQUIRE()
    BODY
    CLEANUP
    return RESULT
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    RESOURCE = ACQUIRE()
    try:
        BODY
        return RESULT
    finally:
        CLEANUP
```

**provided**
- `(→)` `BODY` can raise, leaving `RESOURCE` unreleased and `CLEANUP` skipped
- `(→)` moving `CLEANUP` into a `finally` block guarantees it runs regardless of success or failure
- `(←)` `BODY` and `RESULT` are unchanged; only the cleanup guarantee is added

---

## Example 12 — Python Version Compatibility Issue → Adapt exception handling to Python version

**Root cause:** Python Version Compatibility Issue

```python
# BEFORE
try:
    STMT*
except EXC, VAR:
    HANDLER
```

⟹

```python
# AFTER
try:
    STMT*
except EXC as VAR:
    HANDLER
```

**provided**
- `(→)` the comma form `except EXC, VAR` is a `SyntaxError` in Python 3; the `as` keyword is required
- `(→)` `STMT*`, `HANDLER`, and the caught exception type are semantically identical — only the syntax is updated
- `(←)` behaviour is fully preserved across the change
