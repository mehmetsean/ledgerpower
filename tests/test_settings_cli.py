import json
from pathlib import Path
from typing import Any

import pytest

from ledgerpower.pac import run_pac
from ledgerpower.settings import (
    REFERENCES,
    VARIABLES,
    build_settings,
    check_settings_file,
)
from tests.pac_support import require_dotnet
from tests.solution_support import ROOT, SOURCE

pytestmark = pytest.mark.xdist_group("pac")
MORE = {"Name", "TypeId", "IsRequired"}


def test_create_settings_names_the_same_items_and_writes_more_keys(
    tmp_path: Path,
) -> None:
    require_dotnet()
    out = tmp_path / "settings.json"
    run_pac(
        [
            "solution",
            "create-settings",
            "--solution-folder",
            str(SOURCE),
            "--settings-file",
            str(out),
        ],
        ROOT,
    )
    made: Any = json.loads(out.read_text(encoding="utf-8-sig"))
    ours: Any = build_settings(SOURCE)
    assert list(made) == [VARIABLES, REFERENCES, "CopilotAgents"]
    assert made["CopilotAgents"] == []
    assert made[REFERENCES] == ours[REFERENCES]
    short = [{k: v[k] for k in ("SchemaName", "Value")} for v in made[VARIABLES]]
    assert short == ours[VARIABLES]
    extra = {v["SchemaName"]: set(v) - {"SchemaName", "Value"} for v in made[VARIABLES]}
    assert extra == {
        "tzk_approvalthresholdcents": MORE | {"DefaultValue"},
        "tzk_approveremail": MORE,
    }
    assert {f.rule for f in check_settings_file(out, SOURCE)} == {"settings-shape"}
