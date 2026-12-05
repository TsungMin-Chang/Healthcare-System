"""Encrypted evidence file store (RD-003, DM-010, DM-011).

Files live under `Settings.evidence_dir` (a named Docker volume), outside the database,
encrypted at rest (e.g. AES-256-GCM, key referenced by `evidence_file.encryption_key_id`),
and are served only through the authenticated backend. `evidence_file.storage_uri` stores
the opaque path returned by `put`.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


@dataclass(frozen=True)
class StoredFile:
    storage_uri: str
    sha256: str  # hash of the plaintext, taken at upload (DM-010)
    size_bytes: int
    encryption_key_id: str


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def put(self, stream: BinaryIO, max_bytes: int) -> StoredFile:
        raise NotImplementedError

    def open_verified(self, storage_uri: str, expected_sha256: str) -> BinaryIO:
        """Decrypt, re-hash, and raise on mismatch (the caller marks the file `mismatch`)."""
        raise NotImplementedError

    def delete(self, storage_uri: str) -> None:
        """DM-004: remove the file so it cannot be recovered through the application."""
        root = self._root.resolve()
        path = (root / storage_uri).resolve()
        if root not in path.parents:
            raise ValueError(f"storage_uri is outside the evidence store: {storage_uri}")
        path.unlink(missing_ok=True)
