import os
import time
from pathlib import Path


def report_request(state, attempt, done, total, reason="", delay=0, token="", *, end=None, chars=None):
    event = dict(
        state=state, attempt=attempt, done=done, total=total, reason=reason, delay=delay, token=token
    )
    if end is not None and chars is not None:
        event.update(end=end, chars=chars)
    from shengying.domain.events import Topic, emit

    emit(Topic.RETRY, **event)


def delay_or_manual(seconds, token):
    directory = os.getenv("SHENGYING_RETRY_DIR")
    if not directory:
        time.sleep(seconds)
        return
    flag = Path(directory) / "retry"
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        try:
            if flag.read_text("ascii") == token:
                flag.unlink(missing_ok=True)
                return
        except (OSError, UnicodeError):
            pass
        time.sleep(min(0.25, remaining))
