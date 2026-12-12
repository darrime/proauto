"""ProPresenter 번들(.probundle) 읽기와 쓰기.

번들은 ZIP 파일입니다. 안에 .pro 하나와 미디어 파일(배경 이미지 등)이 들어 있습니다.
ProPresenter가 내보낸 번들은 ZIP64 끝 레코드의 중앙 디렉터리 크기가 98바이트 어긋나 있어
Python zipfile이 열지 못하므로, 그 경우 중앙 디렉터리를 직접 읽습니다.
쓸 때는 표준 ZIP으로 쓰고, 미디어를 먼저, .pro를 마지막에 넣습니다(ProPresenter와 같은 순서).
"""
from __future__ import annotations

import io
import struct
import time
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path


class BundleError(Exception):
    pass


@dataclass
class Bundle:
    pro_name: str                     # 번들 안 .pro 파일 이름 (NFC)
    pro_bytes: bytes
    media: dict[str, bytes] = field(default_factory=dict)  # 번들 안 경로(arcname, NFC) → 내용


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _fix_name(info: zipfile.ZipInfo) -> str:
    """UTF-8 표시 없이 UTF-8로 저장된 이름(macOS가 흔히 이렇게 씀)을 바로잡습니다."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def _entries_zipfile(data: bytes) -> list[tuple[str, bytes]]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [(_fix_name(i), z.read(i)) for i in z.infolist() if not i.is_dir()]


def _entries_manual(data: bytes) -> list[tuple[str, bytes]]:
    eocd = data.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise BundleError("번들 파일이 ZIP 형식이 아닙니다")
    z64 = data.rfind(b"PK\x06\x06", 0, eocd)
    if z64 >= 0:
        _size, cd_off = struct.unpack_from("<QQ", data, z64 + 40)
    else:
        _size, cd_off = struct.unpack_from("<II", data, eocd + 12)
    start = data.find(b"PK\x01\x02", max(0, cd_off - 256))
    if start < 0:
        raise BundleError("번들의 파일 목록을 찾지 못했습니다")
    p = start
    out = []
    while data[p:p + 4] == b"PK\x01\x02":
        (_v, _vn, flag, method, _t, _d, _crc, csz, usz, nlen, xlen, clen,
         _disk, _ia, _ea, lho) = struct.unpack_from("<HHHHHHIIIHHHHHII", data, p + 4)
        raw_name = data[p + 46:p + 46 + nlen]
        extra = data[p + 46 + nlen:p + 46 + nlen + xlen]
        q = 0
        while q + 4 <= len(extra):
            hid, hsz = struct.unpack_from("<HH", extra, q)
            body = extra[q + 4:q + 4 + hsz]
            if hid == 1:
                k = 0
                if usz == 0xFFFFFFFF:
                    usz = struct.unpack_from("<Q", body, k)[0]; k += 8
                if csz == 0xFFFFFFFF:
                    csz = struct.unpack_from("<Q", body, k)[0]; k += 8
                if lho == 0xFFFFFFFF:
                    lho = struct.unpack_from("<Q", body, k)[0]; k += 8
            q += 4 + hsz
        try:
            name = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            name = raw_name.decode("cp437", "replace")
        if data[lho:lho + 4] != b"PK\x03\x04":
            raise BundleError(f"번들 안 파일 위치가 맞지 않습니다: {name}")
        ln, lx = struct.unpack_from("<HH", data, lho + 26)
        s = lho + 30 + ln + lx
        raw = data[s:s + csz]
        if method == 0:
            blob = raw
        elif method == 8:
            blob = zlib.decompress(raw, -15)
        else:
            raise BundleError(f"지원하지 않는 압축 방식({method}): {name}")
        if not name.endswith("/"):
            out.append((name, blob))
        p += 46 + nlen + xlen + clen
    return out


def read_bundle(path: str | Path) -> Bundle:
    return read_bundle_bytes(Path(path).read_bytes())


def read_template(data: bytes, filename: str) -> Bundle:
    """견본 파일 내용 → Bundle. .probundle(ZIP)이면 미디어까지, .pro면 프로젝트 파일만(미디어 없음)."""
    if data[:2] == b"PK":
        return read_bundle_bytes(data)
    if filename.lower().endswith(".pro"):
        return Bundle(pro_name=_nfc(Path(filename).name), pro_bytes=data, media={})
    raise BundleError("견본은 ProPresenter에서 내보낸 .probundle 또는 .pro 파일이어야 합니다")


def read_bundle_bytes(data: bytes) -> Bundle:
    try:
        entries = _entries_zipfile(data)
    except zipfile.BadZipFile:
        entries = _entries_manual(data)
    pro = [(n, b) for n, b in entries if n.lower().endswith(".pro")]
    if len(pro) != 1:
        raise BundleError(f"번들 안에 .pro 파일이 {len(pro)}개 있습니다 (1개여야 함)")
    pro_name, pro_bytes = pro[0]
    media = {_nfc(n): b for n, b in entries if not n.lower().endswith(".pro")}
    return Bundle(pro_name=_nfc(pro_name.rsplit("/", 1)[-1]), pro_bytes=pro_bytes, media=media)


def write_bundle(path: str | Path, bundle: Bundle) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
        for arcname, blob in bundle.media.items():
            z.writestr(_zipinfo(arcname), blob)
        z.writestr(_zipinfo(_nfc(bundle.pro_name)), bundle.pro_bytes)
    tmp.replace(path)


def _zipinfo(name: str) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(name, date_time=time.localtime()[:6])
    zi.compress_type = zipfile.ZIP_STORED
    zi.create_system = 3  # Unix, like ProPresenter on macOS
    zi.external_attr = 0o644 << 16
    return zi
