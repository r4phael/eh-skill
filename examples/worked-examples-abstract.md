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
    raise EXC(
        "PART_A"
        "PART_B"                # missing separator — Python silently concatenates
    )
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    raise EXC(
        "PART_A. PART_B"        # separator added; sentences correctly delimited
    )
```

**provided**
- `(→)` adjacent string literals produce a grammatically incorrect or misleading message
- `(←)` exception type and raise site are unchanged; only message text is corrected

---

## Example 6 — API-Related Exception Handling Errors → Update exception type handling

**Root cause:** API-Related Exception Handling Errors

```python
# BEFORE
def FUNC(*ARGS):
    raise EXC(MSG % ARGS)
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    logger.warn(MSG % ARGS)
```

**provided**
- `(→)` the scenario that triggered `raise` became a valid use case after an API change
- `(→)` callers expect execution to continue, not abort
- `(←)` the warning message conveys the same diagnostic content as the original exception message

---

## Example 7 — Wrong Exception Type → Replace with appropriate exception type

**Root cause:** Wrong Exception Type

```python
# BEFORE
def FUNC(*ARGS):
    try:
        SETUP_STMT*             
        OPERATION
    except Exception as e:
        self.fail_json(msg=MSG % e)
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    try:
        SETUP_STMT*
        ENV_VAR = VALUE         
        OPERATION
    except Exception as e:
        self.fail_json(msg=MSG % e)
```

**provided**
- `(→)` `OPERATION` raised because `SETUP_STMT*` was incomplete
- `(→)` adding `ENV_VAR = VALUE` completes the setup and prevents the spurious exception
- `(←)` the `except` clause and handler are unchanged

---

## Example 8 — Unexpected Raising → Remove unnecessary raise

**Root cause:** Unexpected Raising

```python
# BEFORE
def FUNC(*ARGS):
    OBJ = CONSTRUCTOR(ARGS)
    VAR = COLLECTION[OBJ.KEY]  # raises KeyError when OBJ.KEY is falsy
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    OBJ = CONSTRUCTOR(ARGS)

    if not OBJ.KEY:
        return SENTINEL

    VAR = COLLECTION[OBJ.KEY]
```

**provided**
- `(→)` `OBJ.KEY` being falsy is a valid "not found" scenario, not a programming error
- `(→)` callers handle `SENTINEL` (e.g., `None` tuple) as a normal result
- `(←)` the lookup and downstream code are unchanged when `OBJ.KEY` is truthy

---

## Example 9 — Wrong Raise Type → Replace with correct exception type

**Root cause:** Wrong Raise Type

```python
# BEFORE
def FUNC(*ARGS):
    try:
        STMT*
    except EXC as e:
        self.fail(MSG_1.format(KEY, str(e)))
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    try:
        STMT*
    except EXC as e:
        self.log(MSG_1.format(KEY, str(e)))
        self.log(MSG_2.format(KEY))
        self.log(MSG_3)
```

**provided**
- `(→)` the failure is non-blocking; callers should continue after logging
- `(→)` `self.fail()` raises a fatal exception; `self.log()` does not
- `(←)` all log messages together convey the same diagnostic content as the original `fail` message

---

## Example 10 — Import-Related Exception → Add exception handling around imports

**Root cause:** Import-Related Exception

```python
# BEFORE
def FUNC(*ARGS):
    try:
        import MODULE as ALIAS
    except ImportError:
        ALIAS = None
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    try:
        import MODULE as ALIAS
    except:
        ALIAS = None            
```

**provided**
- `(→)` `MODULE` can raise exceptions other than `ImportError` at import time (e.g., `RuntimeError` from a broken native extension)
- `(→)` treating any import failure as "module unavailable" is correct for this call site
- `(←)` the fallback assignment `ALIAS = None` is unchanged

---

## Example 11 — Improper Finally Block Usage → Improve finally mechanism

**Root cause:** Improper Finally Block Usage

```python
# BEFORE
def FUNC(*ARGS):
    try:
        INIT
        BODY
        return RESULT
    except EXC as e:
        HANDLER
        return FALLBACK
    finally:
        CLEANUP                 
```

⟹

```python
# AFTER
def FUNC(*ARGS):
    try:
        INIT
        BODY
        CLEANUP                 
        return RESULT
    except EXC as e:
        HANDLER
        return FALLBACK
```

**provided**
- `(→)` `CLEANUP` is only valid after `INIT` succeeds
- `(→)` `CLEANUP` in `finally` raises when called after a failed `INIT`, masking the original exception
- `(←)` `CLEANUP` is not needed in the `except` branch

---

## Example 12 — Python Version Compatibility Issue → Adapt exception handling to Python version

**Root cause:** Python Version Compatibility Issue

```python
# BEFORE
def CALLER(*ARGS):
    ...
    DIRECT_PATH_EXPR        
    ...
```

⟹

```python
# AFTER
def CALLER(*ARGS):
    ...
    HELPER()
    ...

def HELPER():               
    if SOURCE_CHECK:
        return DIRECT_PATH_EXPR

    try:
        return HELPER.cached_result
    except AttributeError:
        pass

    HELPER.cached_result = COMPUTE_ISOLATED_PATH()
    return HELPER.cached_result
```

**provided**
- `(→)` `DIRECT_PATH_EXPR` breaks isolation or behaves differently across Python versions
- `(→)` `COMPUTE_ISOLATED_PATH()` produces a version-neutral result suitable for caching
- `(←)` `HELPER.cached_result` stores state on the function object — do NOT substitute `functools.lru_cache` or a module-level variable
