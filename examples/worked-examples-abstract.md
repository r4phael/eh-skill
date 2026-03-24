# Worked Examples — Exception Handling Repair (Abstract)

These examples show the abstract repair pattern for each root cause type, with concrete names replaced by meta-variables.
Meta-variable legend: `<method>` = any method name, `<arg>` = any argument, `<ExcType>` = any exception class, `<risky_call>` = the call that raises, `<action>` = what the handler does.

---

## Example 1 — Unhandled Exception → Add exception handling block

**Root cause:** `<risky_call>()` can raise `<ExcType>` under a specific runtime condition; no handler exists.

**Diff:**
```diff
 def <method>(self, <arg>):
-    <risky_call>(<inner_call>(<arg>))
+    try:
+        <risky_call>(<inner_call>(<arg>), <extra_kwarg>)
+    except <ExcType>:
+        <fallback_action>(<arg>)
```

**Correct response:**
- Root cause: **Unhandled Exception** — `<risky_call>()` can raise `<ExcType>` with no handler
- Repair pattern: Add exception handling block with `except <ExcType>`
- Reproduce the fix exactly — `except <ExcType>` with `<fallback_action>` as shown; do NOT substitute a stricter or broader exception type