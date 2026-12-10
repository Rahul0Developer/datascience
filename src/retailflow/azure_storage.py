"""Optional Azure Data Lake Storage Gen2 output adapter.

Install with: python -m pip install -e ".[azure]"

Authentication uses Azure Identity's DefaultAzureCredential chain. No secrets
are stored in this repository or accepted as hard-coded source arguments.
"""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath


class AdlsGen2Store:
    """Small upload adapter around an Azure Data Lake filesystem client."""

    def __init__(self, filesystem_client):
        self._filesystem = filesystem_client

    @classmethod
    def from_environment(cls) -> "AdlsGen2Store":
        account_url = os.environ.get("RETAILFLOW_ADLS_ACCOUNT_URL", "").strip()
        filesystem_name = os.environ.get("RETAILFLOW_ADLS_FILESYSTEM", "").strip()
        if not account_url or not filesystem_name:
            raise RuntimeError(
                "Set RETAILFLOW_ADLS_ACCOUNT_URL and RETAILFLOW_ADLS_FILESYSTEM "
                "before using --sync-adls."
            )
        try:
            from azure.core.exceptions import ResourceExistsError
            from azure.identity import DefaultAzureCredential
            from azure.storage.filedatalake import DataLakeServiceClient
        except ImportError as exc:
            raise RuntimeError(
                "Azure support is optional. Install it with python -m pip install -e .[azure]."
            ) from exc

        service = DataLakeServiceClient(
            account_url=account_url,
            credential=DefaultAzureCredential(),
        )
        store = cls(service.get_file_system_client(filesystem_name))
        store._resource_exists_error = ResourceExistsError
        return store

    @staticmethod
    def _safe_remote_path(remote_path: str) -> PurePosixPath:
        path = PurePosixPath(remote_path)
        if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
            raise ValueError(f"Unsafe ADLS path: {remote_path!r}")
        return path

    def upload_file(self, local_file: str | Path, remote_path: str, *, overwrite: bool = True) -> str:
        source = Path(local_file)
        if not source.is_file() or source.is_symlink():
            raise FileNotFoundError(f"Expected a regular local file: {source}")

        remote = self._safe_remote_path(remote_path)
        parents = remote.parts[:-1]
        for end in range(1, len(parents) + 1):
            directory = PurePosixPath(*parents[:end]).as_posix()
            client = self._filesystem.get_directory_client(directory)
            try:
                client.create_directory()
            except Exception as exc:
                exists_error = getattr(self, "_resource_exists_error", None)
                if exists_error is None or not isinstance(exc, exists_error):
                    raise

        file_client = self._filesystem.get_file_client(remote.as_posix())
        with source.open("rb") as stream:
            file_client.upload_data(stream, overwrite=overwrite)
        return remote.as_posix()

    def upload_directory(self, local_root: str | Path, remote_prefix: str) -> list[str]:
        root = Path(local_root).resolve()
        if not root.is_dir():
            raise NotADirectoryError(f"Local output directory not found: {root}")
        prefix = self._safe_remote_path(remote_prefix)
        uploaded: list[str] = []
        for source in sorted(root.rglob("*")):
            if source.is_symlink() or not source.is_file():
                continue
            relative = source.relative_to(root).as_posix()
            remote = (prefix / relative).as_posix()
            uploaded.append(self.upload_file(source, remote))
        return uploaded


def sync_pipeline_outputs(settings, store: AdlsGen2Store | None = None) -> list[str]:
    """Upload pipeline Parquet layers and manifests under the configured prefix."""
    store = store or AdlsGen2Store.from_environment()
    prefix = os.environ.get("RETAILFLOW_ADLS_PREFIX", "retailflow").strip() or "retailflow"
    base = AdlsGen2Store._safe_remote_path(prefix)
    uploaded: list[str] = []

    for local_dir, layer in (
        (settings.bronze_dir, "bronze"),
        (settings.silver_dir, "silver/valid"),
        (settings.quarantine_dir, "silver/quarantine"),
        (settings.gold_dir, "gold"),
    ):
        if Path(local_dir).exists():
            uploaded.extend(store.upload_directory(local_dir, (base / layer).as_posix()))

    for local_file, remote_name in (
        (settings.manifest_path, "_manifest/batches.jsonl"),
        (Path(settings.manifest_path).parent / "runs.jsonl", "_manifest/runs.jsonl"),
    ):
        if Path(local_file).is_file():
            uploaded.append(store.upload_file(local_file, (base / remote_name).as_posix()))
    return uploaded
