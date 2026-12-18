import pytest

from app.core.config import Settings
from app.remote.service import Start
from app.remote.visits import Visit
from app.services.workspace_turn import targets


@pytest.fixture
def dist(tmp_path):
    folder = tmp_path / "demo"
    (folder / "assets").mkdir(parents=True)
    (folder / "assets/guest.js").write_text("export default 1", encoding="utf-8")
    (folder / "assets/host.js").write_text("private test", encoding="utf-8")
    (folder / "index.html").write_text('<script src="/assets/host.js"></script>')
    (folder / "guest.html").write_text('<script src="/assets/guest.js"></script>')
    return folder


@pytest.fixture
def room():
    settings = Settings.model_construct()
    share = Visit("custom", 15, targets(settings)["local"])
    share.origin = "https://visit.example.test"
    return share


@pytest.fixture
def custom():
    return Start(mode="custom", confirmed=True, port=17837, origin="https://visit.example.test")
