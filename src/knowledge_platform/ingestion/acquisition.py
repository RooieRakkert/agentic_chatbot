"""Get a source file's bytes and check them before anything else touches them."""

import hashlib
import urllib.request
from pathlib import Path

from knowledge_platform.contracts import BlobStore, SourceSpec


class SourceError(Exception):
    """The source file could not be fetched or failed validation. Message is for humans."""


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob_key(sha256: str) -> str:
    """Content-addressed key: the same bytes are stored once, whatever source they came from."""
    return f"sha256/{sha256}"


def quarantine_key(sha256: str) -> str:
    return f"quarantine/{sha256}"


def acquire(
    source: SourceSpec, domain_dir: Path, blobs: BlobStore, *, max_bytes: int, timeout: float
) -> bytes:
    """Bytes of a source: from the blob store if pinned and stored, else the pack, else the web."""
    if source.sha256 and blobs.exists(blob_key(source.sha256)):
        return blobs.get(blob_key(source.sha256))
    if source.path is not None:
        return (domain_dir / source.path).read_bytes()
    assert source.download_url is not None  # guaranteed by SourceSpec validation
    return download(str(source.download_url), max_bytes=max_bytes, timeout=timeout)


def download(url: str, *, max_bytes: int, timeout: float) -> bytes:
    if not url.startswith("https://"):
        raise SourceError(f"refusing non-HTTPS download: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "knowledge-platform-ingest"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data: bytes = response.read(max_bytes + 1)
    except OSError as exc:  # URLError, timeouts and HTTP errors are all OSErrors
        raise SourceError(f"download failed: {url}: {exc}") from exc
    if len(data) > max_bytes:
        raise SourceError(f"download larger than the {max_bytes} byte limit: {url}")
    return data


def validate(data: bytes, source: SourceSpec, *, max_bytes: int) -> str:
    """Generic checks (the parser checks the file type). Returns the SHA-256."""
    if not data:
        raise SourceError(f"source '{source.id}' is empty")
    if len(data) > max_bytes:
        raise SourceError(f"source '{source.id}' is larger than the {max_bytes} byte limit")
    sha = sha256_of(data)
    if source.sha256 is not None and sha != source.sha256:
        raise SourceError(
            f"source '{source.id}' changed: expected sha256 {source.sha256}, got {sha}. "
            "If the publisher released a new version, add it as a new source entry."
        )
    return sha
