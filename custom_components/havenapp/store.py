"""Scoped, versioned configuration storage for HavenApp.

This module is pure storage logic — scopes, versioning, conflict detection and
ownership binding. It knows nothing about WebSockets. Permission checks that
depend on *who is calling* live at the transport boundary (websocket_api.py),
where the calling user is known; what lives here is the data those checks need.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    SCOPE_DEVICE_PREFIX,
    SCOPE_SHARED,
    SCOPE_USER_PREFIX,
    STORAGE_KEY,
    STORAGE_VERSION,
)


class VersionConflict(Exception):
    """Raised when a write is based on a stale version.

    Carries the current record so the caller can hand it straight back to the
    client, which refetches, reapplies its change and retries.
    """

    def __init__(self, current: dict[str, Any] | None) -> None:
        super().__init__("version conflict")
        self.current = current


class InvalidScope(Exception):
    """Raised for a scope string that is not one of the three known forms."""


@dataclass(frozen=True)
class Record:
    """A stored configuration record."""

    version: int
    payload: Any
    updated: str
    updated_by: str | None
    owner_user_id: str | None = None
    owner_token_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "payload": self.payload,
            "updated": self.updated,
            "updated_by": self.updated_by,
        }


def validate_scope(scope: str) -> None:
    """Raise InvalidScope unless `scope` is one of the three known forms."""
    if scope == SCOPE_SHARED:
        return
    for prefix in (SCOPE_USER_PREFIX, SCOPE_DEVICE_PREFIX):
        if scope.startswith(prefix) and len(scope) > len(prefix):
            return
    raise InvalidScope(scope)


def is_device_scope(scope: str) -> bool:
    return scope.startswith(SCOPE_DEVICE_PREFIX)


def is_user_scope(scope: str) -> bool:
    return scope.startswith(SCOPE_USER_PREFIX)


def user_id_of_scope(scope: str) -> str:
    """The HA user id embedded in a `user:` scope."""
    return scope[len(SCOPE_USER_PREFIX):]


class ConfigStore:
    """Persists scoped records via Home Assistant's own Store helper.

    Using `homeassistant.helpers.storage.Store` gives atomic writes, a
    migration hook, placement in `.storage/`, and inclusion in HA backups —
    none of which we want to reimplement.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._store = Store[dict[str, Any]](hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, dict[str, Any]] = {}
        self._loaded = False

    async def async_load(self) -> None:
        if self._loaded:
            return
        self._data = await self._store.async_load() or {}
        self._loaded = True

    async def _async_save(self) -> None:
        await self._store.async_save(self._data)

    @staticmethod
    def _record_key(scope: str, key: str) -> str:
        # NUL cannot appear in a JSON string key we'd receive, so it is a safe
        # separator: no scope/key pair can collide with another.
        return f"{scope}\0{key}"

    def get(self, scope: str, key: str) -> Record | None:
        validate_scope(scope)
        raw = self._data.get(self._record_key(scope, key))
        if raw is None:
            return None
        return Record(
            version=raw["version"],
            payload=raw["payload"],
            updated=raw["updated"],
            updated_by=raw.get("updated_by"),
            owner_user_id=raw.get("owner_user_id"),
            owner_token_id=raw.get("owner_token_id"),
        )

    async def async_set(
        self,
        scope: str,
        key: str,
        base_version: int,
        payload: Any,
        *,
        user_id: str | None,
        token_id: str | None = None,
    ) -> Record:
        """Write a record, enforcing optimistic concurrency.

        A first write uses `base_version: 0` and, for a device scope, stamps the
        owner (trust-on-first-use). Raises VersionConflict if `base_version`
        does not match what is stored.
        """
        validate_scope(scope)
        existing = self.get(scope, key)
        current_version = existing.version if existing else 0
        if base_version != current_version:
            raise VersionConflict(existing.as_dict() if existing else None)

        # Ownership is stamped once, on first write, and never reassigned —
        # there is deliberately no takeover path (see spec §5.5).
        owner_user_id = existing.owner_user_id if existing else None
        owner_token_id = existing.owner_token_id if existing else None
        if existing is None and is_device_scope(scope):
            owner_user_id = user_id
            owner_token_id = token_id

        record = Record(
            version=current_version + 1,
            payload=payload,
            updated=datetime.now(UTC).isoformat(),
            updated_by=user_id,
            owner_user_id=owner_user_id,
            owner_token_id=owner_token_id,
        )
        stored: dict[str, Any] = {
            "version": record.version,
            "payload": record.payload,
            "updated": record.updated,
            "updated_by": record.updated_by,
        }
        if owner_user_id is not None:
            stored["owner_user_id"] = owner_user_id
        if owner_token_id is not None:
            stored["owner_token_id"] = owner_token_id

        self._data[self._record_key(scope, key)] = stored
        await self._async_save()
        return record

    async def async_delete(self, scope: str, key: str) -> bool:
        validate_scope(scope)
        if self._data.pop(self._record_key(scope, key), None) is None:
            return False
        await self._async_save()
        return True
