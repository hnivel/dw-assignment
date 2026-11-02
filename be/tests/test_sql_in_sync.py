"""be/app/sql must be exactly what be/scripts/extract_queries.py produces from dw-schema.md section 5."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTRACTOR = ROOT / "be" / "scripts" / "extract_queries.py"
SQL_DIR = ROOT / "be" / "app" / "sql"


@pytest.mark.skipif(not (ROOT / "dw-schema.md").exists(), reason="repository checkout only")
def test_backend_sql_matches_dw_schema(tmp_path):
    subprocess.run([sys.executable, str(EXTRACTOR), str(tmp_path)], check=True, capture_output=True)
    expected = {p.name: p.read_text() for p in tmp_path.glob("*.sql")}
    actual = {p.name: p.read_text() for p in SQL_DIR.glob("*.sql")}
    assert actual == expected, "run: python3 be/scripts/extract_queries.py"
