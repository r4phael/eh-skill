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

## Example 2 — Incorrect Handling Action → Modify exception handling logic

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

## Example 3 — Missing Exception Raising Condition → Add raise condition

**Root cause:** `register_assert_rewrite()` accepts `*names` as module names but never validates them; non-string values are silently accepted and cause obscure failures downstream.

**Diff:**
```diff
 def register_assert_rewrite(*names):
     """Register one or more module names to be rewritten on import."""
+    for name in names:
+        if not isinstance(name, str):
+            msg = 'expected module names as *args, got {0} instead'
+            raise TypeError(msg.format(repr(names)))
     for hook in sys.meta_path:
```

**Correct response:**
- Root cause: **Missing Exception Raising Condition** — invalid (non-string) module names were accepted silently
- Repair pattern: Add raise condition — guard at function entry with `raise TypeError` on bad input
- Reproduce the fix exactly — `raise TypeError(msg.format(repr(names)))` is the intended pattern; do NOT add logging or fallback behaviour

---

## Example 4 — Improper Exception Message → Improve error message content

**Root cause:** Three `MisconfigurationException` messages in `check_model_configuration()` reference `training_dataloader()` but the actual method was renamed to `train_dataloader()`, giving developers incorrect guidance on how to fix the error.

**Diff:**
```diff
         if not self.is_overridden('training_step', model):
             raise MisconfigurationException(
                 'No `training_step()` method defined. Lightning `Trainer` expects as minimum a'
-                ' `training_step()`, `training_dataloader()` and `configure_optimizers()` to be defined.')
+                ' `training_step()`, `train_dataloader()` and `configure_optimizers()` to be defined.')

         if not self.is_overridden('train_dataloader', model):
             raise MisconfigurationException(
                 'No `train_dataloader()` method defined. Lightning `Trainer` expects as minimum a'
-                ' `training_step()`, `training_dataloader()` and `configure_optimizers()` to be defined.')
+                ' `training_step()`, `train_dataloader()` and `configure_optimizers()` to be defined.')
```

**Correct response:**
- Root cause: **Improper Exception Message** — method name `training_dataloader` in error messages was stale after a rename
- Repair pattern: Improve error message content — update all three messages to reference the correct method name `train_dataloader`
- Reproduce the fix exactly — apply the rename consistently across every affected message; do NOT change exception types or control flow

---

## Example 5 — Incorrect Re-raising of Exceptions → Improve re-raising logic

**Root cause:** In `get_create_issue_config()`, two adjacent string literals are used inside `raise IntegrationError(...)` without a separator. Python silently concatenates them, producing `"...from JiraEnsure that..."` — the re-raised exception carries a garbled, misleading message.

**Diff:**
```diff
             raise IntegrationError(
-                "Could not fetch project list from Jira"
-                "Ensure that jira is available and your account is still active."
+                "Could not fetch project list from Jira. Ensure that Jira is"
+                " available and your account is still active."
             )
```

**Correct response:**
- Root cause: **Incorrect Re-raising of Exceptions** — adjacent string literals lacked a separator, producing a garbled exception message
- Repair pattern: Improve re-raising logic — add period and correct spacing between sentences in the raised exception
- Reproduce the fix exactly — the fix is purely in the message text; do NOT add `from e` chaining or change the exception type

---

## Example 6 — API-Related Exception Handling Errors → Update exception type handling

**Root cause:** `check_rev_options()` raises `InstallationError` when a git ref is not found as a tag or branch. This was valid for tag/branch-only installs but breaks commit-specific editable installs, which became a supported use case after an API change.

**Diff:**
```diff
             else:
-                raise InstallationError("Could not find a tag or branch '%s' in repository %s"
-                                        % (rev, display_path(dest)))
+                logger.warn("Could not find a tag or branch '%s', assuming commit." % rev)
```

**Correct response:**
- Root cause: **API-Related Exception Handling Errors** — raising `InstallationError` broke a newly valid use case (commit-specific editable install)
- Repair pattern: Update exception type handling — replace the raise with a warning log so execution continues
- Reproduce the fix exactly — `logger.warn(...)` is the intended fix; do NOT preserve the raise in any form

---

## Example 7 — Wrong Exception Type → Replace with appropriate exception type

**Root cause:** `_check_locale()` sets `LANG` and `LC_CTYPE` but omits `LC_MESSAGES`. The broad `except Exception` handler silently swallows the resulting locale error, hiding the incomplete setup. The fix completes the locale configuration so the exception is no longer incorrectly triggered.

**Diff:**
```diff
             locale.setlocale(locale.LC_ALL, 'C')
             os.environ['LANG']     = 'C'
             os.environ['LC_CTYPE'] = 'C'
+            os.environ['LC_MESSAGES'] = 'C'
         except Exception, e:
             self.fail_json(msg="An unknown error was encountered while attempting to validate the locale: %s" % e)
```

**Correct response:**
- Root cause: **Wrong Exception Type** — the handler caught `Exception` broadly, masking a locale setup gap (`LC_MESSAGES` not set)
- Repair pattern: Replace with appropriate exception type — fix the root condition (add missing env var) so the handler no longer swallows a legitimate setup error
- Reproduce the fix exactly — add `os.environ['LC_MESSAGES'] = 'C'` inside the try block; do NOT change the except clause or handler logic

---

## Example 8 — Unexpected Raising → Remove unnecessary raise

**Root cause:** `load()` calls `coins_map_df.loc[coingecko.symbol]` immediately after constructing `Coin`. When `coingecko.symbol` is empty or `None`, this raises a `KeyError` — an unintended exception for a valid "coin not found" scenario that callers expect to be handled gracefully.

**Diff:**
```diff
     if source == "cg":
         coingecko = pycoingecko_model.Coin(coin.lower(), True)
+
+        if not coingecko.symbol:
+            return None, None, None, None, None, None
+
         coin_map_df = coins_map_df.loc[coingecko.symbol]
```

**Correct response:**
- Root cause: **Unexpected Raising** — missing guard caused an unintended `KeyError` for a normal "not found" result
- Repair pattern: Remove unnecessary raise — add early-return guard before the lookup to prevent the exception
- Reproduce the fix exactly — `return None, None, None, None, None, None` is the intended fix; do NOT add a try/except around the `loc` call

---

## Example 9 — Wrong Raise Type → Replace with correct exception type

**Root cause:** `_register()` calls `self.fail(...)` when a one-time provider registration fails. `fail()` raises a fatal exception, but registration failure is non-blocking — callers should receive a warning and continue.

**Diff:**
```diff
         except Exception as exc:
-            self.fail("One-time registration of {0} failed - {1}".format(key, str(exc)))
+            self.log("One-time registration of {0} failed - {1}".format(key, str(exc)))
+            self.log("You might need to register {0} using an admin account".format(key))
+            self.log(("To register a provider using the Python CLI: "
+                      "https://docs.microsoft.com/azure/azure-resource-manager/"
+                      "resource-manager-common-deployment-errors#noregisteredproviderfound"))
```

**Correct response:**
- Root cause: **Wrong Raise Type** — `self.fail()` raised a fatal exception where a non-fatal warning log was appropriate
- Repair pattern: Replace with correct exception type — swap `self.fail(...)` for `self.log(...)` calls so the process continues
- Reproduce the fix exactly — three `self.log(...)` calls including the docs link are the intended fix; do NOT keep `self.fail()`

---

## Example 10 — Import-Related Exception → Add exception handling around imports

**Root cause:** Spyder imports `pandas` at module load time with `except ImportError`. When pandas raises a non-`ImportError` during import (e.g., a `RuntimeError` from a broken native extension), the exception propagates uncaught and crashes the application at startup.

**Diff:**
```diff
 try:
     import pandas as pd
-except ImportError:
-    pd = None
+except:
+    pd = None            #analysis:ignore
```

**Correct response:**
- Root cause: **Import-Related Exception** — `except ImportError` was too narrow; non-`ImportError` failures during pandas import caused a startup crash
- Repair pattern: Add exception handling around imports — broaden the except clause to `except:` to catch all import-time failures
- Reproduce the fix exactly — bare `except:` with `pd = None` is the intended fix; do NOT add logging or re-raise

---

## Example 11 — Improper Finally Block Usage → Improve finally mechanism

**Root cause:** `gpus_available()` calls `nvmlShutdown()` in a `finally` block. On macOS, NVML may not have been successfully initialized, so `nvmlShutdown()` raises `NVMLError_Uninitialized` from the `finally` block — suppressing the original exception and corrupting the return path.

**Diff:**
```diff
             # ...GPU metrics collection...
+        nvmlShutdown()
         return dict(sorted(gpus.items(), key=lambda x: x[1], reverse=True))
     except Exception as e:
         logger.debug(f'Failed to get gpu info due to {e}')
         return {}
-    finally:
-        nvmlShutdown()
```

**Correct response:**
- Root cause: **Improper Finally Block Usage** — `nvmlShutdown()` in `finally` ran even when NVML was never initialized, masking the real exception
- Repair pattern: Improve finally mechanism — move `nvmlShutdown()` to the end of the try block so it only runs on the successful path
- Reproduce the fix exactly — `nvmlShutdown()` before `return` in the try block, with `finally` removed, is the intended fix

---

## Example 12 — Python Version Compatibility Issue → Adapt exception handling to Python version

**Root cause:** `ansible_environment()` sets `PYTHONPATH=os.path.dirname(ANSIBLE_LIB_ROOT)` directly. When running from an installed (non-source) layout, this path includes unrelated packages, causing test isolation failures across Python versions. The fix introduces a helper that uses `try/except AttributeError` to cache a temporary isolated path in a way compatible across Python 2 and 3.

**Diff:**
```diff
-        PYTHONPATH=os.path.dirname(ANSIBLE_LIB_ROOT),
+        PYTHONPATH=get_ansible_python_path(),

+def get_ansible_python_path():  # type: () -> str
+    if ANSIBLE_SOURCE_ROOT:
+        return os.path.dirname(ANSIBLE_LIB_ROOT)
+
+    try:
+        return get_ansible_python_path.python_path
+    except AttributeError:
+        pass
+
+    python_path = create_temp_dir(prefix='ansible-test-')
+    get_ansible_python_path.python_path = python_path
+    os.symlink(ANSIBLE_LIB_ROOT, os.path.join(python_path, 'ansible'))
+    return python_path
```

**Correct response:**
- Root cause: **Python Version Compatibility Issue** — direct `PYTHONPATH` setup broke test isolation for installed (non-source) layouts across Python versions
- Repair pattern: Adapt exception handling to Python version — introduce a helper using `try/except AttributeError` to lazily cache an isolated path, compatible with both Python 2 and 3
- Reproduce the fix exactly — the `try/except AttributeError` caching idiom on the function object is the intended pattern; do NOT replace with `functools.lru_cache` or module-level variables
