import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import testlib  # noqa: E402

testlib.setup_service("face-recognition-service")


@pytest.fixture
def db_ready():
    """Base de test remise a zero (schema + jeu de demo) ; ignore le test si PostgreSQL est absent."""
    if not testlib.reset_database():
        pytest.skip("PostgreSQL de test indisponible (TEST_DATABASE_URL)")
    return testlib
