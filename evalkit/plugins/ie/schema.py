"""Domain schemas for information extraction inputs and outputs."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

IETask = Literal["ner", "relation", "attribute", "nested_json", "structured"]
IE_TASKS: tuple[IETask, ...] = (
    "ner",
    "relation",
    "attribute",
    "nested_json",
    "structured",
)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IEInput(_StrictModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    text: str
    task: IETask = "nested_json"
    entity_types: list[str] = Field(default_factory=list)
    relation_types: list[str] = Field(default_factory=list)
    schema_definition: dict[str, Any] = Field(
        default_factory=dict,
        alias="schema",
    )


class Entity(_StrictModel):
    model_config = ConfigDict(extra="allow")

    text: str
    type: str
    start: int | None = None
    end: int | None = None


class Relation(_StrictModel):
    model_config = ConfigDict(extra="allow")

    head: str
    relation: str
    tail: str


class IEOutput(_StrictModel):
    entities: list[dict[str, Any]]
    relations: list[dict[str, Any]]
    structured_data: dict[str, Any]

    def validate_for_task(self, task: IETask = "nested_json") -> IEOutput:
        if task not in IE_TASKS:
            raise ValueError(f"Unsupported ie task: {task!r}")
        return self


def validate_ie_output(
    raw: IEOutput | Mapping[str, Any] | Any,
    task: IETask = "nested_json",
) -> IEOutput:
    if isinstance(raw, IEOutput):
        output = raw
    elif isinstance(raw, Mapping):
        output = IEOutput.model_validate(raw)
    else:
        payload: dict[str, Any] = {}
        for field_name in ("entities", "relations", "structured_data"):
            if not hasattr(raw, field_name):
                raise TypeError(
                    f"ie target output must expose the three contract fields; missing {field_name!r}"
                )
            payload[field_name] = getattr(raw, field_name)
        output = IEOutput.model_validate(payload)
    return output.validate_for_task(task)


__all__ = [
    "Entity",
    "IE_TASKS",
    "IEInput",
    "IEOutput",
    "IETask",
    "Relation",
    "validate_ie_output",
]
