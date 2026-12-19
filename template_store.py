"""견본 등록 보관함: 예배(모드)마다 견본 번들을 하나씩 등록해 두고, 다음에 와서도 그대로 씁니다.

모드는 pipeline.MODES의 키("default" 다윗공동체, "adult" 성인예배)지만, 여기서는
영어 소문자로 시작하는 짧은 이름(^[a-z][a-z0-9_-]{0,31}$)이면 무엇이든 받습니다.

보관 장소는 두 가지입니다.
- GitHubStore: 비공개 GitHub 저장소. Streamlit Community Cloud는 다시 배포하면 디스크가 지워지므로,
  비밀 설정(secrets)의 [template_store]에 저장소와 토큰이 있으면 이것을 씁니다.
- LocalStore: 이 컴퓨터의 폴더. 비밀 설정이 없을 때(교회 컴퓨터에서 돌릴 때 등) 씁니다.

두 곳 모두 같은 모양으로 저장합니다.
    <폴더>/index.json        {"version": 1, "templates": {모드: {filename, size, sha256, registered_at, path}}}
    <폴더>/<모드>.probundle   견본이 .pro 파일이면 <모드>.pro. 모드마다 파일은 하나만 둡니다.

StoreError의 메시지는 화면에 그대로 보여 주는 한국어 문장입니다. 토큰은 어떤 메시지에도 넣지 않습니다.
표준 라이브러리만 씁니다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import tempfile
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MAX_BYTES = 95 * 1024 * 1024   # GitHub 파일(blob) 한도가 100MB라 조금 여유를 둡니다
INDEX_NAME = "index.json"
INDEX_VERSION = 1
EXTS = (".probundle", ".pro")

_MODE_RE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*/(?!\.+$)[A-Za-z0-9_.-]+")
_SHA_RE = re.compile(r"[0-9a-f]{40,64}")


class StoreError(Exception):
    """견본 보관함 오류. 메시지는 화면에 그대로 보여 줄 한국어 문장입니다."""


class _BadIndex(StoreError):
    """index.json이 손상됨. 새로 등록하면 목록을 새로 만듭니다."""


@dataclass(frozen=True)
class Registered:
    """등록된 견본 하나의 정보."""
    mode: str
    filename: str        # 올린 파일 이름 (폴더 뺀 이름, NFC)
    size: int            # 바이트
    sha256: str          # 내용의 SHA-256 (16진수 소문자)
    registered_at: str   # 등록 시각, UTC ISO 8601 ("2026-12-19T03:40:00Z")


_DAMAGED = "등록된 견본 파일이 손상됐어요. 견본을 다시 등록해 주세요."
_MISSING = "등록된 견본 파일이 없어졌어요. 견본을 다시 등록해 주세요."
_BAD_INDEX = "등록된 견본 목록(index.json)이 손상돼 읽지 못했어요. 견본을 다시 등록하면 목록을 새로 만들어요."


# ---------------------------------------------------------------- 공통
def _check_mode(mode: object) -> str:
    if not isinstance(mode, str) or not _MODE_RE.fullmatch(mode):
        raise ValueError(f"모드 이름이 올바르지 않습니다: {mode!r} "
                         "(영어 소문자로 시작하고, 소문자·숫자·_·- 로 32자 이내)")
    return mode


def _clean_filename(filename: object) -> str:
    """폴더(/, \\ 모두)를 떼고 NFC로 맞춘 파일 이름. 비었으면 ValueError."""
    if not isinstance(filename, str):
        raise ValueError("파일 이름이 없습니다")
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFC", name).strip()
    if name in ("", ".", ".."):
        raise ValueError(f"파일 이름이 올바르지 않습니다: {filename!r}")
    return name


def _ext_for(filename: str) -> str:
    return ".pro" if filename.lower().endswith(".pro") else ".probundle"


def _as_bytes(data: object) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("견본 내용은 bytes여야 합니다")
    return bytes(data)


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):.1f}".rstrip("0").rstrip(".")


def _check_size(data: bytes) -> None:
    if len(data) > MAX_BYTES:
        raise StoreError(f"견본 파일이 너무 커요 ({_mb(len(data))}MB). "
                         f"{_mb(MAX_BYTES)}MB 이하인 파일만 등록할 수 있어요.")


def _now() -> str:
    """지금 시각 (UTC, 초 단위). 시험에서 바꿔 끼울 수 있게 함수로 둡니다."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_index(raw: bytes) -> dict[str, object]:
    """index.json 내용 → {모드: 항목}. 형식이 틀리면 _BadIndex."""
    try:
        doc = json.loads(raw)
    except ValueError as e:   # JSON 오류와 UTF-8 오류 모두 ValueError
        raise _BadIndex(_BAD_INDEX) from e
    templates = doc.get("templates") if isinstance(doc, dict) else None
    if not isinstance(templates, dict):
        raise _BadIndex(_BAD_INDEX)
    return dict(templates)


def _dump_index(entries: dict[str, object]) -> bytes:
    doc = {"version": INDEX_VERSION, "templates": entries}
    return (json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def _registered(mode: object, entry: object) -> Registered | None:
    """index.json 항목 → Registered. 모드 이름이나 항목 모양이 틀리면 None (목록에서 뺍니다)."""
    if not isinstance(mode, str) or not _MODE_RE.fullmatch(mode) or not isinstance(entry, dict):
        return None
    fn, size, sha, at = (entry.get(k) for k in ("filename", "size", "sha256", "registered_at"))
    if not (isinstance(fn, str) and fn and isinstance(size, int) and not isinstance(size, bool)
            and size >= 0 and isinstance(sha, str) and isinstance(at, str)):
        return None
    return Registered(mode=mode, filename=fn, size=size, sha256=sha.lower(), registered_at=at)


def _registered_all(entries: dict[str, object]) -> dict[str, Registered]:
    out = {}
    for mode in sorted(k for k in entries if isinstance(k, str)):
        info = _registered(mode, entries[mode])
        if info is not None:
            out[mode] = info
    return out


def _entry_path(mode: str, entry: dict) -> str:
    """항목의 파일 이름(<모드><확장자>). index.json의 path가 이상하면 filename으로 정합니다."""
    path = entry.get("path")
    if path in tuple(mode + ext for ext in EXTS):
        return path
    return mode + _ext_for(str(entry.get("filename") or ""))


def _entry(info: Registered, path: str) -> dict:
    return {"filename": info.filename, "size": info.size, "sha256": info.sha256,
            "registered_at": info.registered_at, "path": path}


def _matches(data: bytes, info: Registered) -> bool:
    return len(data) == info.size and _sha256(data) == info.sha256


# ---------------------------------------------------------------- 로컬 폴더
_LOCAL_LOCK = threading.Lock()   # 같은 프로그램 안에서 두 사람이 동시에 등록해도 목록이 꼬이지 않게


def _write_atomic(path: Path, data: bytes) -> None:
    """같은 폴더에 임시 파일로 쓴 뒤 바꿔치기: 쓰는 도중 끊겨도 기존 파일이 깨지지 않습니다."""
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=path.suffix, dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class LocalStore:
    """이 컴퓨터의 폴더에 보관합니다 (예: templates/.registered). 폴더는 처음 등록할 때 만듭니다."""

    kind = "local"

    def __init__(self, root: Path):
        self.root = Path(root)

    def __repr__(self) -> str:
        return f"LocalStore({str(self.root)!r})"

    def _entries(self) -> dict[str, object]:
        try:
            raw = (self.root / INDEX_NAME).read_bytes()
        except FileNotFoundError:
            return {}
        except OSError as e:
            raise StoreError(f"견본 목록을 읽지 못했어요: {self.root} ({e.strerror or e})") from e
        return _parse_index(raw)

    def list(self) -> dict[str, Registered]:
        """모드 → 등록 정보. 등록된 것이 없으면 {}."""
        return _registered_all(self._entries())

    def get(self, mode: str) -> Registered | None:
        _check_mode(mode)
        return self.list().get(mode)

    def load(self, mode: str) -> bytes | None:
        """등록된 견본 내용. 등록 안 됐으면 None, 파일이 없거나 내용이 바뀌었으면 StoreError."""
        _check_mode(mode)
        entries = self._entries()
        info = _registered(mode, entries.get(mode))
        if info is None:
            return None
        path = self.root / _entry_path(mode, entries[mode])
        try:
            data = path.read_bytes()
        except FileNotFoundError as e:
            raise StoreError(_MISSING) from e
        except OSError as e:
            raise StoreError(f"등록된 견본 파일을 읽지 못했어요: {path} ({e.strerror or e})") from e
        if not _matches(data, info):
            raise StoreError(_DAMAGED)
        return data

    def save(self, mode: str, data: bytes, filename: str) -> Registered:
        """mode의 견본을 data로 등록합니다(있으면 바꿈). 내용을 먼저 쓰고 목록은 마지막에 씁니다."""
        _check_mode(mode)
        name = _clean_filename(filename)
        data = _as_bytes(data)
        _check_size(data)
        path = mode + _ext_for(name)
        with _LOCAL_LOCK:
            try:
                entries = self._entries()
            except _BadIndex:
                entries = {}   # 목록이 손상됐으면 새로 만듭니다
            info = Registered(mode=mode, filename=name, size=len(data), sha256=_sha256(data),
                              registered_at=_now())
            entries[mode] = _entry(info, path)
            try:
                self.root.mkdir(parents=True, exist_ok=True)
                _write_atomic(self.root / path, data)
                _write_atomic(self.root / INDEX_NAME, _dump_index(entries))
                for ext in EXTS:   # 확장자가 바뀌었으면 옛 파일을 지워 모드마다 파일 하나만 남깁니다
                    if mode + ext != path:
                        (self.root / (mode + ext)).unlink(missing_ok=True)
            except OSError as e:
                raise StoreError(f"견본을 저장하지 못했어요: {self.root} ({e.strerror or e})") from e
        return info


# ---------------------------------------------------------------- GitHub 비공개 저장소
Transport = Callable[[urllib.request.Request, float], tuple[int, bytes]]

_API_VERSION = "2022-11-28"
_ACCEPT_JSON = "application/vnd.github+json"
_ACCEPT_RAW = "application/vnd.github.raw+json"   # 파일 내용을 그대로 받음 (100MB까지)
_JSON_TIMEOUT = 30.0
_BLOB_TIMEOUT = 120.0
_CONNECT_FAIL = "GitHub에 연결하지 못했어요. 인터넷 연결을 확인하고 잠시 뒤 다시 해 주세요."
_BAD_RESPONSE = "GitHub 응답을 읽지 못했어요. 잠시 뒤 다시 해 주세요."


def _urlopen(req: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    """기본 전송: urllib로 보내고 (상태 코드, 응답 내용)을 돌려줍니다. HTTP 오류도 예외 대신 코드로 돌려줍니다."""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return e.code, body or b""


class _RefConflict(Exception):
    """브랜치를 옮기려는 사이 다른 커밋이 들어옴 (처음부터 다시 함)."""


class GitHubStore:
    """비공개 GitHub 저장소에 보관합니다. 토큰에는 그 저장소의 Contents 읽기·쓰기 권한이 있어야 합니다.

    등록 한 번은 커밋 하나입니다(견본 파일과 index.json을 함께 바꿈).
    transport는 시험용입니다: (요청, 제한 시간) → (상태 코드, 응답 내용).
    """

    kind = "github"

    def __init__(self, repo: str, token: str, branch: str | None = None, prefix: str = "templates",
                 transport: Transport | None = None, api: str = "https://api.github.com"):
        repo = (repo or "").strip()
        for head in ("https://github.com/", "http://github.com/", "github.com/"):
            if repo.lower().startswith(head):
                repo = repo[len(head):]
        repo = repo.strip("/")
        if repo.endswith(".git"):
            repo = repo[:-4]
        self.repo = repo
        self._branch = (branch or "").strip() or None   # None: 저장소의 기본 브랜치(main/master)를 물어봐서 씀
        self.prefix = (prefix or "").strip().strip("/")
        self.api = api.rstrip("/")
        self._token = (token or "").strip()
        self._transport = transport or _urlopen

    def __repr__(self) -> str:
        return (f"GitHubStore(repo={self.repo!r}, branch={self._branch or '(기본)'!r}, "
                f"prefix={self.prefix!r}, token='***')")

    @property
    def branch(self) -> str:
        """보관할 브랜치. 설정에 없으면 저장소의 기본 브랜치(새 저장소는 계정 설정에 따라 main 또는 master)."""
        if self._branch is None:
            self._check_config()
            status, body = self._call("GET", self._repo_path())
            if status != 200:
                raise self._error(status, body)
            try:
                name = json.loads(body).get("default_branch")
            except (ValueError, AttributeError):
                name = None
            self._branch = name if isinstance(name, str) and name else "main"
        return self._branch

    # ---- 요청 ---------------------------------------------------------
    def _check_config(self) -> None:
        # 설정이 틀려도 앱이 뜨다 멈추지 않게, 만들 때가 아니라 쓸 때 알립니다
        if not _REPO_RE.fullmatch(self.repo):
            raise StoreError(f"비밀 설정의 template_store.github_repo가 '소유자/저장소이름' 모양이 아니에요: "
                             f"{self.repo!r}")
        if not self._token:
            raise StoreError("비밀 설정에 template_store.github_token이 없어요.")

    def _call(self, method: str, path: str, body: object = None, *,
              accept: str = _ACCEPT_JSON, timeout: float = _JSON_TIMEOUT) -> tuple[int, bytes]:
        data = None
        headers = {"Accept": accept, "X-GitHub-Api-Version": _API_VERSION,
                   "User-Agent": "proauto-template-store"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.api + path, data=data, method=method, headers=headers)
        # 토큰은 다른 주소로 넘겨질 때(redirect) 따라가지 않게 따로 붙입니다
        req.add_unredirected_header("Authorization", f"Bearer {self._token}")
        try:
            status, payload = self._transport(req, timeout)
        except urllib.error.HTTPError as e:   # 다른 transport가 예외로 알려 줘도 받습니다
            return e.code, b""
        except (OSError, http.client.HTTPException) as e:   # URLError, TimeoutError 포함
            raise StoreError(_CONNECT_FAIL) from e
        return int(status), payload or b""

    def _error(self, status: int, body: bytes = b"") -> StoreError:
        if status == 401:
            return StoreError("GitHub 토큰이 틀렸거나 기한이 지났어요. "
                              "비밀 설정의 template_store.github_token을 새 토큰으로 바꿔 주세요.")
        if status in (403, 429) and b"rate limit" in body.lower():
            return StoreError("GitHub 요청 한도를 넘었어요. 몇 분 뒤 다시 해 주세요.")
        if status == 403:
            return StoreError(f"GitHub 토큰에 저장소({self.repo})를 쓸 권한이 없어요. "
                              "토큰에 그 저장소의 Contents 읽기·쓰기(Read and write) 권한을 주세요.")
        if status == 404:
            return StoreError(f"GitHub 저장소({self.repo})를 찾지 못했어요. 저장소 이름(소유자/이름)이 맞는지, "
                              "토큰이 그 저장소를 볼 수 있는지 확인해 주세요.")
        return StoreError(f"GitHub 요청이 실패했어요 (HTTP {status}). 잠시 뒤 다시 해 주세요.")

    @staticmethod
    def _sha(body: bytes, *keys: str) -> str:
        """JSON 응답에서 keys를 따라가 sha 값을 꺼냅니다."""
        try:
            value: object = json.loads(body)
        except ValueError as e:
            raise StoreError(_BAD_RESPONSE) from e
        for k in keys:
            value = value.get(k) if isinstance(value, dict) else None
        if not isinstance(value, str) or not _SHA_RE.fullmatch(value):
            raise StoreError(_BAD_RESPONSE)
        return value

    def _repo_path(self) -> str:
        return "/repos/" + urllib.parse.quote(self.repo, safe="/")

    def _file(self, rel: str) -> str:
        return f"{self.prefix}/{rel}" if self.prefix else rel

    def _contents(self, rel: str, ref: str) -> str:
        return (f"{self._repo_path()}/contents/{urllib.parse.quote(self._file(rel), safe='/')}"
                f"?ref={urllib.parse.quote(ref, safe='')}")

    def _read_entries(self, ref: str, *, check_repo: bool) -> dict[str, object]:
        """ref 시점의 index.json. 없으면 {}. check_repo면 404일 때 저장소가 있는지도 봅니다."""
        status, body = self._call("GET", self._contents(INDEX_NAME, ref), accept=_ACCEPT_RAW)
        if status == 200:
            return _parse_index(body)
        if status in (404, 409):   # 409: 아직 커밋이 하나도 없는 빈 저장소
            if check_repo:   # 목록이 아직 없는 것인지, 저장소가 없는(안 보이는) 것인지 가립니다
                st, b = self._call("GET", self._repo_path())
                if st != 200:
                    raise self._error(st, b)
            return {}
        raise self._error(status, body)

    def _blob(self, data: bytes, timeout: float) -> str:
        body = {"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"}
        status, resp = self._call("POST", f"{self._repo_path()}/git/blobs", body, timeout=timeout)
        if status not in (200, 201):
            raise self._error(status, resp)
        return self._sha(resp, "sha")

    # ---- 읽기 ---------------------------------------------------------
    def list(self) -> dict[str, Registered]:
        """모드 → 등록 정보. 등록된 것이 없으면 {}."""
        self._check_config()
        return _registered_all(self._read_entries(self.branch, check_repo=True))

    def get(self, mode: str) -> Registered | None:
        _check_mode(mode)
        return self.list().get(mode)

    def load(self, mode: str) -> bytes | None:
        """등록된 견본 내용. 등록 안 됐으면 None, 파일이 없거나 내용이 바뀌었으면 StoreError."""
        _check_mode(mode)
        self._check_config()
        for _ in range(2):   # 목록과 파일을 읽는 사이에 새 등록이 들어왔을 수 있어 한 번 더 읽어 봅니다
            entries = self._read_entries(self.branch, check_repo=True)
            info = _registered(mode, entries.get(mode))
            if info is None:
                return None
            url = self._contents(_entry_path(mode, entries[mode]), self.branch)
            status, data = self._call("GET", url, accept=_ACCEPT_RAW, timeout=_BLOB_TIMEOUT)
            if status == 404:
                raise StoreError("등록된 견본 파일을 GitHub 저장소에서 찾지 못했어요. 견본을 다시 등록해 주세요.")
            if status != 200:
                raise self._error(status, data)
            if _matches(data, info):
                return data
        raise StoreError(_DAMAGED)

    # ---- 등록 ---------------------------------------------------------
    def save(self, mode: str, data: bytes, filename: str) -> Registered:
        """mode의 견본을 data로 등록합니다(있으면 바꿈). 커밋 하나로 견본 파일과 index.json을 함께 바꿉니다."""
        _check_mode(mode)
        name = _clean_filename(filename)
        data = _as_bytes(data)
        _check_size(data)
        self._check_config()
        uploaded: dict[str, str] = {}   # 다시 할 때 큰 파일을 또 올리지 않게 blob sha를 기억
        for _ in range(2):   # 그사이 다른 커밋이 들어와 브랜치를 못 옮겼으면 처음부터 한 번 더
            try:
                return self._save_once(mode, data, name, uploaded)
            except _RefConflict:
                continue
        raise StoreError("그사이 저장소에 다른 변경이 들어와 견본을 저장하지 못했어요. 잠시 뒤 다시 등록해 주세요.")

    def _save_once(self, mode: str, data: bytes, name: str, uploaded: dict[str, str]) -> Registered:
        repo = self._repo_path()
        branch = urllib.parse.quote(self.branch, safe="/")

        # 1. 브랜치 끝 커밋
        status, body = self._call("GET", f"{repo}/git/ref/heads/{branch}")
        if status in (404, 409):
            st, b = self._call("GET", repo)
            if st != 200:
                raise self._error(st, b)
            raise StoreError(f"GitHub 저장소({self.repo})가 비어 있거나 '{self.branch}' 브랜치가 없어요. "
                             "저장소에 README 파일을 하나 만들어 첫 커밋을 한 뒤 다시 해 주세요.")
        if status != 200:
            raise self._error(status, body)
        head = self._sha(body, "object", "sha")

        # 2. 그 커밋의 파일 트리
        status, body = self._call("GET", f"{repo}/git/commits/{head}")
        if status != 200:
            raise self._error(status, body)
        base_tree = self._sha(body, "tree", "sha")

        # 3. 견본 파일과 새 목록 올리기 (목록은 같은 커밋 시점의 것을 고침)
        try:
            entries = self._read_entries(head, check_repo=False)
        except _BadIndex:
            entries = {}   # 목록이 손상됐으면 새로 만듭니다
        old = entries.get(mode)
        old_path = _entry_path(mode, old) if isinstance(old, dict) else None
        path = mode + _ext_for(name)
        info = Registered(mode=mode, filename=name, size=len(data), sha256=_sha256(data),
                          registered_at=_now())
        entries[mode] = _entry(info, path)
        if "content" not in uploaded:
            uploaded["content"] = self._blob(data, _BLOB_TIMEOUT)
        index_sha = self._blob(_dump_index(entries), _JSON_TIMEOUT)

        # 4. 새 트리 (확장자가 바뀌었으면 옛 파일은 뺌)
        tree = [{"path": self._file(path), "mode": "100644", "type": "blob", "sha": uploaded["content"]},
                {"path": self._file(INDEX_NAME), "mode": "100644", "type": "blob", "sha": index_sha}]
        if old_path and old_path != path:
            tree.append({"path": self._file(old_path), "mode": "100644", "type": "blob", "sha": None})
        status, body = self._call("POST", f"{repo}/git/trees", {"base_tree": base_tree, "tree": tree})
        if status not in (200, 201):
            raise self._error(status, body)
        new_tree = self._sha(body, "sha")

        # 5. 커밋
        commit = {"message": f"{mode} 견본 등록: {name}", "tree": new_tree, "parents": [head]}
        status, body = self._call("POST", f"{repo}/git/commits", commit)
        if status not in (200, 201):
            raise self._error(status, body)
        new_commit = self._sha(body, "sha")

        # 6. 브랜치 옮기기 (앞으로 감기만. 그사이 다른 커밋이 있으면 422)
        status, body = self._call("PATCH", f"{repo}/git/refs/heads/{branch}",
                                  {"sha": new_commit, "force": False})
        if status in (409, 422):
            raise _RefConflict()
        if status != 200:
            raise self._error(status, body)
        return info


# ---------------------------------------------------------------- 설정
def _setting(settings: Mapping | None, key: str) -> object:
    if settings is None:
        return None
    try:
        return settings.get(key)
    except AttributeError:
        return None


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def from_settings(settings: Mapping | None, local_root: Path) -> LocalStore | GitHubStore:
    """비밀 설정의 [template_store] 표(없으면 None/{})로 보관함을 고릅니다.

    github_repo("소유자/이름")와 github_token이 둘 다 있으면 GitHubStore(branch 없으면 저장소의 기본 브랜치),
    아니면 LocalStore(local_root). password는 여기서 쓰지 않습니다.
    """
    repo = _text(_setting(settings, "github_repo"))
    token = _text(_setting(settings, "github_token"))
    if repo and token:
        return GitHubStore(repo, token, branch=_text(_setting(settings, "branch")) or None)
    return LocalStore(Path(local_root))


def _password(settings: Mapping | None) -> str:
    """설정된 비밀번호 (없으면 ""). TOML에 따옴표 없이 숫자로 적어도 받습니다."""
    pw = _setting(settings, "password")
    if isinstance(pw, int) and not isinstance(pw, bool):
        return str(pw)
    return pw if isinstance(pw, str) else ""


def password_required(settings: Mapping | None) -> bool:
    """견본 등록에 비밀번호가 필요한지 (설정에 password가 있으면 True)."""
    return bool(_password(settings))


def check_password(settings: Mapping | None, given: str) -> bool:
    """비밀번호가 맞는지. 설정된 비밀번호가 없으면 늘 True."""
    pw = _password(settings)
    if not pw:
        return True
    if not isinstance(given, str):
        return False
    a = unicodedata.normalize("NFC", given).encode("utf-8")
    b = unicodedata.normalize("NFC", pw).encode("utf-8")
    return hmac.compare_digest(a, b)
