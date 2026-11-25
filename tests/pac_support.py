import os
import shutil

import pytest


def require_dotnet() -> None:
    if shutil.which("dotnet") is not None:
        return
    if os.environ.get("CI") == "true":
        pytest.fail("dotnet is missing and CI is true")
    pytest.skip("dotnet is missing")
