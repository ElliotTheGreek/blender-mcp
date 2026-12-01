import os
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not os.environ.get("BLENDER_BIN"), reason="Set BLENDER_BIN for package installation test")
def test_packaged_addon_installs_in_isolated_blender(tmp_path):
    archive = ROOT / "dist" / "blender_agent-0.1.0.zip"
    assert archive.exists(), "Run uv run python scripts/package.py first"
    with ZipFile(archive) as package:
        assert "blender_agent/LICENSE" in package.namelist()
        assert not any("__pycache__" in name for name in package.namelist())
    environment = {
        **os.environ,
        "BLENDER_USER_SCRIPTS": str(tmp_path / "scripts"),
        "BLENDER_USER_CONFIG": str(tmp_path / "config"),
    }
    result = subprocess.run(
        [
            os.environ["BLENDER_BIN"],
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(ROOT / "scripts" / "check_addon_install.py"),
            "--",
            str(archive),
        ],
        check=False,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "BLENDER_AGENT_PACKAGE_INSTALL_OK" in result.stdout
