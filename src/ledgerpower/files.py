import os
import stat
import tempfile
from pathlib import Path

from ledgerpower.pac import clean


class WriteError(Exception):
    pass


def linked_parent(root: Path, name: str) -> bool:
    parts = Path(name).parts
    return any(root.joinpath(*parts[:end]).is_symlink() for end in range(1, len(parts)))


def replace_file(root: Path, file: str, data: bytes) -> None:
    path = root / file
    name = clean(path.name)
    try:
        if path.parent.is_symlink() or linked_parent(root, file):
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
