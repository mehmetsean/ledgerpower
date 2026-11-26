import os
import stat
import tempfile
from pathlib import Path

from ledgerpower.pac import clean


class WriteError(Exception):
    pass


def replace_file(path: Path, data: bytes) -> None:
    name = clean(path.name)
    try:
        if path.parent.is_symlink():
            raise WriteError(f"the folder of {name} is a link")
        mode = os.lstat(path).st_mode
        if not stat.S_ISREG(mode):
            raise WriteError(f"{name} is not a regular file")
        handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".write-")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            os.chmod(temp, stat.S_IMODE(mode))
            os.replace(temp, path)
        finally:
            Path(temp).unlink(missing_ok=True)
    except OSError:
        raise WriteError(f"cannot write {name}") from None
