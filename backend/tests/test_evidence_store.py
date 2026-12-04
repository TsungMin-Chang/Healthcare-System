"""Encrypted evidence store (RD-003, DM-010, DM-011). No database needed."""

import hashlib
import io
import os

import pytest

from app.core import storage
from app.core.storage import EmptyFile, EvidenceStore, FileMissing, FileTooLarge, IntegrityMismatch, StoreNotConfigured

KEY = "0f" * 32


@pytest.fixture
def small_chunks(monkeypatch: pytest.MonkeyPatch) -> int:
    """Use 16-byte chunks so short inputs exercise the multi-chunk format."""
    monkeypatch.setattr(storage, "CHUNK_BYTES", 16)
    return 16


@pytest.fixture
def store(tmp_path) -> EvidenceStore:
    return EvidenceStore(tmp_path, KEY, "k1")


@pytest.mark.parametrize("size", [1, 15, 16, 17, 32, 33, 100])
def test_round_trip_keeps_bytes_and_hash(store: EvidenceStore, small_chunks: int, size: int) -> None:
    data = os.urandom(size)
    stored = store.put(io.BytesIO(data), max_bytes=1000)

    assert stored.sha256 == hashlib.sha256(data).hexdigest()
    assert stored.size_bytes == size
    with store.open_verified(stored.storage_uri, stored.sha256, "k1") as plain:
        assert plain.read() == data


def test_file_on_disk_is_encrypted(store: EvidenceStore, tmp_path) -> None:
    data = b"patient video frame " * 100
    stored = store.put(io.BytesIO(data), max_bytes=10_000)

    on_disk = (tmp_path / stored.storage_uri).read_bytes()
    assert b"patient video frame" not in on_disk
    assert not list(tmp_path.rglob("*.part"))


def test_tampering_is_detected(store: EvidenceStore, tmp_path) -> None:
    stored = store.put(io.BytesIO(b"x" * 100), max_bytes=1000)
    path = tmp_path / stored.storage_uri
    raw = bytearray(path.read_bytes())
    raw[-1] ^= 0x01
    path.write_bytes(bytes(raw))

    with pytest.raises(IntegrityMismatch):
        store.open_verified(stored.storage_uri, stored.sha256, "k1")


def test_dropping_the_last_chunk_is_detected(store: EvidenceStore, small_chunks: int, tmp_path) -> None:
    stored = store.put(io.BytesIO(b"y" * 40), max_bytes=1000)  # chunks of 16 + 16 + 8 bytes
    path = tmp_path / stored.storage_uri
    raw = path.read_bytes()
    path.write_bytes(raw[: -(8 + storage.TAG_BYTES)])

    with pytest.raises(IntegrityMismatch):
        store.open_verified(stored.storage_uri, stored.sha256, "k1")


def test_hash_mismatch_is_detected(store: EvidenceStore) -> None:
    stored = store.put(io.BytesIO(b"z" * 10), max_bytes=1000)
    with pytest.raises(IntegrityMismatch):
        store.open_verified(stored.storage_uri, "0" * 64, "k1")


def test_missing_file(store: EvidenceStore) -> None:
    stored = store.put(io.BytesIO(b"z" * 10), max_bytes=1000)
    store.delete(stored.storage_uri)
    with pytest.raises(FileMissing):
        store.open_verified(stored.storage_uri, stored.sha256, "k1")


def test_limits_and_configuration(store: EvidenceStore, tmp_path) -> None:
    with pytest.raises(FileTooLarge):
        store.put(io.BytesIO(b"a" * 11), max_bytes=10)
    with pytest.raises(EmptyFile):
        store.put(io.BytesIO(b""), max_bytes=10)
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]  # nothing left behind

    with pytest.raises(StoreNotConfigured):
        EvidenceStore(tmp_path, "change-me", "k1").put(io.BytesIO(b"a"), max_bytes=10)
    with pytest.raises(StoreNotConfigured):
        stored = store.put(io.BytesIO(b"a"), max_bytes=10)
        store.open_verified(stored.storage_uri, stored.sha256, "another-key")
