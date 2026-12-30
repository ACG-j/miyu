"""只在第一次执行时载入计数逻辑。"""

from collections import Counter


def run(items, limit=10):
    return [
        {"item": label, "count": n} for label, n in Counter(items).most_common(limit)
    ]
