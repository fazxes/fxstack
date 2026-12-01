"""The numbers profile computes, so nobody computes them by hand.

Percentiles use the nearest rank: the q-th percentile of n sorted samples is sample ceil(q * n). Their 95%
intervals are distribution-free (Hahn & Meeker, Statistical Intervals, 1991, section 5.2): the number of samples
below the true percentile is Binomial(n, q), so an interval between two order statistics needs no assumption
about the shape of the data. In the tail of a small sample that interval can't exist, and then the percentile
is refused rather than guessed.
"""

from __future__ import annotations

import math
import random
import statistics

ALPHA = 0.05


def percentile(samples: list, q: float) -> float:
    ordered = sorted(samples)
    rank = max(1, math.ceil(q * len(ordered)))
    return ordered[rank - 1]


def _binomial_cdf(n: int, q: float) -> list:
    """cdf[k] = P(Binomial(n, q) <= k), computed in log space so n can be large."""
    if q <= 0.0 or q >= 1.0:
        raise ValueError("q must be between 0 and 1")
    lq, lp = math.log(q), math.log1p(-q)
    base = math.lgamma(n + 1)
    total, cdf = 0.0, []
    for k in range(n + 1):
        total += math.exp(base - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * lq + (n - k) * lp)
        cdf.append(min(total, 1.0))
    return cdf


def interval_ranks(n: int, q: float, alpha: float = ALPHA):
    """(l, u): 1-based ranks of the equal-tailed interval [X(l), X(u)], or None when it can't exist at this n."""
    if n < 1:
        return None
    cdf = _binomial_cdf(n, q)
    below = lambda k: cdf[k - 1] if k >= 1 else 0.0  # P(B <= k - 1)
    lows = [k for k in range(1, n + 1) if below(k) <= alpha / 2]
    highs = [k for k in range(1, n + 1) if 1.0 - below(k) <= alpha / 2]
    if not lows or not highs:
        return None
    return max(lows), min(highs)


def interval(samples: list, q: float, alpha: float = ALPHA):
    """(low, high) values of the percentile's interval, or None when the sample is too small for one."""
    ranks = interval_ranks(len(samples), q, alpha)
    if ranks is None:
        return None
    ordered = sorted(samples)
    return ordered[ranks[0] - 1], ordered[ranks[1] - 1]


def min_samples(q: float, alpha: float = ALPHA) -> int:
    """The fewest samples for which the percentile's interval exists: P(B >= n) = q^n and P(B <= 0) = (1 - q)^n
    must both be at most alpha / 2."""
    return max(math.ceil(math.log(alpha / 2) / math.log(q)), math.ceil(math.log(alpha / 2) / math.log1p(-q)), 1)


def variation(samples: list) -> float:
    """The coefficient of variation: standard deviation over mean."""
    mean = statistics.fmean(samples)
    return statistics.stdev(samples) / mean if len(samples) > 1 and mean > 0 else 0.0


def trimmed_variation(samples: list, trim: float = 0.1) -> float:
    """The coefficient of variation after dropping the top and bottom `trim` share, so one interrupted run doesn't
    count as a noisy machine, while sustained noise, which shifts the middle, still does."""
    ordered = sorted(samples)
    k = int(len(ordered) * trim)
    return variation(ordered[k:len(ordered) - k] if len(ordered) - 2 * k >= 2 else ordered)


def median_difference(base: list, head: list, resamples: int = 2000, seed: int = 7) -> dict:
    """head's median minus base's, with a seeded bootstrap 95% interval. A negative difference is faster."""
    rng = random.Random(seed)
    diffs = []
    for _ in range(resamples):
        b = statistics.median(rng.choices(base, k=len(base)))
        h = statistics.median(rng.choices(head, k=len(head)))
        diffs.append(h - b)
    diffs.sort()
    low, high = diffs[int(0.025 * resamples)], diffs[int(0.975 * resamples) - 1]
    base_median, head_median = statistics.median(base), statistics.median(head)
    if low > 0:
        verdict = "slower"
    elif high < 0:
        verdict = "faster"
    else:
        verdict = "no clear difference"
    return {"base_median": base_median, "head_median": head_median, "difference": head_median - base_median,
            "interval": [low, high], "relative": (head_median - base_median) / base_median if base_median else 0.0,
            "verdict": verdict}


def growth(xs: list, ys: list) -> dict:
    """Least-squares slope of ys over xs, with r squared: how fast something grows, and how steadily."""
    if len(xs) < 3:
        return {"slope": 0.0, "r2": 0.0, "points": len(xs)}
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return {"slope": 0.0, "r2": 0.0, "points": len(xs)}
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys))
    return {"slope": slope, "r2": 1.0 - ss_res / ss_tot if ss_tot else 1.0, "points": len(xs)}
