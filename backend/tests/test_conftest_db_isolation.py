import os
import subprocess
import sys
from pathlib import Path


def test_each_pytest_process_gets_its_own_db_and_removes_it_on_exit():
    other_url, other_dir = subprocess.run(
        [
            sys.executable,
            "-c",
            "import os, tests.conftest as c; print(os.environ['DATABASE_URL']); print(c._TEST_DB_DIR)",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert other_url != os.environ["DATABASE_URL"]
    assert not Path(other_dir).exists()
