# Worked Examples — Exception Handling Repair (Abstract Laws)

Each law describes a repair transformation using abstract Python.
The `⟹` symbol separates the **before** pattern (left) from the **after** pattern.

**Metavariable conventions:**
- `EXPR` — any expression; `STMT` — any statement; `BLOCK` — block of statements
- `EXC` — exception type; `MSG` — string message; `VAR` — variable name
- `FUNC` — function name; `ARG` / `ARGS` — argument(s); `PRED` — boolean predicate
- `*` after a symbol means zero or more occurrences

---

## Law 1  ⟨add exception handling block⟩

**Root cause:** Unhandled Exception

```python
# BEFORE
STMT*
EXPR                        # raises EXC; no handler
STMT*
```

⟹

```python
# AFTER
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

## Law 2  ⟨modify exception handling logic⟩

**Root cause:** Incorrect Handling Action

```python
# BEFORE
if COND:
    VAR = EXPR_RISKY        # unguarded; raises EXC on failure; VAR left uninitialised
else:
    BLOCK_ALT
```

⟹

```python
# AFTER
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

## Law 3  ⟨add raise condition⟩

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

## Law 4  ⟨improve error message content⟩

**Root cause:** Improper Exception Message

```python
# BEFORE
raise EXC("... STALE_NAME ...")
```

⟹

```python
# AFTER
raise EXC("... CORRECT_NAME ...")
```

**provided**
- `(→)` `STALE_NAME` refers to a renamed or removed identifier
- `(→)` `CORRECT_NAME` is the current correct identifier
- `(←)` exception type and control flow are unchanged
- `(←)` every occurrence of `STALE_NAME` in exception messages across the function is updated

---

## Law 5  ⟨improve re-raising logic⟩

**Root cause:** Incorrect Re-raising of Exceptions

```python
# BEFORE
raise EXC(
    "PART_A"
    "PART_B"                # missing separator — Python silently concatenates
)
```

⟹

```python
# AFTER
raise EXC(
    "PART_A. PART_B"        # separator added; sentences correctly delimited
)
```

**provided**
- `(→)` adjacent string literals produce a grammatically incorrect or misleading message
- `(←)` exception type and raise site are unchanged; only message text is corrected

---

## Law 6  ⟨update exception type handling⟩

**Root cause:** API-Related Exception Handling Errors

```python
# BEFORE
raise EXC(MSG % ARGS)
```

⟹

```python
# AFTER
logger.warn(MSG % ARGS)
```

**provided**
- `(→)` the scenario that triggered `raise` became a valid use case after an API change
- `(→)` callers expect execution to continue, not abort
- `(←)` the warning message conveys the same diagnostic content as the original exception message

---

## Law 7  ⟨replace with appropriate exception type⟩

**Root cause:** Wrong Exception Type

```python
# BEFORE
try:
    SETUP_STMT*             # incomplete setup — ENV_VAR missing
    OPERATION
except Exception as e:
    self.fail_json(msg=MSG % e)
```

⟹

```python
# AFTER
try:
    SETUP_STMT*
    ENV_VAR = VALUE         # missing setup step added
    OPERATION
except Exception as e:
    self.fail_json(msg=MSG % e)
```

**provided**
- `(→)` `OPERATION` raised because `SETUP_STMT*` was incomplete
- `(→)` adding `ENV_VAR = VALUE` completes the setup and prevents the spurious exception
- `(←)` the `except` clause and handler are unchanged

---

## Law 8  ⟨remove unnecessary raise⟩

**Root cause:** Unexpected Raising

```python
# BEFORE
OBJ = CONSTRUCTOR(ARGS)
VAR = COLLECTION[OBJ.KEY]  # raises KeyError when OBJ.KEY is falsy
```

⟹

```python
# AFTER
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

## Law 9  ⟨replace with correct exception type⟩

**Root cause:** Wrong Raise Type

```python
# BEFORE
except EXC as e:
    self.fail(MSG_1.format(KEY, str(e)))
```

⟹

```python
# AFTER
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

## Law 10  ⟨add exception handling around imports⟩

**Root cause:** Import-Related Exception

```python
# BEFORE
try:
    import MODULE as ALIAS
except ImportError:
    ALIAS = None
```

⟹

```python
# AFTER
try:
    import MODULE as ALIAS
except:
    ALIAS = None            # analysis:ignore
```

**provided**
- `(→)` `MODULE` can raise exceptions other than `ImportError` at import time (e.g., `RuntimeError` from a broken native extension)
- `(→)` treating any import failure as "module unavailable" is correct for this call site
- `(←)` the fallback assignment `ALIAS = None` is unchanged

---

## Law 11  ⟨improve finally mechanism⟩

**Root cause:** Improper Finally Block Usage

```python
# BEFORE
try:
    INIT
    BODY
    return RESULT
except EXC as e:
    HANDLER
    return FALLBACK
finally:
    CLEANUP                 # runs even when INIT failed
```

⟹

```python
# AFTER
try:
    INIT
    BODY
    CLEANUP                 # runs only on the successful path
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

## Law 12  ⟨adapt exception handling to Python version⟩

**Root cause:** Python Version Compatibility Issue

```python
# BEFORE
def CALLER(ARGS):
    ...
    DIRECT_PATH_EXPR        # breaks test isolation across Python versions
    ...
```

⟹

```python
# AFTER
def CALLER(ARGS):
    ...
    HELPER()
    ...

def HELPER():               # type: () -> RETURN_TYPE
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
