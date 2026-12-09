import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    """Copia aislada del proyecto (config, contenidos, plantillas, marca) para cada test."""
    for name in ("config", "content", "templates", "brand", "site"):
        shutil.copytree(ROOT / name, tmp_path / name)
    (tmp_path / "state").mkdir()
    return tmp_path


@pytest.fixture
def settings(project):
    from tecubrimos.config import load_settings

    return load_settings(project, env={"PUBLIC_BASE_URL": "https://media.example.org", "IG_USER_ID": "1784",
                                       "IG_ACCESS_TOKEN": "TOKEN"})
