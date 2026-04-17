# Exception Handling Catalog — Full Reference

Empirically derived from open-source Python bug-fixing commits.
Each entry: description → symptoms → repair pattern → Python before/after example.

---

## Table of Contents
1. Unhandled Exception
2. Incorrect Handling Action
3. Missing Exception Raising Condition
4. Improper Exception Message
5. Incorrect Re-raising of Exceptions
6. API-Related Exception Handling Errors
7. Wrong Exception Type
8. Unexpected Raising
9. Wrong Raise Type
10. Import-Related Exception
11. Improper Finally Block Usage
12. Python Version Compatibility Issue

---

## 1. Unhandled Exception

**Description.** An exception is raised but not properly handled within the expected
execution scope. The exception propagates through the call stack until it reaches a
system boundary or terminates the program.

**Symptoms.**
- Abrupt program termination with full traceback exposed to the user
- Uncaught runtime failures (e.g., `KeyError`, `ValueError`, `AttributeError`)
- Incomplete execution of subsequent operations
- Inconsistent program state due to missing cleanup logic

**Designated Repair Pattern:** Add exception handling block

```python
# BEFORE — exception propagates uncaught
def load_config(path):
    with open(path) as f:
        return json.load(f)

result = load_config("config.json")
print(result["timeout"])

# AFTER — exception handling block added
def load_config(path):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        logger.error("Config file not found: %s", path)
        return {}
    except json.JSONDecodeError as e:
        logger.error("Invalid JSON in config: %s", e)
        return {}

result = load_config("config.json")
timeout = result.get("timeout", 30)
```

---

## 2. Incorrect Handling Action

**Description.** The logic inside an exception handler performs an inappropriate or
incomplete recovery action. Instead of resolving the exceptional condition, the handler
introduces inconsistent behavior or propagates incorrect results.

**Symptoms.**
- Incorrect return values after exception handling
- Inconsistent system state; execution continues in invalid state
- Misleading outputs that hide the original problem
- Unexpected continuation after failure

**Designated Repair Pattern:** Modify exception handling logic

```python
# BEFORE — handler returns wrong fallback, hiding the real problem
def get_user_age(data, user_id):
    try:
        return data[user_id]["age"]
    except KeyError:
        return 0  # silently returns 0, causing downstream logic errors

# AFTER — handler corrected to raise a meaningful error or use a safe default
def get_user_age(data, user_id):
    try:
        return data[user_id]["age"]
    except KeyError:
        raise ValueError(f"User '{user_id}' not found in dataset") from None
```

**Variant — swallowed exception in multi-attempt fallback:**
A common incorrect action is using `except EXC: pass` to move to a second attempt, then
returning an empty value when the second attempt also fails. This silently discards failures.

```python
# BEFORE — first failure swallowed with pass; total failure returns {} silently
def parse_data(source):
    try:
        return parse_format_a(source)
    except ParseError:
        pass                          # swallowed — no log, no re-raise

    try:
        return parse_format_b(source)
    except ParseError:
        return {}                     # silent empty return masks total failure

# AFTER — fallback nested inside except; total failure raises explicitly
def parse_data(source):
    try:
        return parse_format_a(source)
    except ParseError:
        try:
            return parse_format_b(source)
        except ParseError as e:
            raise ParseError(f"All parse attempts failed for {source!r}") from e
```

---

## 3. Missing Exception Raising Condition

**Description.** Exceptional conditions are detected but the program fails to raise an
exception. Invalid states or incorrect results propagate silently through the system.

**Symptoms.**
- Silent failures with no error signaling
- Delayed crashes in downstream components
- Inconsistent or incorrect outputs
- Difficult debugging due to absence of explicit error

**Designated Repair Pattern:** Add raise condition

```python
# BEFORE — invalid input accepted silently
def set_timeout(seconds):
    if seconds < 0:
        seconds = 0  # silently corrects, hiding the bug
    self.timeout = seconds

# AFTER — explicit raise condition added
def set_timeout(seconds):
    if seconds < 0:
        raise ValueError(
            f"Timeout must be non-negative, got {seconds!r}"
        )
    self.timeout = seconds
```

---

## 4. Improper Exception Message

**Description.** Exceptions are raised with unclear, incomplete, or misleading messages,
reducing the usefulness of the error information for debugging.

**Symptoms.**
- Confusing or unhelpful debugging sessions
- Incorrect interpretation of failure causes
- Insufficient diagnostic information in logs
- Difficulty identifying the underlying cause

**Designated Repair Pattern:** Improve error message content

```python
# BEFORE — vague message gives no context
def connect(host, port):
    if not isinstance(port, int):
        raise TypeError("Bad port")

# AFTER — message enriched with context for the developer
def connect(host, port):
    if not isinstance(port, int):
        raise TypeError(
            f"Port must be an integer, got {type(port).__name__!r}: {port!r}"
        )
```

---

## 5. Incorrect Re-raising of Exceptions

**Description.** An exception is caught and re-raised incorrectly, losing important
debugging information such as the original stack trace or failure context. This category
also covers `raise` statements structurally placed outside an `else` clause in an
if/elif chain, causing them to fire unconditionally instead of only on the unmatched path.

**Symptoms.**
- Incomplete or truncated stack traces
- Loss of contextual information about the original failure
- Reduced ability to diagnose root cause
- A `raise` that fires after every branch of an if/elif chain, not just the fallthrough path

**Designated Repair Pattern:** Improve re-raising logic

```python
# BEFORE — original cause is lost; stack trace replaced
def parse_record(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError("Failed to parse record")  # loses original traceback

# AFTER — original exception preserved with `raise ... from`
def parse_record(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"Failed to parse record: {raw[:50]!r}"
        ) from e  # preserves full chain
```

**Variant — structural placement: raise outside else clause fires unconditionally:**
When branches in an if/elif chain do not all `return`, a `raise` placed after the chain
(without an `else`) executes after every branch, not only when no branch matched.

```python
# BEFORE — raise fires after every branch because there is no else
def resolve_mode(value, mode):
    if mode == "fast":
        result = fast_path(value)
    elif mode == "safe":
        result = safe_path(value)
    raise KeyError(mode)          

# AFTER — raise moved into else clause; fires only when no branch matched
def resolve_mode(value, mode):
    if mode == "fast":
        result = fast_path(value)
    elif mode == "safe":
        result = safe_path(value)
    else:
        raise KeyError(mode)      
    return result
```

---

## 6. API-Related Exception Handling Errors

**Description.** Changes or misuse of external APIs alter the expected exception behavior,
leading to incorrect handling or unexpected runtime failures.

**Symptoms.**
- Build or test failures after upgrading a dependency
- Runtime crashes after API changes
- CI pipeline failures
- Unexpected exception types propagating

**Designated Repair Pattern:** Update exception type handling

```python
# BEFORE — handler catches old exception type from requests < 2.x
import requests

def fetch(url):
    try:
        return requests.get(url)
    except requests.exceptions.RequestException:
        pass  # too broad, misses new exception hierarchy

# AFTER — handler updated to match current API contract
import requests
from requests.exceptions import ConnectionError, Timeout

def fetch(url, timeout=10):
    try:
        return requests.get(url, timeout=timeout)
    except Timeout:
        logger.warning("Request timed out: %s", url)
        return None
    except ConnectionError as e:
        logger.error("Connection failed: %s", e)
        return None
```

---

## 7. Wrong Exception Type

**Description.** An exception is raised or caught using an inappropriate type that does
not accurately represent the underlying failure.

**Symptoms.**
- Exception not caught by the intended handler
- Unexpected program termination
- Incorrect recovery logic triggered

**Designated Repair Pattern:** Replace with appropriate exception type

```python
# BEFORE — raises generic Exception; specific handlers won't catch it
def divide(a, b):
    if b == 0:
        raise Exception("Cannot divide by zero")

# AFTER — correct semantic exception type used
def divide(a, b):
    if b == 0:
        raise ZeroDivisionError(
            f"Cannot divide {a!r} by zero"
        )
```

---

## 8. Unexpected Raising

**Description.** Exceptions are raised unnecessarily or at unintended locations,
interrupting valid execution paths.

**Symptoms.**
- Premature termination of valid functionality
- Partial or incomplete feature execution
- Unexpected runtime interruptions for normal inputs

**Designated Repair Pattern:** Remove unnecessary raise statement

```python
# BEFORE — raises on a valid edge case that should be handled normally
def get_items(collection, limit=None):
    if limit is None:
        raise ValueError("Limit must be provided")  # None is a valid "no limit"
    return collection[:limit]

# AFTER — unnecessary raise removed; edge case handled gracefully
def get_items(collection, limit=None):
    if limit is None:
        return list(collection)
    return collection[:limit]
```

---

## 9. Wrong Raise Type

**Description.** An exception is raised using a type that does not accurately represent
the failure scenario or violates the expected exception hierarchy.

**Symptoms.**
- Confusing error semantics for callers
- Incorrect recovery logic applied by handlers
- Failure misclassification during debugging

**Designated Repair Pattern:** Replace with correct exception type

```python
# BEFORE — RuntimeError used for what is clearly a type contract violation
def process(data):
    if not isinstance(data, dict):
        raise RuntimeError("Expected a dict")

# AFTER — correct exception type reflects the actual contract
def process(data):
    if not isinstance(data, dict):
        raise TypeError(
            f"Expected dict, got {type(data).__name__!r}"
        )
```

---

## 10. Import-Related Exception

**Description.** Failures during module import or dependency loading are not properly
handled, leading to unstable initialization behavior.

**Symptoms.**
- Application crashes at startup with `ImportError` or `ModuleNotFoundError`
- Missing module errors in different environments
- CI failures due to optional dependency absence

**Designated Repair Pattern:** Add exception handling around imports

```python
# BEFORE — hard import fails if optional dependency is absent
import ujson as json

def serialize(obj):
    return json.dumps(obj)

# AFTER — graceful fallback with exception handling around import
try:
    import ujson as json
except ImportError:
    import json
    logger.debug("ujson not available, falling back to stdlib json")

def serialize(obj):
    return json.dumps(obj)
```

---

## 11. Improper Finally Block Usage

**Description.** Cleanup operations are incorrectly implemented or omitted in `finally`
blocks, leading to resource management issues.

**Symptoms.**
- Resource leaks (unclosed files, open connections, unreleased locks)
- Inconsistent cleanup after exceptions
- Unstable system behavior post-exception

**Designated Repair Pattern:** Improve finally mechanism

```python
# BEFORE — connection may leak if an exception occurs before close()
def run_query(query):
    conn = db.connect()
    result = conn.execute(query)  # if this raises, conn is never closed
    conn.close()
    return result

# AFTER — finally block guarantees cleanup
def run_query(query):
    conn = db.connect()
    try:
        return conn.execute(query)
    finally:
        conn.close()  # always runs, even if execute() raises

# PREFERRED — use context manager when available
def run_query(query):
    with db.connect() as conn:
        return conn.execute(query)
```

---

## 12. Python Version Compatibility Issue

**Description.** Exception handling constructs behave differently across Python versions,
causing compatibility problems.

**Symptoms.**
- Runtime errors after Python version upgrade
- Inconsistent behavior across environments (e.g., CI vs local)
- Dependency compatibility failures tied to Python version

**Designated Repair Pattern:** Adapt exception handling to Python version

```python
# BEFORE — uses syntax only valid in Python 2 / early Python 3
try:
    risky_operation()
except (TypeError, ValueError), e:  # SyntaxError in Python 3
    handle(e)

# AFTER — compatible syntax for Python 3
try:
    risky_operation()
except (TypeError, ValueError) as e:
    handle(e)

# Example: version-conditional handling for stdlib changes
import sys

try:
    risky_operation()
except Exception as e:
    if sys.version_info >= (3, 11):
        # ExceptionGroup handling available in 3.11+
        notes = getattr(e, '__notes__', [])
    else:
        notes = []
    handle(e, notes)
```