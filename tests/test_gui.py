import io
import json
import threading
import time
import urllib.error
import urllib.request
import zipfile

import numpy as np
import pytest
from PIL import Image

from film_processor.gui import server as server_module
from film_processor.gui.server import Studio, StudioServer, Superseded


@pytest.fixture(scope="module")
def server():
    srv = StudioServer(0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _photo(width=240, height=160) -> bytes:
    rng = np.random.default_rng(0)
    img = np.full((height, width, 3), 118, dtype=np.uint8)
    img[:, : width // 2] = rng.integers(0, 255, 3, dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "JPEG")
    return buf.getvalue()


def _call(server, path, data=None, *, raw=None, headers=None, token=True, host=None):
    req = urllib.request.Request(server.url.rstrip("/") + path, method="POST")
    if token:
        req.add_header("X-Filmproc-Token", server.token)
    if host:
        req.add_header("Host", host)
    for name, value in (headers or {}).items():
        req.add_header(name, value)
    body = raw if raw is not None else json.dumps(data or {}).encode()
    with urllib.request.urlopen(req, body, timeout=120) as res:
        content = res.read()
        if res.headers.get_content_type() == "application/json":
            return json.loads(content)
        return content, res.headers


def _error(server, path, data=None, **kwargs) -> tuple[int, str]:
    with pytest.raises(urllib.error.HTTPError) as exc:
        _call(server, path, data, **kwargs)
    return exc.value.code, json.loads(exc.value.read()).get("error", "")


SETTINGS = {
    "exposure": {"stock": "bw-400", "seed": 3},
    "development": {},
    "print": {},
    "preview": 200,
}


def test_page_carries_the_token(server):
    with urllib.request.urlopen(server.url, timeout=10) as res:
        page = res.read().decode()
    assert server.token in page
    assert "{{TOKEN}}" not in page


def test_requests_without_token_or_from_other_hosts_are_refused(server):
    assert _error(server, "/api/options", token=False)[0] == 403
    assert _error(server, "/api/options", host="evil.example:80")[0] == 403
    req = urllib.request.Request(server.url, headers={"Host": "evil.example"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=10)
    assert exc.value.code == 403


def test_options_list_the_simulation(server):
    opts = _call(server, "/api/options")
    assert {s["key"] for s in opts["stocks"]} >= {"bw-400", "color-400"}
    assert opts["defaults"]["exposure"]["stock"] == "color-400"
    assert "stand" in opts["agitation"]


def test_open_preview_microscope_and_export(server):
    opened = _call(server, "/api/open?preview=200", raw=_photo(),
                   headers={"X-Filename": "test%20photo.jpg"})
    assert (opened["width"], opened["height"]) == (240, 160)
    assert opened["original"].startswith("data:image/jpeg;base64,")

    result = _call(server, "/api/preview", SETTINGS)
    assert result["positive"].startswith("data:image/jpeg;base64,")
    assert "D-76" in result["status"][1]
    assert result["plan"]["minutes"] == pytest.approx(6.75)

    micro = _call(server, "/api/microscope",
                  {**SETTINGS, "microscope": {"x": 0.25, "y": 0.5, "pixels": 120}})
    assert micro["image"].startswith("data:image/png;base64,")
    assert micro["info"]["grains"] > 0

    data, headers = _call(server, "/api/export",
                          {**SETTINGS, "width": None, "output_type": "png16"})
    assert "test photo_print.png" in headers["Content-Disposition"]
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (240, 160)


def test_bad_settings_give_clear_errors(server):
    _call(server, "/api/open?preview=200", raw=_photo(), headers={"X-Filename": "a.jpg"})
    code, message = _error(server, "/api/preview",
                           {**SETTINGS, "development": {"developer": "c41"}})
    assert code == 400 and "colour developer" in message
    code, message = _error(server, "/api/preview", {**SETTINGS, "exposure": {"ev": "lots"}})
    assert code == 400 and "ev" in message
    code, message = _error(server, "/api/open", raw=b"not an image")
    assert code == 400 and "not an image" in message


def test_curves(server):
    curves = _call(server, "/api/curves", {"exposure": {"stock": "color-400"},
                                           "development": {"push": 1}})
    assert curves["layers"] == ["blue", "green", "red"]
    assert len(curves["density"][0]) == len(curves["stops"])
    assert curves["push"] == pytest.approx(1.0)


def test_batch_makes_a_zip(server):
    start = _call(server, "/api/batch/start",
                  {**SETTINGS, "outputs": ["positive", "negative"], "width": 120})
    for _ in range(2):
        _call(server, f"/api/batch/{start['id']}/add", raw=_photo(),
              headers={"X-Filename": "same.jpg"})
    code, message = _error(server, f"/api/batch/{start['id']}/add", raw=b"junk",
                           headers={"X-Filename": "junk.txt"})
    assert code == 400 and "junk.txt" in message
    data, _ = _call(server, f"/api/batch/{start['id']}/finish")
    names = sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())
    assert names == ["same_2_negative.jpg", "same_2_print.jpg", "same_negative.jpg",
                     "same_print.jpg"]
    assert _error(server, f"/api/batch/{start['id']}/finish")[0] == 400


def test_older_preview_is_dropped_when_a_newer_one_waits():
    # While sliders move, previews pile up behind the running one; only the newest is made.
    studio = Studio()
    studio.open(_photo(), "a.jpg", 200)
    results = {}

    def run(name):
        try:
            results[name] = studio.preview(SETTINGS)
        except Superseded:
            results[name] = "superseded"

    def wait_for_generation(n):
        deadline = time.monotonic() + 10
        while studio._generation < n and time.monotonic() < deadline:
            time.sleep(0.01)

    with studio.lock:
        older = threading.Thread(target=run, args=("older",))
        older.start()
        wait_for_generation(1)
        newer = threading.Thread(target=run, args=("newer",))
        newer.start()
        wait_for_generation(2)
    older.join(60)
    newer.join(60)
    assert results["older"] == "superseded"
    assert "positive" in results["newer"]


# -- stopping -----------------------------------------------------------------------------

@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(server_module, "PAGE_CHECK_S", 0.05)
    monkeypatch.setattr(server_module, "LAST_PAGE_GRACE_S", 0.3)


def _start():
    srv = StudioServer(0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, thread


def _stopped(srv, thread) -> bool:
    thread.join(5)
    srv.server_close()
    return not thread.is_alive()


def _open_page(srv):
    """Hold /api/alive open, as a page does for as long as it is there."""
    req = urllib.request.Request(srv.url + "api/alive", data=b"{}", method="POST",
                                 headers={"X-Filmproc-Token": srv.token})
    page = urllib.request.urlopen(req, timeout=10)
    assert page.read(1) == b"\n"
    return page


def _ends(page, seconds=5.0) -> bool:
    """Whether the server closes the page's request within the given time."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not page.read(1):
            return True
    return False


def test_quit_stops_the_server_and_ends_open_pages(quick):
    srv, thread = _start()
    page = _open_page(srv)
    assert _call(srv, "/api/quit") == {"stopping": True}
    assert _ends(page)
    assert _stopped(srv, thread)


def test_server_stops_a_little_after_the_last_page_closes(quick):
    srv, thread = _start()
    first, second = _open_page(srv), _open_page(srv)
    first.close()
    time.sleep(0.6)
    assert thread.is_alive()  # the second page is still open
    second.close()
    assert _stopped(srv, thread)


def test_reloading_the_page_does_not_stop_the_server(quick, monkeypatch):
    monkeypatch.setattr(server_module, "LAST_PAGE_GRACE_S", 0.5)
    srv, thread = _start()
    _open_page(srv).close()
    deadline = time.monotonic() + 5
    while srv._pages and time.monotonic() < deadline:  # until the server has noticed
        time.sleep(0.01)
    page = _open_page(srv)  # the reloaded page connects within the grace period
    time.sleep(0.8)
    assert thread.is_alive()
    page.close()
    assert _stopped(srv, thread)


def test_server_stops_when_no_page_ever_connects(quick):
    srv, thread = _start()
    srv.stop_unless_visited(0.2)
    assert _stopped(srv, thread)


def test_server_that_was_visited_keeps_running_while_a_page_is_open(quick):
    srv, thread = _start()
    page = _open_page(srv)
    srv.stop_unless_visited(0.1)
    time.sleep(0.4)
    assert thread.is_alive()
    page.close()
    assert _stopped(srv, thread)
