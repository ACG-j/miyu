"""只在第一次执行时载入数值统计。"""

from statistics import fmean


def run(values, percentiles=()):
    ordered = sorted(values)

    def quantile(p):
        position = p * (len(ordered) - 1) / 100
        left = int(position)
        right = min(left + 1, len(ordered) - 1)
        return ordered[left] + (ordered[right] - ordered[left]) * (position - left)

    return {
        "count": len(ordered),
        "mean": fmean(ordered),
        "percentiles": [quantile(p) for p in percentiles],
    }
