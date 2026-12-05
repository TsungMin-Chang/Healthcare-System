"""Encrypted evidence file store (RD-003, DM-010, DM-011).

Files live under `Settings.evidence_dir` (a named Docker volume), outside the database,
encrypted at rest with AES-256-GCM, and are served only through the authenticated backend.
`evidence_file.storage_uri` stores the opaque path returned by `put`, and
`evidence_file.encryption_key_id` names the key used.

On disk each file is: 12-byte nonce + ciphertext + 16-byte GCM tag.
The key is derived (HKDF-SHA256) from the server secret and the key id, so it is never
stored next to the files.
"""

import hashlib
import io
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CURRENT_KEY_ID = "k1"
NONCE_BYTES = 12


class EvidenceMissing(Exception):
    """The stored file does not exist (integrity_status 'missing')."""


class EvidenceMismatch(Exception):
    """The file was changed: decryption failed or the hash differs (integrity_status 'mismatch')."""

    def __init__(self, actual_sha256: str | None) -> None:
        super().__init__("evidence file does not match its SHA-256 hash")
        self.actual_sha256 = actual_sha256


class EvidenceTooLarge(Exception):
    """The upload is bigger than Settings.evidence_max_bytes."""


@dataclass(frozen=True)
class StoredFile:
    storage_uri: str
    sha256: str  # hash of the plaintext, taken at upload (DM-010)
    size_bytes: int
    encryption_key_id: str


class EvidenceStore:
    def __init__(self, root: Path, secret: str | None = None) -> None:
        self._root = root
        self._secret = secret

    # ------------------------------------------------------------ helpers
    def _key(self, key_id: str) -> bytes:
        if not self._secret:
            raise RuntimeError("EvidenceStore needs a secret to encrypt or decrypt")
        hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=f"evidence-file:{key_id}".encode())
        return hkdf.derive(self._secret.encode())

    def _path(self, storage_uri: str) -> Path:
        root = self._root.resolve()
        path = (root / storage_uri).resolve()
        if root not in path.parents:
            raise ValueError(f"storage_uri is outside the evidence store: {storage_uri}")
        return path

    # ------------------------------------------------------------ write (DM-010, DM-011)
    def put(self, stream: BinaryIO, max_bytes: int) -> StoredFile:
        """Hash the plaintext, encrypt it with AES-256-GCM and write it under a random name."""
        data = stream.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise EvidenceTooLarge(f"file is larger than {max_bytes} bytes")
        sha256 = hashlib.sha256(data).hexdigest()
        nonce = os.urandom(NONCE_BYTES)
        ciphertext = AESGCM(self._key(CURRENT_KEY_ID)).encrypt(nonce, data, None)

        storage_uri = f"{uuid.uuid4().hex}.enc"
        path = self._path(storage_uri)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(nonce + ciphertext)
        return StoredFile(storage_uri, sha256, len(data), CURRENT_KEY_ID)

    # ------------------------------------------------------------ read (DM-010, DM-011)
    def read_verified(self, storage_uri: str, key_id: str, expected_sha256: str) -> bytes:
        """Decrypt and re-hash. Raises EvidenceMissing or EvidenceMismatch."""
        path = self._path(storage_uri)
        if not path.is_file():
            raise EvidenceMissing(storage_uri)
        blob = path.read_bytes()
        try:
            data = AESGCM(self._key(key_id)).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], None)
        except (InvalidTag, ValueError):
            raise EvidenceMismatch(None) from None  # the encrypted bytes were changed
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected_sha256:
            raise EvidenceMismatch(actual)
        return data

    def open_verified(self, storage_uri: str, key_id: str, expected_sha256: str) -> BinaryIO:
        """Same as read_verified, as a stream (for the download route)."""
        return io.BytesIO(self.read_verified(storage_uri, key_id, expected_sha256))

    # ------------------------------------------------------------ delete (DM-004)
    def delete(self, storage_uri: str) -> None:
        """DM-004: remove the file so it cannot be recovered through the application."""
        self._path(storage_uri).unlink(missing_ok=True)