"""Dispatch the desktop and subprocess commands without preloading their dependencies."""

import sys


def main() -> int | None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    match command:
        case "--job":
            from shengying.application.video_job import main as start
        case "--audio":
            from shengying.application.audio import main as start
        case "--audio-ui":
            from shengying.presentation.windows.audio import main as start
        case "--settings":
            from shengying.presentation.dialogs.settings import main as start
        case "--sample":
            from shengying.infrastructure.media.sample import sample_video

            print(sample_video())
            return 0
        case _:
            from shengying.presentation.windows.studio import main as start

            return start()
    sys.argv.pop(1)
    return start()


if __name__ == "__main__":
    sys.exit(main())
