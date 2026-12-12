import json
import socket
import threading
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from ppgen.ppapi import APIError, ProPresenterAPI, find_api

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
NAME_NFD = unicodedata.normalize("NFD", "설교본문")

STATE = {"requests": [], "playlist_put": None}

PRESENTATION = {
    "presentation": {
        "id": {"uuid": "P-NEW", "name": NAME_NFD, "index": 1},
        "groups": [
            {"name": "", "color": None, "slides": [
                {"enabled": True, "notes": "", "text": "#1. 첫째 대지 제목", "label": ""},
                {"enabled": True, "notes": "", "text": "견본서 1:1\n1. 견본 구절 첫 줄", "label": ""},
            ]},
            {"name": "", "color": None, "slides": [
                {"enabled": True, "notes": "", "text": "둘째 그룹 슬라이드", "label": ""},
            ]},
        ],
        "has_timeline": False,
        "presentation_path": "/Users/x/Documents/ProPresenter/Libraries/Default/설교본문.pro",
        "destination": "presentation",
    }
}

PLAYLIST = {
    "id": {"uuid": "PL-1", "name": "본문말씀", "index": 0},
    "items": [
        {"id": {"uuid": "IT-1", "name": "찬양 1", "index": 0}, "type": "presentation",
         "is_hidden": False, "is_pco": False, "header_color": None, "duration": None,
         "presentation_info": {"presentation_uuid": "P-OTHER", "arrangement_name": ""}, "target_uuid": None},
    ],
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj):
        self._send(200, json.dumps(obj, ensure_ascii=False).encode())

    def do_GET(self):
        u = urlparse(self.path)
        STATE["requests"].append(("GET", u.path, parse_qs(u.query)))
        p = u.path
        if p == "/version":
            return self._json({"name": "ProPresenter", "platform": "mac", "os_version": "14.6.1",
                               "host_description": "Mac Studio", "api_version": "v1"})
        if p == "/v1/libraries":
            # one entry in the spec's wrapped shape, one flat (real servers send flat)
            return self._json([{"id": {"uuid": "LIB-A", "name": "기본", "index": 0}},
                               {"uuid": "LIB-B", "name": "교회자막", "index": 1}])
        if p == "/v1/library/LIB-A":
            return self._json({"updateType": "all", "items": [{"uuid": "P-OLD", "name": "찬양 1", "index": 0}]})
        if p == "/v1/library/LIB-B":
            return self._json({"updateType": "all", "items": [
                {"uuid": "P-X", "name": "광고", "index": 0},
                {"uuid": "P-NEW", "name": NAME_NFD, "index": 1}]})
        if p == "/v1/presentation/P-NEW":
            return self._json(PRESENTATION)
        if p.startswith("/v1/presentation/P-NEW/thumbnail/"):
            idx = int(p.rsplit("/", 1)[1])
            if idx == 2:
                return self._send(404, b"")
            q = parse_qs(u.query)
            body = PNG if q.get("thumbnail_type") == ["png"] else JPEG
            return self._send(200, body, "image/jpeg")
        if p == "/v1/presentation/MISSING":
            return self._send(404, b"")
        if p == "/v1/playlists":
            return self._json([{"id": {"uuid": "PL-G", "name": "주일", "index": 0}, "type": "group",
                                "playlists": [{"id": {"uuid": "PL-1", "name": "본문말씀", "index": 0}, "type": "playlist"}]}])
        if p == "/v1/playlist/PL-1":
            return self._json(PLAYLIST)
        return self._send(404, b"")

    def do_PUT(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"null")
        STATE["requests"].append(("PUT", u.path, body))
        if u.path == "/v1/playlist/PL-1":
            STATE["playlist_put"] = body
            return self._send(204, b"")
        return self._send(404, b"")


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()


@pytest.fixture
def api(server):
    STATE["requests"].clear()
    STATE["playlist_put"] = None
    return ProPresenterAPI("127.0.0.1", server.server_address[1], timeout=2)


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_default_port_is_openapi_default():
    assert ProPresenterAPI().port == 50001


def test_version(api):
    v = api.version()
    assert v["platform"] == "mac" and v["api_version"] == "v1"


def test_libraries_normalises_both_shapes(api):
    assert api.libraries() == [{"uuid": "LIB-A", "name": "기본", "index": 0},
                               {"uuid": "LIB-B", "name": "교회자막", "index": 1}]


def test_library_items(api):
    items = api.library_items("LIB-B")
    assert [i["uuid"] for i in items] == ["P-X", "P-NEW"]


def test_find_presentation_matches_nfc_and_pro_suffix(api):
    found = api.find_presentation("설교본문.pro")
    assert found["uuid"] == "P-NEW"
    assert found["library"] == "교회자막"
    assert found["matches"] == 1


def test_find_presentation_none(api):
    assert api.find_presentation("없는 프레젠테이션") is None


def test_presentation_unwraps_and_counts_slides(api):
    pres = api.presentation("P-NEW")
    assert pres["id"]["uuid"] == "P-NEW"
    assert api.slide_count("P-NEW") == 3
    assert api.slide_texts("P-NEW")[1] == "견본서 1:1\n1. 견본 구절 첫 줄"


def test_presentation_404_is_api_error(api):
    with pytest.raises(APIError) as e:
        api.presentation("MISSING")
    assert "404" in str(e.value)


def test_thumbnail_bytes_and_query(api):
    data = api.thumbnail("P-NEW", 0, quality=480)
    assert data == JPEG
    method, path, query = STATE["requests"][-1]
    assert path == "/v1/presentation/P-NEW/thumbnail/0"
    assert query["quality"] == ["480"]
    assert api.thumbnail("P-NEW", 1, kind="png") == PNG


def test_thumbnails_tolerates_missing(api):
    thumbs = api.thumbnails("P-NEW")
    assert thumbs[0] == JPEG and thumbs[1] == JPEG and thumbs[2] is None
    assert len(thumbs) == 3


def test_connection_refused_korean_message():
    api = ProPresenterAPI("127.0.0.1", _free_port(), timeout=1)
    with pytest.raises(APIError) as e:
        api.version()
    msg = str(e.value)
    assert "ProPresenter 설정 → 네트워크에서 API를 켜고 포트를 확인하세요" in msg


def test_find_api_probes_ports(server):
    found = find_api("127.0.0.1", ports=(_free_port(), server.server_address[1]), timeout=1)
    assert found is not None and found.port == server.server_address[1]
    assert find_api("127.0.0.1", ports=(_free_port(),), timeout=0.5) is None


def test_find_playlist_walks_groups(api):
    pl = api.find_playlist("본문말씀")
    assert pl["uuid"] == "PL-1"


def test_add_to_playlist_appends_and_puts_full_list(api):
    added = api.add_to_playlist("본문말씀", "P-NEW", "설교본문")
    assert added is True
    body = STATE["playlist_put"]
    assert len(body) == 2
    assert body[0]["presentation_info"]["presentation_uuid"] == "P-OTHER"
    new = body[1]
    assert new["type"] == "presentation"
    assert new["presentation_info"]["presentation_uuid"] == "P-NEW"
    assert new["is_hidden"] is False and new["is_pco"] is False


def test_add_to_playlist_skips_when_already_there(api):
    PLAYLIST["items"].append({"id": {"uuid": "IT-2", "name": "x", "index": 1}, "type": "presentation",
                              "is_hidden": False, "is_pco": False,
                              "presentation_info": {"presentation_uuid": "P-NEW", "arrangement_name": ""}})
    try:
        assert api.add_to_playlist("본문말씀", "P-NEW", "x") is False
        assert STATE["playlist_put"] is None
    finally:
        PLAYLIST["items"].pop()


def test_add_to_missing_playlist_raises(api):
    with pytest.raises(APIError):
        api.add_to_playlist("없는목록", "P-NEW", "x")
