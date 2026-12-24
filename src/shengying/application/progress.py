from shengying.domain.events import Topic, emit


class Progress:
    """Report only work that is actually scheduled for this particular job."""

    def __init__(self, steps):
        self.spans = {}
        total = sum(steps.values())
        pos = 0
        for name, weight in steps.items():
            self.spans[name] = (99 * pos / total, 99 * weight / total)
            pos += weight

    def __call__(
        self, name: str, done: float = 0, total: float = 1, detail: str = "", work: float | None = None
    ) -> None:
        start, span = self.spans[name]
        fraction = max(0, min(1, done / max(1, total)))
        emit(
            Topic.PROGRESS,
            stage=name,
            pct=start + span * fraction,
            fraction=fraction if work is None else work,
            detail=detail,
        )
