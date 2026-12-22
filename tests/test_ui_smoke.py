from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from eval.ui_demo import prepare


def test_ui_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UI_SNAPSHOT", str(tmp_path))
    monkeypatch.setenv("UI_SCENARIO", "S2")
    for s in ["S2", "S3", "S1", "S9"]:
        prepare(s, tmp_path / s)
    app = AppTest.from_file(str(Path("ui/app.py").resolve()), default_timeout=20).run()
    assert not app.exception
    assert len([b for b in app.button if b.key.startswith("fnd:")]) == 8
    assert any("<mark>" in m.value for m in app.markdown)
    links = [b for b in app.button if b.key.startswith("jump-")]
    assert links
    links[0].click().run()
    assert app.selectbox[2].value in links[0].label
    app.button[1].click().run()
    assert not app.exception
    assert "журнал" in app.subheader[0].value
    app.selectbox[1].select("Высокая").run()
    assert len([b for b in app.button if b.key.startswith("fnd:")]) == 2
    app.selectbox[0].select("S3").run()
    assert not app.exception
    app.selectbox[1].select("Высокая").run()
    assert "Противоречие" in str([m.value for m in app.markdown])
    assert len(app.selectbox[2].options) >= 2
    for s, msg in [("S1", "Находок нет."), ("S9", "Нет данных для оценки.")]:
        app.selectbox[0].select(s).run()
        assert not app.exception
        assert app.info[0].value == msg
