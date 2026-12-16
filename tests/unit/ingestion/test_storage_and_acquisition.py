from pathlib import Path
from typing import Any

import pytest

from knowledge_platform.contracts import SourceSpec
from knowledge_platform.ingestion import acquisition
from knowledge_platform.ingestion.acquisition import SourceError, acquire, blob_key, validate
from knowledge_platform.storage import LocalBlobStore
from knowledge_platform.storage.local import BlobExistsError

SOURCE: dict[str, Any] = {
    "id": "v1",
    "document": "doc",
    "title": "Doc",
    "url": "https://example.org/doc",
    "path": "doc.txt",
    "version_label": "1",
    "valid_from": "2025-01-01",
}
DATA = b"hello"
DATA_SHA = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"


def test_blob_store_is_write_once(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    store.put("sha256/abc", DATA)
    store.put("sha256/abc", DATA)  # same bytes: fine
    assert store.get("sha256/abc") == DATA
    assert store.exists("sha256/abc")
    with pytest.raises(BlobExistsError):
        store.put("sha256/abc", b"other")


def test_blob_keys_cannot_escape_the_store(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="escapes"):
        LocalBlobStore(tmp_path / "blobs").put("../outside", DATA)


def test_validate_returns_checksum() -> None:
    assert validate(DATA, SourceSpec(**SOURCE), max_bytes=100) == DATA_SHA


@pytest.mark.parametrize(
    ("data", "pinned", "error"),
    [
        (b"", None, "is empty"),
        (b"x" * 101, None, "larger than"),
        (DATA, "0" * 64, "changed"),
    ],
)
def test_validate_rejects(data: bytes, pinned: str | None, error: str) -> None:
    source = SourceSpec(**SOURCE, sha256=pinned)
    with pytest.raises(SourceError, match=error):
        validate(data, source, max_bytes=100)


def test_acquire_prefers_the_stored_blob(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    store.put(blob_key(DATA_SHA), DATA)
    source = SourceSpec(**SOURCE, sha256=DATA_SHA)  # its pack file does not even exist
    assert acquire(source, tmp_path / "pack", store, max_bytes=100, timeout=1) == DATA


def test_acquire_reads_file_from_pack(tmp_path: Path) -> None:
    (tmp_path / "doc.txt").write_bytes(DATA)
    store = LocalBlobStore(tmp_path / "blobs")
    assert acquire(SourceSpec(**SOURCE), tmp_path, store, max_bytes=100, timeout=1) == DATA


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self, limit: int) -> bytes:
        return self.body[:limit]

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        pass


def test_download_enforces_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        acquisition.urllib.request, "urlopen", lambda *a, **k: FakeResponse(b"x" * 11)
    )
    assert acquisition.download("https://example.org/f", max_bytes=11, timeout=1) == b"x" * 11
    with pytest.raises(SourceError, match="larger than"):
        acquisition.download("https://example.org/f", max_bytes=10, timeout=1)


def test_download_refuses_plain_http() -> None:
    with pytest.raises(SourceError, match="non-HTTPS"):
        acquisition.download("http://example.org/f", max_bytes=10, timeout=1)


def test_download_failure_is_a_source_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise TimeoutError("timed out")

    monkeypatch.setattr(acquisition.urllib.request, "urlopen", fail)
    with pytest.raises(SourceError, match="download failed"):
        acquisition.download("https://example.org/f", max_bytes=10, timeout=1)
