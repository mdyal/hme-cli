"""Serializable authenticated iCloud session state."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal, TypeAlias, cast

JSONValue: TypeAlias = (
    None | bool | int | float | str | list["JSONValue"] | dict[str, "JSONValue"]
)
Region: TypeAlias = Literal["global", "china"]


@dataclass(frozen=True)
class SessionState:
    """The minimal state retained after an interactive browser login."""

    region: Region
    storage_state: dict[str, JSONValue]

    def to_json(self) -> str:
        return json.dumps(
            {"region": self.region, "storage_state": self.storage_state}, sort_keys=True
        )

    @classmethod
    def from_json(cls, payload: str) -> SessionState:
        try:
            value = json.loads(payload)
        except json.JSONDecodeError as error:
            raise ValueError("Saved session is not valid JSON") from error

        if not isinstance(value, dict):
            raise ValueError("Saved session must be an object")

        region = value.get("region")
        storage_state = value.get("storage_state")
        if region not in ("global", "china"):
            raise ValueError("Saved session has an unknown region")
        if not isinstance(storage_state, dict):
            raise ValueError("Saved session has no storage state")

        return cls(
            region=cast(Region, region),
            storage_state=cast(dict[str, JSONValue], storage_state),
        )
