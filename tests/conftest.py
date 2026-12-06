import pytest

from app import db


@pytest.fixture
def conn():
    """A fresh in-memory reflection database with the full schema."""
    c = db.connect(":memory:")
    yield c
    c.close()
