"""Reproduzierbarer Cache-Vergleich ohne Dokumente oder Modellserver."""

from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

from ldi.semantic import SemanticRetriever, normalize


class Synthetic:
    identity = "synthetic"

    def __init__(self):
        rng = Random(42)
        self.pool = [normalize([rng.uniform(-1, 1) for _ in range(2560)]) for _ in range(257)]

    def encode(self, texts, query=False):
        return [self.pool[-1] if query else self.pool[int(t) % 256] for t in texts]


def measure(count):
    with TemporaryDirectory() as root:
        search = SemanticRetriever(SimpleNamespace(data_root=Path(root)), Synthetic())
        sources = [dict(id=str(i), generation=1, text=str(i)) for i in range(count)]
        search.precompute(sources, lambda: True, lambda n: None)
        times = []
        for _ in range(3):
            start = perf_counter()
            hits = search.rank("query", sources)
            times.append(perf_counter() - start)
        print(count, search.path.stat().st_size, median(times), [h["id"] for h in hits], flush=True)


if __name__ == "__main__":
    for count in (1000, 20000):
        measure(count)
