"""대시보드 검사: 화면이 끝까지 그려지는가, 고를 수 있는 조건마다 그려지는가.

    .venv-dash/bin/python -m pytest dashboard/tests        (또는 make test-dashboard)

자료는 대시보드와 같은 곳(DB 또는 내보낸 파일)에서 읽는다. 둘 다 없으면 건너뛴다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import charts, data, figures

DASHBOARD = Path(__file__).resolve().parents[1]
VIEWS = sorted((DASHBOARD / "views").glob("*.py"))
TIMEOUT_S = 60


def _has_data() -> bool:
    try:
        return not data.read("controllers").empty
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _has_data(), reason="자료(DB 또는 내보낸 파일)가 없다")


def _run(path: Path) -> AppTest:
    app = AppTest.from_file(str(path), default_timeout=TIMEOUT_S).run()
    assert not app.exception, [error.value for error in app.exception]
    return app


def test_there_are_views():
    assert len(VIEWS) >= 8


@pytest.mark.parametrize("view", VIEWS, ids=lambda path: path.stem)
def test_view_renders(view: Path):
    app = _run(view)
    assert len(app.title) == 1


def test_document_figures_serialize():
    """문서용 그림(make figures)이 모두 JSON으로 바뀌는가. 화면은 표를 Arrow로 넘겨 괜찮아도,
    PNG로 바꿀 때는 그림에 실린 값이 JSON이어야 한다(날짜 열이 섞이면 여기서 걸린다)."""
    built = figures.build_all()
    assert built
    for name, chart in built.items():
        assert chart.to_json(), name


def test_app_opens():
    app = _run(DASHBOARD / "app.py")
    assert app.title[0].value == "교통 신호 제어 실험 데이터 웨어하우스"


@pytest.mark.parametrize("view_name", ["compare", "distribution"])
def test_every_map_and_rule_renders(view_name: str):
    """맵 · 교통량 · 유턴 규칙을 하나씩 골라 본다. 교통량 세트가 1개 · 2개 · 10개인 조건이 모두 지나간다."""
    app = _run(DASHBOARD / "views" / f"{view_name}.py")
    seen = 0
    for map_index in range(len(app.selectbox(key=f"{view_name}_map").options)):
        app.selectbox(key=f"{view_name}_map").select_index(map_index).run()
        assert not app.exception, (map_index, [error.value for error in app.exception])
        for kind_index in _choices(app, f"{view_name}_kind_"):
            _choose(app, f"{view_name}_kind_", kind_index)
            for rule_index in _choices(app, f"{view_name}_rule_"):
                _choose(app, f"{view_name}_rule_", rule_index)
                seen += 1
    assert seen >= 7


def _box(app: AppTest, key_prefix: str):
    """키가 이 말로 시작하는 고르기 상자(키 뒤쪽은 앞에서 고른 값에 따라 바뀐다)."""
    return next(box for box in app.selectbox if str(box.key).startswith(key_prefix))


def _choices(app: AppTest, key_prefix: str) -> range:
    return range(len(_box(app, key_prefix).options))


def _choose(app: AppTest, key_prefix: str, index: int) -> None:
    """상자에서 index번째를 고르고 다시 그린다. 고를 것이 하나뿐이라 잠긴 상자는 그대로 둔다."""
    box = _box(app, key_prefix)
    if box.disabled:
        return
    box.select_index(index).run()
    assert not app.exception, (key_prefix, index, [error.value for error in app.exception])


def test_each_controller_has_its_own_line_style():
    """색(계열)과 선 모양(변형)의 짝이 방식마다 달라야 그림에서 두 방식이 같은 선으로 그려지지 않는다."""
    styles = charts.controller_styles(data.read("controllers"))
    pairs = [(row.color, tuple(row.dash)) for row in styles.itertuples()]
    assert len(set(pairs)) == len(pairs), styles[["controller_label", "color", "dash"]].to_string()
