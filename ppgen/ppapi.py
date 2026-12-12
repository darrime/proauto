"""D2: ProPresenter 네트워크 API(공식 REST API v1) 클라이언트. 표준 라이브러리만 씁니다.

읽기 전용 호출(버전, 라이브러리, 프레젠테이션, 썸네일, 재생목록)과 재생목록 수정만 합니다.
슬라이드 띄우기·화면 지우기 같은 송출 명령은 일부러 넣지 않았습니다.

엔드포인트 근거: Renewed Vision의 OpenAPI 명세("ProPresenter API 1.0", openapi.propresenter.com,
npm @alxpark/propresenter-mcp 1.0.1의 api/swagger.json에 들어 있는 사본)와
npm renewedvision-propresenter 7.7.3 (Bitfocus Companion 모듈이 쓰는 클라이언트).
"""
from __future__ import annotations

import json
import socket
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterable

DEFAULT_PORT = 50001  # OpenAPI 명세의 servers.port 기본값. 실제 포트는 ProPresenter 설정 → 네트워크에서 확인

_CONNECT_HINT = "ProPresenter 설정 → 네트워크에서 API를 켜고 포트를 확인하세요"


class APIError(Exception):
    """ProPresenter API 호출 실패 (한국어 메시지)."""


def _norm(name: str) -> str:
    """Mac에서 온 한글 이름(NFD)과 비교할 수 있게 NFC로 맞추고 .pro 확장자를 뗍니다."""
    n = unicodedata.normalize("NFC", (name or "").strip())
    if n.lower().endswith(".pro"):
        n = n[:-4]
    return n


def _ident(obj: Any) -> dict:
    """{"uuid","name","index"} 모양으로 맞춤. 명세의 {"id": {...}} 모양과 평평한 모양 모두 받음."""
    if isinstance(obj, dict) and isinstance(obj.get("id"), dict):
        obj = obj["id"]
    if not isinstance(obj, dict):
        return {"uuid": None, "name": None, "index": None}
    return {"uuid": obj.get("uuid"), "name": obj.get("name"), "index": obj.get("index")}


class ProPresenterAPI:
    def __init__(self, host: str = "127.0.0.1", port: int = DEFAULT_PORT, timeout: float = 5.0):
        self.host = host
        self.port = int(port)
        self.timeout = timeout

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    # ---- 저수준 요청 -------------------------------------------------
    def _request(self, method: str, path: str, params: dict | None = None,
                 body: Any = None, raw: bool = False) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        data = None
        headers = {"Accept": "application/json" if not raw else "*/*"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise APIError(f"ProPresenter API 404: {path} 를 찾을 수 없습니다.") from e
            raise APIError(f"ProPresenter API 오류 {e.code}: {method} {path}") from e
        except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
            raise APIError(
                f"ProPresenter에 연결할 수 없습니다 ({self.host}:{self.port}). {_CONNECT_HINT}."
            ) from e
        if raw:
            return payload
        if not payload:
            return None
        try:
            return json.loads(payload.decode("utf-8"))
        except ValueError as e:
            raise APIError(f"ProPresenter API 응답을 읽을 수 없습니다: {path}") from e

    def _get(self, path: str, params: dict | None = None, raw: bool = False) -> Any:
        return self._request("GET", path, params=params, raw=raw)

    @staticmethod
    def _q(part: str) -> str:
        return urllib.parse.quote(str(part), safe="")

    # ---- 읽기 -------------------------------------------------------
    def version(self) -> dict:
        """GET /version → {"name","platform","os_version","host_description","api_version"}"""
        return self._get("/version")

    def libraries(self) -> list[dict]:
        """GET /v1/libraries → [{"uuid","name","index"}]"""
        return [_ident(x) for x in (self._get("/v1/libraries") or [])]

    def library_items(self, library: str) -> list[dict]:
        """GET /v1/library/{uuid|이름|번호} → [{"uuid","name","index"}]"""
        data = self._get(f"/v1/library/{self._q(library)}")
        items = data.get("items", []) if isinstance(data, dict) else (data or [])
        return [_ident(x) for x in items]

    def find_presentation(self, name: str, library: str | None = None) -> dict | None:
        """라이브러리에서 이름이 같은 프레젠테이션을 찾습니다.

        → {"uuid","name","library","matches"} 또는 None. API가 날짜를 주지 않아 같은 이름이 여러 개면
        처음 찾은 것을 돌려주고 matches에 개수를 담습니다.
        """
        want = _norm(name)
        libs = self.libraries()
        if library is not None:
            libs = [l for l in libs if library in (l["uuid"], l["name"]) or _norm(l["name"] or "") == _norm(library)]
        hits = []
        for lib in libs:
            for item in self.library_items(lib["uuid"] or lib["name"]):
                if _norm(item["name"] or "") == want:
                    hits.append({"uuid": item["uuid"], "name": item["name"], "library": lib["name"]})
        if not hits:
            return None
        first = dict(hits[0])
        first["matches"] = len(hits)
        return first

    def presentation(self, uuid: str) -> dict:
        """GET /v1/presentation/{uuid}. 실제 응답의 {"presentation": {...}} 감싸기를 벗겨서 돌려줍니다."""
        data = self._get(f"/v1/presentation/{self._q(uuid)}") or {}
        if isinstance(data, dict) and isinstance(data.get("presentation"), dict):
            data = data["presentation"]
        return data

    def _slides(self, uuid: str) -> list[dict]:
        return [s for g in (self.presentation(uuid).get("groups") or []) for s in (g.get("slides") or [])]

    def slide_count(self, uuid: str) -> int:
        return len(self._slides(uuid))

    def slide_texts(self, uuid: str) -> list[str]:
        return [s.get("text") or "" for s in self._slides(uuid)]

    def thumbnail(self, uuid: str, index: int, quality: int = 480, kind: str = "jpeg") -> bytes:
        """GET /v1/presentation/{uuid}/thumbnail/{index}?quality=&thumbnail_type=jpeg|png → 이미지 바이트.
        index는 프레젠테이션 안 슬라이드 순서(0부터)."""
        return self._get(f"/v1/presentation/{self._q(uuid)}/thumbnail/{int(index)}",
                         params={"quality": int(quality), "thumbnail_type": kind}, raw=True)

    def thumbnails(self, uuid: str, count: int | None = None, quality: int = 480,
                   kind: str = "jpeg") -> list[bytes | None]:
        """슬라이드마다 썸네일을 받습니다. 실패한 장은 None (연결 자체가 안 되면 APIError)."""
        if count is None:
            count = self.slide_count(uuid)
        out: list[bytes | None] = []
        for i in range(count):
            try:
                out.append(self.thumbnail(uuid, i, quality=quality, kind=kind) or None)
            except APIError as e:
                if "연결할 수 없습니다" in str(e):
                    raise
                out.append(None)
        return out

    # ---- 재생목록 ----------------------------------------------------
    def playlists(self) -> list:
        """GET /v1/playlists → [{"id":{...},"type":"group"|"playlist","playlists":[...]}]"""
        return self._get("/v1/playlists") or []

    def find_playlist(self, name: str) -> dict | None:
        """폴더(그룹) 안까지 뒤져 이름이 같은 재생목록을 찾습니다 → {"uuid","name","index"}"""
        want = _norm(name)

        def walk(nodes: Iterable) -> dict | None:
            for node in nodes or []:
                ident = _ident(node)
                if node.get("type", "playlist") == "playlist" and _norm(ident["name"] or "") == want:
                    return ident
                found = walk(node.get("playlists") or [])
                if found:
                    return found
            return None

        return walk(self.playlists())

    def playlist(self, playlist: str) -> dict:
        """GET /v1/playlist/{uuid|이름} → {"id":{...},"items":[...]}"""
        return self._get(f"/v1/playlist/{self._q(playlist)}") or {}

    def add_to_playlist(self, playlist_name: str, presentation_uuid: str, presentation_name: str) -> bool:
        """재생목록 끝에 프레젠테이션을 추가합니다. 이미 있으면 아무것도 안 하고 False.

        PUT /v1/playlist/{id}는 목록 전체를 바꾸는 호출이라, 기존 항목을 받은 그대로 다시 보내고 끝에 하나를 붙입니다.
        (실제 ProPresenter에서는 아직 시험 전: 집 PC에서 먼저 확인할 것)
        """
        pl = self.find_playlist(playlist_name)
        if not pl:
            raise APIError(f"재생목록 '{playlist_name}'을(를) 찾을 수 없습니다.")
        current = self.playlist(pl["uuid"] or pl["name"])
        items = list(current.get("items") or [])
        for it in items:
            info = it.get("presentation_info") or {}
            if info.get("presentation_uuid") == presentation_uuid:
                return False
        items.append({
            "id": {"uuid": presentation_uuid, "name": presentation_name, "index": len(items)},
            "type": "presentation",
            "is_hidden": False,
            "is_pco": False,
            "header_color": None,
            "duration": None,
            "presentation_info": {"presentation_uuid": presentation_uuid, "arrangement_name": ""},
            "target_uuid": None,
        })
        self._request("PUT", f"/v1/playlist/{self._q(pl['uuid'] or pl['name'])}", body=items)
        return True


def find_api(host: str = "127.0.0.1", ports: Iterable[int] = (DEFAULT_PORT, 50000, 1025),
             timeout: float = 1.0) -> ProPresenterAPI | None:
    """여러 포트에 /version을 물어보고, 대답하는 첫 번째 API를 돌려줍니다 (없으면 None)."""
    for port in ports:
        api = ProPresenterAPI(host, port, timeout=timeout)
        try:
            api.version()
            return api
        except APIError:
            continue
    return None
