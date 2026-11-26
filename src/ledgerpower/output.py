import os
import sys
from collections.abc import Callable


def printable(text: str) -> str:
    return "".join(
        c if " " <= c <= "~" else c.encode("unicode_escape").decode("ascii")
        for c in text
    )


def quiet(say: Callable[[str], None]) -> Callable[[str], None]:
    def tell(text: str) -> None:
        try:
            say(printable(text))
        except (OSError, ValueError):
            pass

    return tell


def run_cli(main: Callable[[], int]) -> int | str | None:
    try:
        try:
            code: int | str | None = main()
        except SystemExit as stop:
            code = stop.code
        sys.stdout.flush()
    except BrokenPipeError:
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, sys.stdout.fileno())
        return 1
    return code
