import os
import subprocess
from pathlib import Path

import sekure

SHIM = Path(__file__).parents[1] / "bin" / "sekure"


def test_shim_is_executable_and_runs_cli():
    assert os.access(SHIM, os.X_OK)
    out = subprocess.run([str(SHIM), "version"], capture_output=True, text=True, timeout=10)
    assert out.returncode == 0 and out.stdout.strip() == sekure.__version__
