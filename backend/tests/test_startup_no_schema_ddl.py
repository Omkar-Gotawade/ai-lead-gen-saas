import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("module_name", ["main", "app.celery_app"])
def test_application_import_does_not_access_database_or_run_schema_ddl(
    module_name: str,
) -> None:
    script = f"""
import importlib
from unittest.mock import patch
from sqlalchemy.engine import Engine
from sqlalchemy.schema import MetaData

def reject_database_access(*args, **kwargs):
    raise AssertionError("Database access attempted during module import")

with patch.object(Engine, "connect", reject_database_access), \\
     patch.object(Engine, "raw_connection", reject_database_access), \\
     patch.object(MetaData, "create_all", reject_database_access), \\
     patch.object(MetaData, "drop_all", reject_database_access):
    importlib.import_module({module_name!r})
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, (
        f"Importing {module_name} attempted database access or failed:\n"
        f"{result.stdout}\n{result.stderr}"
    )
