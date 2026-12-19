"""견본 등록 보관함(template_store) 시험.

GitHub 쪽은 네트워크를 전혀 쓰지 않고, 메모리 안의 가짜 GitHub(FakeGitHub)로 시험합니다.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import types
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

import pytest

import template_store as ts

BUNDLE = bytes(range(256)) * 40          # 가짜 .probundle 내용 (ZIP일 필요 없음)
PRO = b"pro-file-content" * 100


@pytest.fixture
def clock(monkeypatch):
    """등록 시각을 차례로 돌려주는 가짜 시계."""
    times = iter(f"2026-12-19T03:40:{s:02d}Z" for s in range(60))
    monkeypatch.setattr(ts, "_now", lambda: next(times))


# ================================================================ LocalStore
def test_local_empty(tmp_path):
    store = ts.LocalStore(tmp_path / "reg")
    assert store.kind == "local"
    assert store.list() == {}
    assert store.get("default") is None
    assert store.load("default") is None
    assert not (tmp_path / "reg").exists()   # 읽기만 해서는 폴더를 만들지 않음


def test_local_round_trip(tmp_path, clock):
    root = tmp_path / "templates" / ".registered"
    store = ts.LocalStore(root)
    info = store.save("default", BUNDLE, "견본.probundle")
    assert info == ts.Registered(mode="default", filename="견본.probundle", size=len(BUNDLE),
                                 sha256=hashlib.sha256(BUNDLE).hexdigest(),
                                 registered_at="2026-12-19T03:40:00Z")
    assert store.get("default") == info
    assert store.list() == {"default": info}
    assert store.load("default") == BUNDLE
    assert store.get("adult") is None and store.load("adult") is None

    assert sorted(p.name for p in root.iterdir()) == ["default.probundle", "index.json"]  # 임시 파일 없음
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))
    assert index == {"version": 1, "templates": {"default": {
        "filename": "견본.probundle", "size": len(BUNDLE), "sha256": info.sha256,
        "registered_at": "2026-12-19T03:40:00Z", "path": "default.probundle"}}}


def test_local_modes_are_separate(tmp_path, clock):
    store = ts.LocalStore(tmp_path)
    a = store.save("default", BUNDLE, "다윗.probundle")
    b = store.save("adult", PRO, "성인.pro")
    assert store.list() == {"adult": b, "default": a}
    assert store.load("default") == BUNDLE
    assert store.load("adult") == PRO


def test_local_reregister_replaces(tmp_path, clock):
    store = ts.LocalStore(tmp_path)
    first = store.save("adult", BUNDLE, "old.probundle")
    second = store.save("adult", b"new content", "new.probundle")
    assert store.load("adult") == b"new content"
    assert store.get("adult") == second
    assert second.registered_at != first.registered_at
    assert second.sha256 != first.sha256 and second.filename == "new.probundle"


def test_local_ext_switch_removes_old_file(tmp_path, clock):
    store = ts.LocalStore(tmp_path)
    store.save("default", BUNDLE, "a.probundle")
    store.save("default", PRO, "b.PRO")
    assert (tmp_path / "default.pro").read_bytes() == PRO
    assert not (tmp_path / "default.probundle").exists()
    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert index["templates"]["default"]["path"] == "default.pro"
    assert store.load("default") == PRO

    store.save("default", BUNDLE, "c.probundle")   # 되돌려도 하나만 남음
    assert sorted(p.name for p in tmp_path.iterdir()) == ["default.probundle", "index.json"]


@pytest.mark.parametrize("given, expected", [
    ("C:\\Users\\me\\Desktop\\주일.probundle", "주일.probundle"),
    ("/Users/me/Downloads/견본.pro", "견본.pro"),
    ("a/b\\c/  청년부 견본.probundle ", "청년부 견본.probundle"),
    (unicodedata.normalize("NFD", "성인예배.probundle"), "성인예배.probundle"),
])
def test_local_filename_basename_nfc(tmp_path, given, expected):
    info = ts.LocalStore(tmp_path).save("default", BUNDLE, given)
    assert info.filename == expected
    assert unicodedata.is_normalized("NFC", info.filename)


@pytest.mark.parametrize("bad", ["", "   ", "folder/", "C:\\dir\\", "..", None])
def test_local_bad_filename(tmp_path, bad):
    with pytest.raises(ValueError):
        ts.LocalStore(tmp_path).save("default", BUNDLE, bad)


BAD_MODES = ["", "Adult", "1st", "_x", "a" * 33, "../x", "a/b", "adult\n", "성인", None, 3]


@pytest.mark.parametrize("bad", BAD_MODES)
def test_local_bad_mode(tmp_path, bad):
    store = ts.LocalStore(tmp_path / "reg")
    with pytest.raises(ValueError):
        store.save(bad, BUNDLE, "a.probundle")
    with pytest.raises(ValueError):
        store.get(bad)
    with pytest.raises(ValueError):
        store.load(bad)
    assert not (tmp_path / "reg").exists()


@pytest.mark.parametrize("good", ["default", "adult", "youth_2", "a", "x-y", "a" * 32])
def test_local_good_mode(tmp_path, good):
    store = ts.LocalStore(tmp_path)
    store.save(good, BUNDLE, "a.probundle")
    assert store.load(good) == BUNDLE


def test_local_too_big(tmp_path, monkeypatch):
    monkeypatch.setattr(ts, "MAX_BYTES", 10)
    store = ts.LocalStore(tmp_path / "reg")
    store_ok = store.save("default", b"x" * 10, "ok.probundle")
    assert store_ok.size == 10
    with pytest.raises(ts.StoreError, match="MB"):
        store.save("adult", b"x" * 11, "big.probundle")
    assert store.get("adult") is None


def test_local_too_big_message():
    with pytest.raises(ts.StoreError) as e:
        ts._check_size(b"\0" * (ts.MAX_BYTES + 1))
    assert "95MB" in str(e.value)


def test_local_corrupted_file(tmp_path):
    store = ts.LocalStore(tmp_path)
    store.save("default", BUNDLE, "a.probundle")
    (tmp_path / "default.probundle").write_bytes(BUNDLE[:-1] + b"?")
    with pytest.raises(ts.StoreError, match="손상"):
        store.load("default")


def test_local_missing_file(tmp_path):
    store = ts.LocalStore(tmp_path)
    store.save("default", BUNDLE, "a.probundle")
    (tmp_path / "default.probundle").unlink()
    with pytest.raises(ts.StoreError, match="다시 등록"):
        store.load("default")


def test_local_corrupted_index_recovers_on_save(tmp_path):
    store = ts.LocalStore(tmp_path)
    store.save("default", BUNDLE, "a.probundle")
    (tmp_path / "index.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ts.StoreError, match="index.json"):
        store.list()
    store.save("adult", PRO, "b.pro")          # 다시 등록하면 목록을 새로 만듦
    assert list(store.list()) == ["adult"]


def test_local_accepts_bytearray_rejects_str(tmp_path):
    store = ts.LocalStore(tmp_path)
    store.save("default", bytearray(b"abc"), "a.pro")
    assert store.load("default") == b"abc"
    with pytest.raises(TypeError):
        store.save("default", "text", "a.pro")


# ================================================================ 가짜 GitHub
TOKEN = "ghp_TopSecretToken_1234567890"


def _sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


class FakeGitHub:
    """GitHub REST API 가운데 template_store가 쓰는 부분만 메모리 안에서 흉내 냅니다."""

    def __init__(self, repo: str = "church/proauto-templates", branch: str = "main", empty: bool = False):
        self.repo = repo
        self.branch = branch
        self.blobs: dict[str, bytes] = {}
        self.trees: dict[str, dict[str, str]] = {}
        self.commits: dict[str, dict] = {}
        self.refs: dict[str, str] = {}
        self.requests: list[dict] = []
        self.force: tuple[int, bytes] | None = None     # 모든 요청에 이 응답을 돌려줌
        self.ref_conflicts = 0                          # 브랜치 옮기기를 이만큼 422로 막음 (그때마다 남의 커밋이 들어옴)
        self._n = 0
        if not empty:
            self.commit_files({"README.md": b"# templates\n"}, "first")

    # ---- git 흉내 ----
    def put_blob(self, data: bytes) -> str:
        sha = _sha1(b"blob %d\0" % len(data) + data)
        self.blobs[sha] = data
        return sha

    def put_tree(self, files: dict[str, str]) -> str:
        sha = _sha1(json.dumps(sorted(files.items())).encode())
        self.trees[sha] = dict(files)
        return sha

    def put_commit(self, tree: str, parents: list[str], message: str) -> str:
        self._n += 1
        sha = _sha1(json.dumps([tree, parents, message, self._n]).encode())
        self.commits[sha] = {"tree": tree, "parents": list(parents), "message": message}
        return sha

    def tree_of(self, ref: str) -> dict[str, str] | None:
        sha = self.refs.get(ref, ref)
        commit = self.commits.get(sha)
        return None if commit is None else self.trees[commit["tree"]]

    def files(self, ref: str | None = None) -> dict[str, bytes]:
        tree = self.tree_of(ref or self.branch) or {}
        return {p: self.blobs[s] for p, s in tree.items()}

    def commit_files(self, changes: dict[str, bytes | None], message: str) -> str:
        """다른 사람이 커밋한 것처럼 브랜치를 바꿉니다 (값이 None이면 지움)."""
        head = self.refs.get(self.branch)
        tree = dict(self.tree_of(head) or {}) if head else {}
        for path, data in changes.items():
            if data is None:
                tree.pop(path, None)
            else:
                tree[path] = self.put_blob(data)
        sha = self.put_commit(self.put_tree(tree), [head] if head else [], message)
        self.refs[self.branch] = sha
        return sha

    # ---- HTTP ----
    def __call__(self, req: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
        url = urllib.parse.urlsplit(req.full_url)
        assert (url.scheme, url.netloc) == ("https", "api.github.com")
        headers = {k.lower(): v for k, v in req.header_items()}
        body = json.loads(req.data) if req.data else None
        path = urllib.parse.unquote(url.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        method = req.get_method()
        self.requests.append({"method": method, "path": path, "query": query, "headers": headers,
                              "body": body, "timeout": timeout, "url": req.full_url})
        if self.force is not None:
            return self.force
        if headers.get("authorization") != f"Bearer {TOKEN}":
            return self._json(401, {"message": "Bad credentials"})
        base = f"/repos/{self.repo}"
        if path != base and not path.startswith(base + "/"):
            return self._json(404, {"message": "Not Found"})
        rest = path[len(base):]
        if method == "GET" and rest == "":
            return self._json(200, {"full_name": self.repo, "private": True, "default_branch": self.branch})
        if method == "GET" and rest.startswith("/contents/"):
            assert headers["accept"] == "application/vnd.github.raw+json"
            tree = self.tree_of(query.get("ref", self.branch))
            file = rest[len("/contents/"):]
            if tree is None or file not in tree:
                return self._json(404, {"message": "Not Found"})
            return 200, self.blobs[tree[file]]
        if method == "GET" and rest.startswith("/git/ref/heads/"):
            if not self.refs:
                return self._json(409, {"message": "Git Repository is empty."})
            name = rest[len("/git/ref/heads/"):]
            if name not in self.refs:
                return self._json(404, {"message": "Not Found"})
            return self._json(200, {"ref": f"refs/heads/{name}",
                                    "object": {"sha": self.refs[name], "type": "commit"}})
        if method == "GET" and rest.startswith("/git/commits/"):
            sha = rest[len("/git/commits/"):]
            if sha not in self.commits:
                return self._json(404, {"message": "Not Found"})
            return self._json(200, {"sha": sha, "tree": {"sha": self.commits[sha]["tree"]}})
        if method == "POST" and rest == "/git/blobs":
            if not self.refs:
                return self._json(409, {"message": "Git Repository is empty."})
            assert body["encoding"] == "base64"
            return self._json(201, {"sha": self.put_blob(base64.b64decode(body["content"]))})
        if method == "POST" and rest == "/git/trees":
            if body["base_tree"] not in self.trees:
                return self._json(422, {"message": "base_tree not found"})
            tree = dict(self.trees[body["base_tree"]])
            for e in body["tree"]:
                assert (e["mode"], e["type"]) == ("100644", "blob")
                if e["sha"] is None:
                    if e["path"] not in tree:
                        return self._json(422, {"message": "path not in tree"})
                    del tree[e["path"]]
                else:
                    assert e["sha"] in self.blobs
                    tree[e["path"]] = e["sha"]
            return self._json(201, {"sha": self.put_tree(tree)})
        if method == "POST" and rest == "/git/commits":
            assert body["tree"] in self.trees and all(p in self.commits for p in body["parents"])
            return self._json(201, {"sha": self.put_commit(body["tree"], body["parents"], body["message"])})
        if method == "PATCH" and rest.startswith("/git/refs/heads/"):
            name = rest[len("/git/refs/heads/"):]
            assert body["force"] is False
            if self.ref_conflicts:
                self.ref_conflicts -= 1
                self.commit_files({"other.txt": f"someone else {self._n}".encode()}, "other")
            new = body["sha"]
            if self.commits[new]["parents"][:1] != [self.refs.get(name)]:
                return self._json(422, {"message": "Update is not a fast forward"})
            self.refs[name] = new
            return self._json(200, {"ref": f"refs/heads/{name}", "object": {"sha": new}})
        return self._json(404, {"message": "Not Found"})

    @staticmethod
    def _json(status: int, doc: dict) -> tuple[int, bytes]:
        return status, json.dumps(doc).encode()

    def count(self, method: str, rest: str) -> int:
        return sum(1 for r in self.requests
                   if r["method"] == method and r["path"].startswith(f"/repos/{self.repo}{rest}"))


@pytest.fixture
def gh():
    return FakeGitHub()


def make_store(fake: FakeGitHub, token: str = TOKEN, **kw) -> ts.GitHubStore:
    kw.setdefault("repo", fake.repo)
    kw.setdefault("branch", fake.branch)
    return ts.GitHubStore(token=token, transport=fake, **kw)


# ================================================================ GitHubStore
def test_github_empty_index(gh):
    store = make_store(gh)
    assert store.kind == "github"
    assert store.list() == {}
    assert store.get("default") is None
    assert store.load("default") is None
    first = gh.requests[0]
    assert first["path"] == f"/repos/{gh.repo}/contents/templates/index.json"
    assert first["query"] == {"ref": "main"}
    assert gh.requests[1]["path"] == f"/repos/{gh.repo}"   # 404면 저장소가 있는지 확인


def test_github_save_list_load(gh, clock):
    store = make_store(gh)
    before = len(gh.commits)
    info = store.save("default", BUNDLE, "내 문서/견본.probundle")
    assert info == ts.Registered("default", "견본.probundle", len(BUNDLE),
                                 hashlib.sha256(BUNDLE).hexdigest(), "2026-12-19T03:40:00Z")
    assert len(gh.commits) == before + 1                  # 커밋 하나
    head = gh.commits[gh.refs["main"]]
    assert head["message"] == "default 견본 등록: 견본.probundle"

    files = gh.files()
    assert files["README.md"] == b"# templates\n"          # 다른 파일은 그대로
    assert files["templates/default.probundle"] == BUNDLE
    index = json.loads(files["templates/index.json"])
    assert index == {"version": 1, "templates": {"default": {
        "filename": "견본.probundle", "size": len(BUNDLE), "sha256": info.sha256,
        "registered_at": "2026-12-19T03:40:00Z", "path": "default.probundle"}}}

    assert store.list() == {"default": info}
    assert store.get("default") == info
    assert store.load("default") == BUNDLE
    assert store.load("adult") is None


def test_github_two_modes_and_reregister(gh, clock):
    store = make_store(gh)
    store.save("default", BUNDLE, "a.probundle")
    adult = store.save("adult", PRO, "b.pro")
    again = store.save("default", b"newer", "c.probundle")
    assert store.list() == {"adult": adult, "default": again}
    assert store.load("default") == b"newer"
    assert store.load("adult") == PRO
    assert again.registered_at == "2026-12-19T03:40:02Z"


def test_github_ext_switch_drops_old_path(gh, clock):
    store = make_store(gh)
    store.save("default", BUNDLE, "a.probundle")
    store.save("default", PRO, "b.Pro")
    files = gh.files()
    assert "templates/default.probundle" not in files
    assert files["templates/default.pro"] == PRO
    tree_req = [r for r in gh.requests if r["method"] == "POST" and r["path"].endswith("/git/trees")][-1]
    assert {"path": "templates/default.probundle", "mode": "100644", "type": "blob", "sha": None} \
        in tree_req["body"]["tree"]
    assert store.load("default") == PRO


def test_github_headers_and_timeouts(gh):
    store = make_store(gh)
    store.save("default", BUNDLE, "a.probundle")
    store.load("default")
    for r in gh.requests:
        h = r["headers"]
        assert h["authorization"] == f"Bearer {TOKEN}"
        assert h["x-github-api-version"] == "2022-11-28"
        assert h["user-agent"] == "proauto-template-store"
        assert h["accept"] in ("application/vnd.github+json", "application/vnd.github.raw+json")
    big_blob = [r for r in gh.requests if r["path"].endswith("/git/blobs")
                and base64.b64decode(r["body"]["content"]) == BUNDLE]
    assert [r["timeout"] for r in big_blob] == [120]
    content_get = [r for r in gh.requests if r["path"].endswith("/contents/templates/default.probundle")]
    assert [r["timeout"] for r in content_get] == [120]
    ref_get = [r for r in gh.requests if "/git/ref/heads/" in r["path"]]
    assert ref_get and all(r["timeout"] == 30 for r in ref_get)


def test_github_token_redirect_safe():
    """토큰은 redirect 때 따라가지 않는 헤더로 붙입니다."""
    seen = {}

    def transport(req, timeout):
        seen["unredirected"] = dict(req.unredirected_hdrs)
        seen["redirected"] = dict(req.headers)
        return 404, b"{}"

    with pytest.raises(ts.StoreError):
        ts.GitHubStore("o/r", TOKEN, transport=transport).list()
    assert seen["unredirected"]["Authorization"] == f"Bearer {TOKEN}"
    assert "Authorization" not in seen["redirected"]


def test_github_token_hidden(gh):
    store = make_store(gh)
    assert TOKEN not in repr(store) and TOKEN not in str(store)
    assert gh.repo in repr(store)


@pytest.mark.parametrize("case, snippet", [
    ("bad_token", "토큰이 틀렸거나"),
    ("forbidden", "Contents"),
    ("no_repo", "찾지 못했어요"),
    ("rate_limit", "한도"),
    ("server", "HTTP 502"),
])
@pytest.mark.parametrize("action", ["list", "save", "load"])
def test_github_error_mapping(gh, case, snippet, action):
    token = TOKEN
    repo = gh.repo
    if case == "bad_token":
        token = "ghp_WrongToken_abcdef"
    elif case == "forbidden":
        gh.force = (403, b'{"message": "Resource not accessible by personal access token"}')
    elif case == "no_repo":
        repo = "church/missing"
    elif case == "rate_limit":
        gh.force = (403, b'{"message": "API rate limit exceeded for user"}')
    else:
        gh.force = (502, b"bad gateway")
    store = make_store(gh, token=token, repo=repo)
    with pytest.raises(ts.StoreError) as e:
        if action == "list":
            store.list()
        elif action == "save":
            store.save("default", BUNDLE, "a.probundle")
        else:
            store.load("default")
    msg = str(e.value)
    assert snippet in msg
    assert token not in msg and TOKEN not in msg
    assert gh.refs["main"] and "templates/default.probundle" not in gh.files()


def test_github_ref_conflict_retried(gh):
    gh.ref_conflicts = 1
    store = make_store(gh)
    store.save("default", BUNDLE, "a.probundle")
    files = gh.files()
    assert files["templates/default.probundle"] == BUNDLE
    assert "other.txt" in files                     # 그사이 들어온 남의 커밋도 살아 있음
    assert gh.count("PATCH", "/git/refs/heads/main") == 2
    assert gh.count("POST", "/git/blobs") == 3      # 큰 파일은 한 번만 올림 (목록만 다시)
    assert store.load("default") == BUNDLE


def test_github_ref_conflict_twice_gives_up(gh):
    gh.ref_conflicts = 2
    store = make_store(gh)
    with pytest.raises(ts.StoreError, match="다시 등록"):
        store.save("default", BUNDLE, "a.probundle")
    assert "templates/default.probundle" not in gh.files()
    assert gh.count("PATCH", "/git/refs/heads/main") == 2


def test_github_empty_repo():
    fake = FakeGitHub(empty=True)
    store = make_store(fake)
    assert store.list() == {}
    with pytest.raises(ts.StoreError, match="README"):
        store.save("default", BUNDLE, "a.probundle")


def test_github_other_branch_and_prefix():
    fake = FakeGitHub(branch="store")
    store = make_store(fake, branch="store", prefix="견본 보관/")
    store.save("adult", PRO, "a.pro")
    assert fake.files()["견본 보관/adult.pro"] == PRO
    assert store.load("adult") == PRO
    urls = [r["url"] for r in fake.requests]
    assert any("/contents/%EA%B2%AC%EB%B3%B8%20%EB%B3%B4%EA%B4%80/adult.pro?ref=store" in u for u in urls)
    assert any(u.endswith("/git/refs/heads/store") for u in urls)


def test_github_load_corrupted(gh):
    store = make_store(gh)
    store.save("default", BUNDLE, "a.probundle")
    sha = gh.tree_of("main")["templates/default.probundle"]
    gh.blobs[sha] = BUNDLE[:-1] + b"?"
    with pytest.raises(ts.StoreError, match="손상"):
        store.load("default")


def test_github_load_missing_file(gh):
    store = make_store(gh)
    store.save("default", BUNDLE, "a.probundle")
    gh.commit_files({"templates/default.probundle": None}, "oops")
    with pytest.raises(ts.StoreError, match="다시 등록"):
        store.load("default")


def test_github_corrupted_index_recovers_on_save(gh):
    gh.commit_files({"templates/index.json": b"<html>not json"}, "broken")
    store = make_store(gh)
    with pytest.raises(ts.StoreError, match="index.json"):
        store.list()
    store.save("adult", PRO, "a.pro")
    assert list(store.list()) == ["adult"]


@pytest.mark.parametrize("exc", [urllib.error.URLError("no route"), TimeoutError("timed out"),
                                 ConnectionResetError()])
def test_github_network_error(exc):
    def transport(req, timeout):
        raise exc

    with pytest.raises(ts.StoreError, match="GitHub에 연결하지 못했어요") as e:
        ts.GitHubStore("church/x", TOKEN, transport=transport).list()
    assert TOKEN not in str(e.value)


def test_github_checks_before_network(gh, monkeypatch):
    store = make_store(gh)
    with pytest.raises(ValueError):
        store.save("Adult", BUNDLE, "a.probundle")
    with pytest.raises(ValueError):
        store.load("../x")
    with pytest.raises(ValueError):
        store.save("adult", BUNDLE, "")
    monkeypatch.setattr(ts, "MAX_BYTES", 10)
    with pytest.raises(ts.StoreError, match="MB"):
        store.save("adult", b"x" * 11, "a.probundle")
    assert gh.requests == []


@pytest.mark.parametrize("repo", ["not a repo", "", "owner", "o/r/x", "../x", "o/.."])
def test_github_bad_repo_setting(gh, repo):
    store = make_store(gh, repo=repo)
    with pytest.raises(ts.StoreError, match="github_repo"):
        store.list()
    assert gh.requests == []


@pytest.mark.parametrize("repo", ["https://github.com/church/proauto-templates.git",
                                  " church/proauto-templates/ ", "github.com/church/proauto-templates"])
def test_github_repo_forms(gh, repo):
    store = make_store(gh, repo=repo)
    assert store.repo == gh.repo
    assert store.list() == {}


def test_default_transport_http_error(monkeypatch):
    def fake_urlopen(req, timeout):
        assert timeout == 7
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, io.BytesIO(b'{"m":1}'))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    req = urllib.request.Request("https://api.github.com/x")
    assert ts._urlopen(req, 7) == (404, b'{"m":1}')


def test_default_transport_ok(monkeypatch):
    class Resp(io.BytesIO):
        status = 200

    def fake_urlopen(req, timeout):
        return Resp(b"hello")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert ts._urlopen(urllib.request.Request("https://api.github.com/x"), 30) == (200, b"hello")


def test_github_uses_default_transport(monkeypatch):
    """transport를 안 주면 urllib.request.urlopen을 씁니다 (여기서는 가짜로 바꿔 네트워크를 쓰지 않음)."""
    fake = FakeGitHub()
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: _FakeResp(*fake(req, timeout)))
    store = ts.GitHubStore(fake.repo, TOKEN)
    assert store.list() == {}


class _FakeResp(io.BytesIO):
    def __init__(self, status, body):
        if status >= 400:
            raise urllib.error.HTTPError("https://api.github.com", status, "err", None, io.BytesIO(body))
        super().__init__(body)
        self.status = status


# ================================================================ 설정
def test_from_settings_local(tmp_path):
    for settings in (None, {}, {"github_repo": "a/b"}, {"github_token": "t"},
                     {"github_repo": "  ", "github_token": "t"}, {"github_repo": "a/b", "github_token": ""},
                     {"github_repo": ["a/b"], "github_token": "t"}, {"password": "x"}):
        store = ts.from_settings(settings, tmp_path / "reg")
        assert isinstance(store, ts.LocalStore), settings
        assert store.root == tmp_path / "reg"


def test_from_settings_github(tmp_path):
    store = ts.from_settings({"github_repo": " church/tpl ", "github_token": TOKEN}, tmp_path)
    assert isinstance(store, ts.GitHubStore)
    assert (store.repo, store._branch, store.prefix) == ("church/tpl", None, "templates")   # 네트워크 안 씀
    assert TOKEN not in repr(store)
    store = ts.from_settings(types.MappingProxyType(
        {"github_repo": "church/tpl", "github_token": TOKEN, "branch": "data", "password": "pw"}), tmp_path)
    assert isinstance(store, ts.GitHubStore) and store.branch == "data"


def test_password_required():
    assert not ts.password_required(None)
    assert not ts.password_required({})
    assert not ts.password_required({"password": ""})
    assert not ts.password_required({"password": None})
    assert ts.password_required({"password": "비밀"})
    assert ts.password_required({"password": 1234})   # TOML에 따옴표 없이 적은 숫자


def test_check_password():
    assert ts.check_password(None, "")
    assert ts.check_password({}, "anything")
    assert ts.check_password({"password": ""}, "x")
    s = {"password": "주일예배1"}
    assert ts.check_password(s, "주일예배1")
    assert ts.check_password(s, unicodedata.normalize("NFD", "주일예배1"))
    assert not ts.check_password(s, "주일예배")
    assert not ts.check_password(s, "")
    assert not ts.check_password(s, None)
    assert ts.check_password({"password": 1234}, "1234")


def test_github_default_branch_from_repo(clock):
    """브랜치를 정하지 않으면 저장소의 기본 브랜치를 씀 (새 저장소가 master인 계정도 있음)."""
    fake = FakeGitHub(branch="master")
    store = ts.GitHubStore(repo=fake.repo, token=TOKEN, transport=fake)
    assert "(기본)" in repr(store) and not fake.requests, "repr은 네트워크를 쓰지 않음"
    assert store.list() == {}
    assert fake.requests[0]["path"] == f"/repos/{fake.repo}"
    assert fake.requests[1]["query"] == {"ref": "master"}
    store.save("adult", BUNDLE, "a.probundle")
    assert store.load("adult") == BUNDLE
    assert store.branch == "master"
    assert sum(r["path"] == f"/repos/{fake.repo}" for r in fake.requests) <= 2   # 한 번 알아내면 기억


def test_github_default_branch_errors():
    fake = FakeGitHub()
    store = ts.GitHubStore(repo="someone/else", token=TOKEN, transport=fake)
    with pytest.raises(ts.StoreError, match="찾지 못했어요"):
        store.list()
    with pytest.raises(ts.StoreError, match="토큰"):
        ts.GitHubStore(repo=fake.repo, token="wrong", transport=fake).list()
