import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture(autouse=True)
def _cycle_off_by_default(monkeypatch):
    """기존 테스트가 실제 시각에 좌우되지 않게 기본은 스케줄 끔. 스케줄 테스트는 직접 켜요."""
    monkeypatch.setenv("ANON_BOT_MUSIC_CYCLE", "off")
