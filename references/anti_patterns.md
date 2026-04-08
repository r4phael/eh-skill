# Exception Handling Anti-Patterns — Reference

A catalog of common Python exception handling anti-patterns used to assess the quality
of code fixes. When reviewing a fix, check whether the proposed code introduces or
preserves any of these patterns, even if it resolves the original bug.

---

## 1. Too Broad Raising

**Description.** Raising an exception type that is too general (e.g., `Exception`,
`BaseException`) instead of a more specific type. This hides the true nature of the
failure and makes callers unable to distinguish between different error conditions.

**Symptoms.**
- `raise Exception(...)` used where a domain-specific type would be more informative
- Callers must catch a broad exception and inspect the message string to distinguish cases
- Debugging is harder because the exception type carries no semantic meaning

```python
# Anti-pattern
def parse_config(data):
    if "host" not in data:
        raise Exception("Missing host")          # too broad

# Better
def parse_config(data):
    if "host" not in data:
        raise ValueError("Missing required key: 'host'")   # specific
```

---

## 2. Too Broad Except

**Description.** Catching an exception type that is too general, such as `Exception`
or `BaseException`, when only a narrow subset of exceptions is expected. This can mask
unrelated bugs and swallow programmer errors.

**Symptoms.**
- `except Exception:` or `except BaseException:` used in place of a specific type
- Unexpected exceptions (e.g., `TypeError` from a bug) are silently caught
- The handler applies logic that is only valid for one specific failure mode

```python
# Anti-pattern
try:
    result = int(user_input)
except Exception:        # catches everything, including MemoryError, etc.
    result = 0

# Better
try:
    result = int(user_input)
except ValueError:
    result = 0
```

---

## 3. Swallowing Exceptions

**Description.** Catching an exception and doing nothing (or only logging insufficient
information), allowing execution to continue silently in an unexpected state. The
classic form is `try-except-pass`.

**Symptoms.**
- `except ...: pass` with no logging, re-raise, or recovery action
- Errors logged at `DEBUG` level while the caller assumes success
- Downstream failures that are hard to trace back to the original cause

```python
# Anti-pattern
try:
    connect(host)
except ConnectionError:
    pass                  # caller never knows the connection failed

# Better
try:
    connect(host)
except ConnectionError as e:
    logger.warning("Connection failed: %s", e)
    raise
```

---

## 4. Nested Try-Except Blocks

**Description.** Using three or more levels of nested `try-except` blocks, producing
complex and hard-to-follow exception handling logic. Deep nesting is a strong signal
that the code should be refactored into smaller functions.

**Symptoms.**
- Three or more `try` blocks nested inside each other
- Control flow is difficult to trace; it is unclear which handler catches which exception
- Error recovery logic is tangled with business logic

```python
# Anti-pattern
try:
    try:
        try:
            result = fetch(url)
        except TimeoutError:
            result = fetch(fallback_url)
    except ConnectionError:
        result = cached_result()
except Exception:
    result = default_value

# Better — extract into named helpers
result = fetch_with_fallback(url, fallback_url, cached_result, default_value)
```

---

## 5. Bare Raise

**Description.** A `raise` statement with no exception argument outside of an `except`
block. Outside an active exception context this always raises `RuntimeError`; inside it
re-raises the current exception. Using a bare `raise` outside an `except` block is
almost always a bug.

**Symptoms.**
- `raise` appears in code paths that are not `except` blocks
- Running the code outside an exception context raises `RuntimeError: No active exception to re-raise`

```python
# Anti-pattern
def validate(value):
    if value < 0:
        raise            # bare raise outside except — always wrong here

# Better
def validate(value):
    if value < 0:
        raise ValueError(f"Value must be non-negative, got {value}")
```

---

## 6. Bare Except Catch Block

**Description.** An `except` clause with no exception type specified (`except:`). This
catches *every* exception including `SystemExit`, `KeyboardInterrupt`, and
`GeneratorExit`, which are not meant to be caught by normal application code.

**Symptoms.**
- `except:` with no type listed
- `Ctrl-C` does not interrupt the program; `sys.exit()` does not terminate it
- Linters report `E722` (bare except)

```python
# Anti-pattern
try:
    risky_call()
except:                  # catches KeyboardInterrupt, SystemExit, etc.
    log("Something went wrong")

# Better
try:
    risky_call()
except Exception:        # at minimum; prefer even more specific types
    log("Something went wrong")
```

---

## 7. Bare Raise Inside Finally

**Description.** A `raise` statement (with or without an exception argument) placed
directly inside a `finally` block. When the `finally` block raises, Python discards any
exception that was propagating from the `try` or `except` block, making the original
cause invisible.

**Symptoms.**
- Original exceptions are silently replaced by the exception raised in `finally`
- Hard-to-reproduce bugs where the visible traceback has nothing to do with the real failure
- `finally` block contains conditional or unconditional `raise`

```python
# Anti-pattern
try:
    process()
finally:
    if error_flag:
        raise RuntimeError("cleanup failed")   # discards original exception

# Better — log and let the original propagate, or use contextlib.ExitStack
try:
    process()
finally:
    if error_flag:
        logger.error("Cleanup encountered an error; original exception propagates")
```

---

## 8. Try and Return

**Description.** A `try` block whose *sole* purpose is to `return` a value, with no
exception handling logic. If no exception can realistically be raised, the `try` is
unnecessary boilerplate. If an exception could be raised, the handler is missing.

**Symptoms.**
- `try: return expr` followed by `except: ...` where the `except` block returns a
  default or `None`
- The `try` block contains only a return statement and no logic that could fail in
  meaningful ways
- Using `try/except` as a substitute for an `if` check (LBYL vs EAFP when EAFP is
  not justified)

```python
# Anti-pattern
def get_value(d, key):
    try:
        return d[key]    # try used purely to return; silently returns None on miss
    except KeyError:
        return None

# Better (when None on miss is the intent)
def get_value(d, key):
    return d.get(key)    # idiomatic; no exception needed
```

---

## Grading Notes

When evaluating a code fix for anti-patterns:

1. **Check the fix diff only** — do not penalise pre-existing anti-patterns in
   unchanged surrounding code unless the fix was supposed to address them.
2. **Severity matters** — a bare `except:` that catches `KeyboardInterrupt` is more
   severe than a slightly too-broad `except Exception`.
3. **New introductions are worse than preserved ones** — a fix that *adds* a
   `try-except-pass` is more problematic than one that leaves an existing one alone.
4. **Context can justify patterns** — e.g., `except Exception` is acceptable at a
   top-level error boundary; judge whether the context makes it reasonable.