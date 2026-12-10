from __future__ import annotations

from pathlib import Path

import pytest

from retailflow.azure_storage import AdlsGen2Store, sync_pipeline_outputs
from retailflow.config import Settings


class FakeFileClient:
    def __init__(self, path, storage):
        self.path = path
        self.storage = storage

    def upload_data(self, stream, overwrite=True):
        if not overwrite and self.path in self.storage:
            raise FileExistsError(self.path)
        self.storage[self.path] = stream.read()


class FakeDirectoryClient:
    def create_directory(self):
        return None


class FakeFilesystem:
    def __init__(self):
        self.storage = {}
        self.directories = []

    def get_directory_client(self, path):
        self.directories.append(path)
        return FakeDirectoryClient()

    def get_file_client(self, path):
        return FakeFileClient(path, self.storage)


def test_upload_directory_preserves_relative_paths_and_bytes(tmp_path):
    root = tmp_path / "bronze"
    nested = root / "batch_id=abc"
    nested.mkdir(parents=True)
    (nested / "part-000.parquet").write_bytes(b"parquet-bytes")
    filesystem = FakeFilesystem()
    store = AdlsGen2Store(filesystem)

    uploaded = store.upload_directory(root, "retailflow/bronze")

    assert uploaded == ["retailflow/bronze/batch_id=abc/part-000.parquet"]
    assert filesystem.storage[uploaded[0]] == b"parquet-bytes"
    assert filesystem.directories == ["retailflow", "retailflow/bronze", "retailflow/bronze/batch_id=abc"]


def test_upload_file_rejects_path_traversal(tmp_path):
    source = tmp_path / "data.parquet"
    source.write_bytes(b"data")
    store = AdlsGen2Store(FakeFilesystem())

    with pytest.raises(ValueError, match="Unsafe ADLS path"):
        store.upload_file(source, "../outside/data.parquet")


def test_sync_pipeline_outputs_uploads_layers_and_manifests(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    (settings.bronze_dir / "batch_id=abc").mkdir(parents=True)
    (settings.bronze_dir / "batch_id=abc" / "part.parquet").write_bytes(b"bronze")
    (settings.silver_dir / "_batch_id=abc").mkdir(parents=True)
    (settings.silver_dir / "_batch_id=abc" / "part.parquet").write_bytes(b"silver")
    (settings.quarantine_dir / "_batch_id=abc").mkdir(parents=True)
    (settings.quarantine_dir / "_batch_id=abc" / "part.parquet").write_bytes(b"quarantine")
    (settings.gold_dir / "fact_sales").mkdir(parents=True)
    (settings.gold_dir / "fact_sales" / "part.parquet").write_bytes(b"gold")
    settings.manifest_path.write_text('{"batch_id":"abc"}\n', encoding="utf-8")
    (settings.manifest_path.parent / "runs.jsonl").write_text('{"rows_valid":1}\n', encoding="utf-8")

    filesystem = FakeFilesystem()
    uploaded = sync_pipeline_outputs(settings, AdlsGen2Store(filesystem))

    assert len(uploaded) == 6
    assert "retailflow/bronze/batch_id=abc/part.parquet" in uploaded
    assert "retailflow/silver/valid/_batch_id=abc/part.parquet" in uploaded
    assert "retailflow/silver/quarantine/_batch_id=abc/part.parquet" in uploaded
    assert "retailflow/_manifest/batches.jsonl" in uploaded
    assert "retailflow/_manifest/runs.jsonl" in uploaded


def test_from_environment_requires_account_and_filesystem(monkeypatch):
    monkeypatch.delenv("RETAILFLOW_ADLS_ACCOUNT_URL", raising=False)
    monkeypatch.delenv("RETAILFLOW_ADLS_FILESYSTEM", raising=False)

    with pytest.raises(RuntimeError, match="RETAILFLOW_ADLS_ACCOUNT_URL"):
        AdlsGen2Store.from_environment()
