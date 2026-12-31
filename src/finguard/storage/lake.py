"""Lake storage interface. Pipeline code depends on LakeStorage, never on a file system.

DeltaLake works for local paths and, through storage_options, for Azure Data Lake Storage
URIs (abfss://). Only the local form has been executed in this project.
"""
from __future__ import annotations

import os
from typing import Protocol

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake


class LakeStorage(Protocol):
    def exists(self, uri: str) -> bool: ...
    def replace_batch(self, uri: str, table: pa.Table, batch_id: str) -> None: ...
    def files(self, uri: str) -> list[str]: ...


class DeltaLakeStorage:
    def __init__(self, storage_options: dict[str, str] | None = None):
        self.options = storage_options

    def exists(self, uri: str) -> bool:
        return DeltaTable.is_deltatable(uri, storage_options=self.options)

    def table(self, uri: str) -> DeltaTable:
        return DeltaTable(uri, storage_options=self.options)

    def replace_batch(self, uri: str, table: pa.Table, batch_id: str) -> None:
        """Atomically make `table` the only content for `batch_id`.

        This is what makes retries safe: writing the same batch twice leaves one copy.
        """
        if not self.exists(uri):
            if "://" not in uri:
                os.makedirs(uri, exist_ok=True)
            write_deltalake(uri, table, mode="append", storage_options=self.options)
            return
        write_deltalake(
            uri, table, mode="overwrite", predicate=f"_batch_id = '{batch_id}'",
            schema_mode="merge", storage_options=self.options,
        )

    def files(self, uri: str) -> list[str]:
        if not self.exists(uri):
            return []
        return sorted(self.table(uri).file_uris())


def lake_for(environment: str) -> DeltaLakeStorage:
    if environment == "azure":
        account = os.environ.get("AZURE_STORAGE_ACCOUNT_NAME")
        if not account:
            raise RuntimeError("AZURE_STORAGE_ACCOUNT_NAME must be set for environment=azure")
        return DeltaLakeStorage({"azure_storage_account_name": account, "azure_use_azure_cli": "true"})
    return DeltaLakeStorage()


def scan_sql(files: list[str]) -> str:
    """DuckDB table expression over an explicit list of Parquet files from a Delta snapshot."""
    listing = ", ".join("'" + f.replace("'", "''") + "'" for f in files)
    return f"read_parquet([{listing}], union_by_name=true)"
