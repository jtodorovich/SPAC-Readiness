import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("TEAM_PROFILE", "uwf_volleyball")

import pytest  # noqa: E402


@pytest.fixture
def team(monkeypatch, tmp_path):
    """Switch to a profile and a fresh SQLite database for one test."""
    import db

    def use(name):
        monkeypatch.setenv("TEAM_PROFILE", name)
        db.reset_engine()
        db.get_engine(f"sqlite:///{tmp_path / (name + '.db')}")
        return name
    yield use
    db.reset_engine()
