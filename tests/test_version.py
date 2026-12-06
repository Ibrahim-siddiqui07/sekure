import tomllib
from pathlib import Path

import sekure


def test_version_matches_pyproject():
    data = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    assert sekure.__version__ == data["project"]["version"]
