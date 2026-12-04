# Copyright 2026 Shisa AI
# SPDX-License-Identifier: Apache-2.0

"""Secret-safe cache primitives for answer and judge model calls."""

from __future__ import annotations

import hashlib
import json
import mo_dbapi as sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class LlmCacheConfig:
    enabled: bool
    path: Path
    namespace: str


@dataclass(frozen=True)
class LlmCacheKey:
    key: str
    task_type: str
    provider: str
    model: str
    prompt_hash: str
    input_hash: str


class LlmCache(Protocol):
    def get(self, key: LlmCacheKey) -> dict[str, Any] | None: ...

    def set(self, key: LlmCacheKey, value: dict[str, Any]) -> None: ...


class NullLlmCache:
    """Disabled cache implementation."""

    def get(self, key: LlmCacheKey) -> dict[str, Any] | None:
        return None

    def set(self, key: LlmCacheKey, value: dict[str, Any]) -> None:
        return None


class SqliteLlmCache:
    """SQLite cache that stores hashes and response payloads only."""

    def __init__(self, config: LlmCacheConfig) -> None:
        self._config = config
        self._config.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS llm_cache (
                    namespace TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_hash TEXT NOT NULL,
                    input_hash TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (namespace, cache_key)
                )
                """
            )

    def get(self, key: LlmCacheKey) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT value_json
                FROM llm_cache
                WHERE namespace = ? AND cache_key = ?
                """,
                (self._config.namespace, key.key),
            ).fetchone()
        if row is None:
            return None
        value = json.loads(str(row[0]))
        if not isinstance(value, dict):
            return None
        return value

    def set(self, key: LlmCacheKey, value: dict[str, Any]) -> None:
        serialized = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO llm_cache (
                    namespace,
                    cache_key,
                    task_type,
                    provider,
                    model,
                    prompt_hash,
                    input_hash,
                    value_json,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self._config.namespace,
                    key.key,
                    key.task_type,
                    key.provider,
                    key.model,
                    key.prompt_hash,
                    key.input_hash,
                    serialized,
                    datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                ),
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._config.path)


def llm_cache_config_from_mapping(value: dict[str, Any]) -> LlmCacheConfig:
    return LlmCacheConfig(
        enabled=bool(value["enabled"]),
        path=Path(str(value["path"])),
        namespace=str(value["namespace"]),
    )


def create_llm_cache(config: LlmCacheConfig) -> LlmCache:
    if not config.enabled:
        return NullLlmCache()
    return SqliteLlmCache(config)


def make_cache_key(
    *,
    task_type: str,
    provider: str,
    model: str,
    prompt_hash: str,
    rendered_input: dict[str, Any],
    decoding: dict[str, Any],
    tool_schema_mode: str,
) -> LlmCacheKey:
    input_hash = _json_hash(rendered_input)
    key_material = {
        "task_type": task_type,
        "provider": provider,
        "model": model,
        "prompt_hash": prompt_hash,
        "input_hash": input_hash,
        "decoding": decoding,
        "tool_schema_mode": tool_schema_mode,
    }
    return LlmCacheKey(
        key=_json_hash(key_material),
        task_type=task_type,
        provider=provider,
        model=model,
        prompt_hash=prompt_hash,
        input_hash=input_hash,
    )


def _json_hash(value: dict[str, Any]) -> str:
    serialized = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return f"sha256:{hashlib.sha256(serialized.encode('utf-8')).hexdigest()}"
