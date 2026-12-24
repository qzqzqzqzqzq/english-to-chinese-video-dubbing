"""Launch a console-free subprocess and route its output to diagnostics."""

import subprocess as sp
import sys


def run(args, handle=lambda line: None, wd=None):
    proc = sp.Popen(
        list(map(str, args)),
        cwd=wd,
        stdout=sp.PIPE,
        stderr=sp.STDOUT,
        text=True,
        encoding="utf8",
        errors="replace",
        creationflags=sp.CREATE_NO_WINDOW,
    )
    tail = []
    for line in proc.stdout:
        print(line.strip(), file=sys.stderr, flush=True)
        tail = (tail + [line.strip()])[-6:]
        handle(line.strip())
    if proc.wait():
        raise RuntimeError(" ".join(tail)[-450:])
