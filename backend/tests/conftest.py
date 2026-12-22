import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, main
from app.database import Base, Session
from app.database import engine as original_engine


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    Session.configure(bind=engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(config, "TASK_MODE", "local")
    # Most tests check the inventory alone; test_sei_auto_texts covers the automatic download.
    monkeypatch.setattr(config, "SEI_AUTO_TEXTS", False)
    monkeypatch.setattr(config, "SEI_TEXT_PAUSE", 0)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    (tmp_path / "tmp").mkdir()
    (tmp_path / "originals").mkdir()
    with TestClient(main.app) as c:
        yield c
    Session.configure(bind=original_engine)
    engine.dispose()
