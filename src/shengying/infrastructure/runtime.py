"""Process-level controls shared by translation requests and the job runner."""

import os


def can_retry():
    return os.getenv("SHENGYING_UNATTENDED") == "1" or bool(os.getenv("SHENGYING_RETRY_DIR"))
