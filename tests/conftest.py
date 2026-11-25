import importlib.util
import os
from pathlib import Path

import pytest


def need_synthbiz() -> None:
    if importlib.util.find_spec("synthbiz") is None:
        if os.environ.get("CI") == "true":
            pytest.fail("synthbiz is missing and CI is true")
        pytest.skip("synthbiz is missing")


def make_synth(factory: pytest.TempPathFactory, rate: float) -> Path:
    need_synthbiz()
    from synthbiz.generate import Params, generate
    from synthbiz.io import write_dataset

    out = factory.mktemp("synthbiz")
    params = Params(seed=42, months=12, size="small", anomaly_rate=rate)
    write_dataset(generate(params), out)
    return out


@pytest.fixture(scope="session")
def synth_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_synth(tmp_path_factory, 0.02)


@pytest.fixture(scope="session")
def synth_dir_many(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_synth(tmp_path_factory, 0.3)
