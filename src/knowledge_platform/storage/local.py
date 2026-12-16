"""A BlobStore on the local disk. MinIO/S3 can replace it later behind the same protocol."""

from pathlib import Path


class BlobExistsError(FileExistsError):
    """A different blob is already stored under this key (blobs are write-once)."""


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError(f"blob key escapes the store: {key!r}")
        return path

    def put(self, key: str, data: bytes) -> None:
        """Store `data` once. Storing the same bytes again is a no-op; other bytes are an error."""
        path = self._path(key)
        if path.exists():
            if path.read_bytes() != data:
                raise BlobExistsError(f"blob {key!r} already exists with other content")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(path)  # atomic: readers never see half a file

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()
