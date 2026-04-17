# Evaluation Summary

## Overall

| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause identification | 52.1% | 47.9% | +4.2% |
| Fix pattern accuracy | 39.6% | 35.4% | +4.2% |
| Fix semantic correctness | 29.2% | 27.1% | +2.1% |
| Anti-pattern rate _(lower is better)_ | 33.3% | 31.2% | +2.1% |

N (per config): 48

## By Root Cause

### Incorrect Re-raising of Exceptions 
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 40.0% (5) | 60.0% (5) | -20.0% |
| Fix pattern | 20.0% (5) | 40.0% (5) | -20.0% |
| Fix semantic | 20.0% (5) | 60.0% (5) | -40.0% |
| Anti-pattern rate _(lower is better)_ | 20.0% (5) | 20.0% (5) | +0.0% |

### Unhandled Exception
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 60.0% (5) | 40.0% (5) | +20.0% |
| Fix pattern | 60.0% (5) | 40.0% (5) | +20.0% |
| Fix semantic | 40.0% (5) | 20.0% (5) | +20.0% |
| Anti-pattern rate _(lower is better)_ | 40.0% (5) | 60.0% (5) | -20.0% |

### Unexpected Raising
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 50.0% (4) | 75.0% (4) | -25.0% |
| Fix pattern | 50.0% (4) | 50.0% (4) | +0.0% |
| Fix semantic | 25.0% (4) | 25.0% (4) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 50.0% (4) | 25.0% (4) | +25.0% |

### API-Related Exception Handling Errors 
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 66.7% (3) | 33.3% (3) | +33.4% |
| Fix pattern | 33.3% (3) | 33.3% (3) | +0.0% |
| Fix semantic | 33.3% (3) | 33.3% (3) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 66.7% (3) | 33.3% (3) | +33.4% |

### Python Version Compatibility Issue 
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 50.0% (2) | 0.0% (2) | +50.0% |
| Fix pattern | 50.0% (2) | 0.0% (2) | +50.0% |
| Fix semantic | 50.0% (2) | 0.0% (2) | +50.0% |
| Anti-pattern rate _(lower is better)_ | 50.0% (2) | 50.0% (2) | +0.0% |

### Import-Related Exception
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 66.7% (3) | 33.3% (3) | +33.4% |
| Fix pattern | 33.3% (3) | 0.0% (3) | +33.3% |
| Fix semantic | 33.3% (3) | 0.0% (3) | +33.3% |
| Anti-pattern rate _(lower is better)_ | 100.0% (3) | 66.7% (3) | +33.3% |

### Improper Finally Block Usage
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 100.0% (1) | 100.0% (1) | +0.0% |
| Fix pattern | 0.0% (1) | 0.0% (1) | +0.0% |
| Fix semantic | 0.0% (1) | 0.0% (1) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (1) | 0.0% (1) | +0.0% |

### Wrong Raise Type
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 20.0% (5) | 20.0% (5) | +0.0% |
| Fix pattern | 20.0% (5) | 0.0% (5) | +20.0% |
| Fix semantic | 0.0% (5) | 0.0% (5) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (5) | 60.0% (5) | -60.0% |

### Incorrect Handling Action
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 60.0% (5) | 40.0% (5) | +20.0% |
| Fix pattern | 40.0% (5) | 40.0% (5) | +0.0% |
| Fix semantic | 20.0% (5) | 20.0% (5) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 40.0% (5) | 40.0% (5) | +0.0% |

### Improper Exception Message
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 60.0% (5) | 60.0% (5) | +0.0% |
| Fix pattern | 60.0% (5) | 60.0% (5) | +0.0% |
| Fix semantic | 40.0% (5) | 60.0% (5) | -20.0% |
| Anti-pattern rate _(lower is better)_ | 0.0% (5) | 0.0% (5) | +0.0% |

### Missing Exception Raising Condition
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 40.0% (5) | 80.0% (5) | -40.0% |
| Fix pattern | 20.0% (5) | 60.0% (5) | -40.0% |
| Fix semantic | 20.0% (5) | 20.0% (5) | +0.0% |
| Anti-pattern rate _(lower is better)_ | 20.0% (5) | 0.0% (5) | +20.0% |

### Wrong Exception Type
| Metric | with_skill | without_skill | Δ |
|---|---|---|---|
| Root cause id | 60.0% (5) | 40.0% (5) | +20.0% |
| Fix pattern | 60.0% (5) | 40.0% (5) | +20.0% |
| Fix semantic | 60.0% (5) | 40.0% (5) | +20.0% |
| Anti-pattern rate _(lower is better)_ | 40.0% (5) | 20.0% (5) | +20.0% |
