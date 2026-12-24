"""Isolated job process entry. Accept a single request, emit JSON lines."""

import os
import sys
import traceback

from shengying.domain.events import Topic, emit
from shengying.domain.jobs import Generate, Job, decode_job
from shengying.domain.translation import Error


def run(job: Job):
    if isinstance(job, Generate):
        from shengying.application.generate import generate

        return generate(job)
    from shengying.application.export import export

    return export(job)


def main() -> int:
    try:
        if os.getenv("SHENGYING_UNATTENDED") == "1":
            import ctypes

            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        job = decode_job(sys.argv[1])
        emit(Topic.RESULT, paths=run(job))
    except Error as exc:
        emit(Topic.TRANSLATION_ERROR, message=str(exc))
        return 1
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        emit(Topic.ERROR, message=str(exc))
        return 1
    return 0
