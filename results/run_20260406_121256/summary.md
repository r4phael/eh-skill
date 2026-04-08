# Evaluation Summary

## Overall

| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause identification | 61.4% | 31.8% | +29.6% |
| Fix pattern accuracy | 63.6% | 25.0% | +38.6% |
| Fix semantic correctness | 40.9% | 13.6% | +27.3% |
| Anti-pattern rate _(lower is better)_ | 22.7% | 34.1% | -11.4% |

N (per config): 44

## By Root Cause

### Incorrect Re-raising of Exceptions 
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 75.0% (4) | 25.0% (4) | +50.0% |
| Fix pattern | 75.0% (4) | 25.0% (4) | +50.0% |
| Fix semantic | 25.0% (4) | 50.0% (4) | -25.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (4) | 0.0% (4) | +0.0% |

### Improper Exception Message
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 40.0% (5) | 20.0% (5) | +20.0% |
| Fix pattern | 60.0% (5) | 20.0% (5) | +40.0% |
| Fix semantic | 20.0% (5) | 20.0% (5) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 20.0% (5) | 40.0% (5) | -20.0% |

### Missing Exception Raising Condition
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 60.0% (5) | 20.0% (5) | +40.0% |
| Fix pattern | 60.0% (5) | 20.0% (5) | +40.0% |
| Fix semantic | 40.0% (5) | 0.0% (5) | +40.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (5) | 20.0% (5) | -20.0% |

### Improper Finally Block Usage
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 100.0% (2) | 100.0% (2) | +0.0% |
| Fix pattern | 100.0% (2) | 50.0% (2) | +50.0% |
| Fix semantic | 100.0% (2) | 50.0% (2) | +50.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (2) | 50.0% (2) | -50.0% |

### Wrong Exception Type
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 33.3% (3) | 0.0% (3) | +33.3% |
| Fix pattern | 33.3% (3) | 0.0% (3) | +33.3% |
| Fix semantic | 33.3% (3) | 0.0% (3) | +33.3% |
| Anti-pattern rate _(lower is better)_ | 33.3% (3) | 33.3% (3) | +0.0% |

### Unhandled Exception
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 80.0% (5) | 60.0% (5) | +20.0% |
| Fix pattern | 60.0% (5) | 40.0% (5) | +20.0% |
| Fix semantic | 40.0% (5) | 20.0% (5) | +20.0% |
| Anti-pattern rate _(lower is better)_ | 40.0% (5) | 40.0% (5) | +0.0% |

### Unexpected Raising
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 33.3% (3) | 33.3% (3) | +0.0% |
| Fix pattern | 33.3% (3) | 33.3% (3) | +0.0% |
| Fix semantic | 0.0% (3) | 0.0% (3) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (3) | 33.3% (3) | -33.3% |

### Python Version Compatibility Issue 
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 50.0% (2) | 50.0% (2) | +0.0% |
| Fix pattern | 100.0% (2) | 0.0% (2) | +100.0% |
| Fix semantic | 50.0% (2) | 0.0% (2) | +50.0% |
| Anti-pattern rate _(lower is better)_ | 50.0% (2) | 0.0% (2) | +50.0% |

### Import-Related Exception
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 33.3% (3) | 33.3% (3) | +0.0% |
| Fix pattern | 0.0% (3) | 0.0% (3) | +0.0% |
| Fix semantic | 0.0% (3) | 0.0% (3) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 66.7% (3) | 100.0% (3) | -33.3% |

### Incorrect Handling Action
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 100.0% (5) | 20.0% (5) | +80.0% |
| Fix pattern | 100.0% (5) | 20.0% (5) | +80.0% |
| Fix semantic | 60.0% (5) | 0.0% (5) | +60.0% |
| Anti-pattern rate _(lower is better)_ | 40.0% (5) | 40.0% (5) | +0.0% |

### API-Related Exception Handling Errors 
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 50.0% (2) | 50.0% (2) | +0.0% |
| Fix pattern | 50.0% (2) | 50.0% (2) | +0.0% |
| Fix semantic | 50.0% (2) | 50.0% (2) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 50.0% (2) | 50.0% (2) | +0.0% |

### Wrong Raise Type
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 60.0% (5) | 20.0% (5) | +40.0% |
| Fix pattern | 80.0% (5) | 40.0% (5) | +40.0% |
| Fix semantic | 80.0% (5) | 0.0% (5) | +80.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (5) | 20.0% (5) | -20.0% |
