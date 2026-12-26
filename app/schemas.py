from typing import Optional
from pydantic import BaseModel, field_validator


class Action(BaseModel):
    action: str  # add|complete|edit|move|delete|show|create_list
    text: Optional[str] = None
    list_id: Optional[str] = None
    item_id: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    deadline: Optional[str] = None
    deadline_precision: Optional[str] = None
    note: Optional[str] = None
    confidence: float = 0.5

    @field_validator("action")
    @classmethod
    def _known(cls, v):
        v = str(v).strip().lower()
        if v not in {"add", "complete", "edit", "move", "delete", "show", "create_list"}:
            raise ValueError("unknown action")
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp(cls, v):
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.5
