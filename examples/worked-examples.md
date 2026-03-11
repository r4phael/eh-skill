# Worked Examples — Exception Handling Repair

These examples show the correct response format for each root cause type.
The key principle: **reproduce the fix from the diff faithfully** — do not substitute a stricter pattern.

---

## Example 1 — Unhandled Exception → Add exception handling block

**Root cause:** `asyncio.ensure_future()` raises `RuntimeError` when called after the event loop closes; no handler exists.

**Diff:**
```diff
 def emit(self, record):
-    asyncio.ensure_future(self._emit(record))
+    try:
+        asyncio.ensure_future(self._emit(record), loop=self._loop)
+    except RuntimeError:  # TODO: use a second loop
+        print(f"\nfailed to send traceback to loggly, please file an issue with the following traceback:\n"
+              f"{self.format(record)}")
```

**Correct response:**
- Root cause: **Unhandled Exception** — `asyncio.ensure_future()` can raise `RuntimeError` with no handler
- Repair pattern: Add exception handling block with `except RuntimeError`
- Reproduce the fix exactly — `except RuntimeError` with `print(...)` as shown

---

## Example 2 — Unhandled Exception → `except: pass` is sometimes the correct fix

**Root cause:** `parser.add_argument()` raises `ArgumentError` on duplicate arguments; no handler exists.

**Diff:**
```diff
-    parser.add_argument(field_name, **kwargs)
+    try:
+        parser.add_argument(field_name, **kwargs)
+    except ArgumentError:
+        pass
```

**Correct response:**
- Root cause: **Unhandled Exception** — `add_argument()` raises `ArgumentError` for duplicate fields
- Repair pattern: Add exception handling block wrapping the call
- Reproduce the fix exactly — `except ArgumentError: pass` is the intended fix; do NOT add logging or re-raise

---

## Example 3 — Incorrect Handling Action → Modify exception handling logic

**Root cause:** `inspect.getsource()` raises `EnvironmentError` when source is unavailable, but the call is outside a try/except block in a branch that assumes it will succeed.

**Diff:**
```diff
 def get_lines(self):
+    source = None
     if self.func:
-        source = inspect.getsource(self.func)
-    else:
+        try:
+            source = inspect.getsource(self.func)
+        except EnvironmentError:
+            pass
+
+    if source is None:
         try:
             from meta import asttools
             source = asttools.dump_python_source(self.ast)
```

**Correct response:**
- Root cause: **Incorrect Handling Action** — source retrieval was unguarded; failure left `source` uninitialized
- Repair pattern: Wrap the risky call, initialize `source = None` defensively, then check it
- Reproduce the fix exactly — `except EnvironmentError: pass` with the `source is None` guard is the intended pattern

---

## Example 4 — Unhandled Exception → `except Exception` is sometimes the correct fix

**Root cause:** `timezone.make_aware()` can raise pytz-specific DST errors; no handler exists.

**Diff:**
```diff
 if (field_timezone is not None) and not timezone.is_aware(value):
-    return timezone.make_aware(value, field_timezone)
+    try:
+        return timezone.make_aware(value, field_timezone)
+    except Exception:
+        self.fail('make_aware', timezone=field_timezone)
```

**Correct response:**
- Root cause: **Unhandled Exception** — `make_aware()` can raise DST errors with no handler
- Repair pattern: Add exception handling block with `except Exception` routing to `self.fail()`
- `except Exception` IS the correct fix here — do NOT replace with specific pytz types; the diff shows the intended pattern
