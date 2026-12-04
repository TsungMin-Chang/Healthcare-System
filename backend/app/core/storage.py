"""Encrypted evidence file store (RD-003, DM-010, DM-011).

Files live under `Settings.evidence_dir` (a named Docker volume), outside the database, and are
served only through the authenticated backend. `evidence_file.storage_uri` holds the opaque
relative path returned by `put`; the database never sees the key.

Format: AES-256-GCM in 1 MiB chunks, so large videos never sit in memory whole.

    header = b"ADBEV1" + 7-byte random nonce prefix
    chunk i = AES-GCM(key, nonce = prefix + i (4 bytes) + last flag (1 byte), aad = header)

The chunk counter and the last-chunk flag in the nonce make reordering, dropping or truncating
chunks fail authentication. The SHA-256 of the plaintext (DM-010) is computed on upload and
checked again on every read.
"""

import hashlib
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings

MAGIC = b"ADBEV1"
PREFIX_BYTES = 7
HEADER_BYTES = len(MAGIC) + PREFIX_BYTES
CHUNK_BYTES = 1024 * 1024
TAG_BYTES = 16
SPOOL_BYTES = 8 * 1024 * 1024  # decrypted files larger than this spill to a temporary file


class EvidenceStoreError(Exception):
    """Base class for evidence store failures."""


class StoreNotConfigured(EvidenceStoreError):
    """EVIDENCE_ENCRYPTION_KEY is missing or is not 64 hex characters."""


class FileTooLarge(EvidenceStoreError):
    pass


class EmptyFile(EvidenceStoreError):
    pass


class FileMissing(EvidenceStoreError):
    """The stored file is gone (integrity_status 'missing')."""


class IntegrityMismatch(EvidenceStoreError):
    """The stored file fails decryption or its hash differs from the database (integrity_status 'mismatch')."""


@dataclass(frozen=True)
class StoredFile:
    storage_uri: str
    sha256: str  # hash of the plaintext, taken at upload (DM-010)
    size_bytes: int
    encryption_key_id: str


class EvidenceStore:
    def __init__(self, root: Path, key_hex: str | None, key_id: str) -> None:
        self._root = root
        self._key_id = key_id
        self._key = _parse_key(key_hex)

    @classmethod
    def from_settings(cls, settings: Settings) -> "EvidenceStore":
        key = settings.evidence_encryption_key.get_secret_value() if settings.evidence_encryption_key else None
        return cls(settings.evidence_dir, key, settings.evidence_key_id)

    def put(self, stream: BinaryIO, max_bytes: int) -> StoredFile:
        """Encrypt the stream into a new file. Raises FileTooLarge / EmptyFile (nothing is kept)."""
        aes = AESGCM(self._require_key())
        name = secrets.token_hex(16)
        relative = f"{name[:2]}/{name}.enc"
        target = self._path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")

        prefix = os.urandom(PREFIX_BYTES)
        header = MAGIC + prefix
        digest, size, index = hashlib.sha256(), 0, 0
        try:
            with partial.open("wb") as out:
                out.write(header)
                chunk = _read_exact(stream, CHUNK_BYTES)
                while True:
                    following = _read_exact(stream, CHUNK_BYTES) if len(chunk) == CHUNK_BYTES else b""
                    last = not following
                    size += len(chunk)
                    if size > max_bytes:
                        raise FileTooLarge(f"larger than {max_bytes} bytes")
                    digest.update(chunk)
                    out.write(aes.encrypt(_nonce(prefix, index, last), chunk, header))
                    if last:
                        break
                    chunk, index = following, index + 1
            if size == 0:
                raise EmptyFile("the file is empty")
            os.replace(partial, target)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return StoredFile(relative, digest.hexdigest(), size, self._key_id)

    def open_verified(self, storage_uri: str, expected_sha256: str, key_id: str) -> BinaryIO:
        """Decrypt into a temporary file and re-check the SHA-256 (DM-010) before anything is served."""
        if key_id != self._key_id:
            raise StoreNotConfigured(f"no key loaded for key id {key_id!r}")
        aes = AESGCM(self._require_key())
        path = self._path(storage_uri)
        if not path.is_file():
            raise FileMissing(storage_uri)

        plain: BinaryIO = SpooledTemporaryFile(max_size=SPOOL_BYTES)  # type: ignore[assignment]
        digest = hashlib.sha256()
        try:
            with path.open("rb") as source:
                header = source.read(HEADER_BYTES)
                if len(header) != HEADER_BYTES or not header.startswith(MAGIC):
                    raise IntegrityMismatch("not an evidence file")
                prefix = header[len(MAGIC):]
                body = path.stat().st_size - HEADER_BYTES
                sealed = CHUNK_BYTES + TAG_BYTES
                chunks = max(1, -(-body // sealed))
                for index in range(chunks):
                    data = source.read(sealed)
                    try:
                        chunk = aes.decrypt(_nonce(prefix, index, index == chunks - 1), data, header)
                    except InvalidTag as exc:
                        raise IntegrityMismatch("the encrypted file was altered") from exc
                    digest.update(chunk)
                    plain.write(chunk)
            if digest.hexdigest() != expected_sha256:
                raise IntegrityMismatch("SHA-256 differs from the recorded hash")
        except BaseException:
            plain.close()
            raise
        plain.seek(0)
        return plain

    def delete(self, storage_uri: str) -> None:
        """Remove a stored file (failed uploads; DM-004 destruction)."""
        self._path(storage_uri).unlink(missing_ok=True)

    def key_problem(self) -> bool:
        """True when no valid key is configured (checked at startup to warn early)."""
        return self._key is None

    # ---------------------------------------------------------------- helpers
    def _require_key(self) -> bytes:
        if self._key is None:
            raise StoreNotConfigured("EVIDENCE_ENCRYPTION_KEY must be 64 hex characters")
        return self._key

    def _path(self, storage_uri: str) -> Path:
        root = self._root.resolve()
        path = (root / storage_uri).resolve()
        if not path.is_relative_to(root):
            raise EvidenceStoreError(f"storage path outside the evidence store: {storage_uri!r}")
        return path


def _parse_key(key_hex: str | None) -> bytes | None:
    try:
        key = bytes.fromhex(key_hex or "")
    except ValueError:
        return None
    return key if len(key) == 32 else None


def _nonce(prefix: bytes, index: int, last: bool) -> bytes:
    return prefix + index.to_bytes(4, "big") + (b"\x01" if last else b"\x00")


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    parts, remaining = [], size
    while remaining:
        part = stream.read(remaining)
        if not part:
            break
        parts.append(part)
        remaining -= len(part)
    return b"".join(parts)
