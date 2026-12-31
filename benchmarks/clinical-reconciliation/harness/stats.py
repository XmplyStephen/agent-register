"""Statistical significance tests (bootstrap 95% CIs, paired McNemar's test, Holm-Bonferroni)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple


@dataclass(frozen=True)
class MetricCI:
    mean: float
    ci_low: float
    ci_high: float
    n: int


def bootstrap_ci(
    values: Sequence[float],
    *,
    n_resamples: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> MetricCI:
    """Compute percentile bootstrap confidence interval with fixed RNG seed."""
    n = len(values)
    if n == 0:
        return MetricCI(mean=0.0, ci_low=0.0, ci_high=0.0, n=0)

    mean_val = sum(values) / float(n)
    if n == 1:
        return MetricCI(mean=mean_val, ci_low=mean_val, ci_high=mean_val, n=1)

    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(n_resamples):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / float(n))
    means.sort()
    lo_idx = max(0, int((alpha / 2.0) * n_resamples))
    hi_idx = min(n_resamples - 1, int((1.0 - alpha / 2.0) * n_resamples))
    return MetricCI(
        mean=round(mean_val, 4),
        ci_low=round(means[lo_idx], 4),
        ci_high=round(means[hi_idx], 4),
        n=n,
    )


def exact_mcnemar_pvalue(pairs: Sequence[Tuple[int, int]]) -> float:
    """Two-sided exact binomial McNemar's test over paired binary outcomes (baseline, treatment)."""
    b = sum(1 for x, y in pairs if x == 1 and y == 0)
    c = sum(1 for x, y in pairs if x == 0 and y == 1)
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    # Exact two-sided binomial p-value under p=0.5
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / float(2**n)
    return min(1.0, round(2.0 * tail, 6))


def holm_bonferroni(pvalues: Dict[str, float]) -> Dict[str, float]:
    """Holm-Bonferroni step-down adjusted p-values for multiple comparisons."""
    m = len(pvalues)
    if m == 0:
        return {}
    ordered = sorted(pvalues.items(), key=lambda kv: kv[1])
    adjusted: Dict[str, float] = {}
    running_max = 0.0
    for idx, (label, p) in enumerate(ordered):
        adj = min(1.0, p * (m - idx))
        running_max = max(running_max, adj)
        adjusted[label] = round(running_max, 6)
    return adjusted
