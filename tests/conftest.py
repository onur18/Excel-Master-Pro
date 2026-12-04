import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.sample_factory import create_all  # noqa: E402


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    return create_all(tmp_path_factory.mktemp("samples"), large_rows=120_000)
