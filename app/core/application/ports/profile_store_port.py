from __future__ import annotations

from dataclasses import dataclass
from typing import List, Protocol


@dataclass(frozen=True)
class Plan:
    id: int
    set_id: int
    name: str
    minify_remove_blank_lines: bool
    output_filename: str
    include_preview: bool


@dataclass(frozen=True)
class PlanList:
    items: List[Plan]


class PlanStorePort(Protocol):
    def list_plans(self, set_id: int) -> PlanList: ...
    def create_plan(self, set_id: int, name: str) -> Plan: ...
    def update_plan(
        self,
        plan_id: int,
        *,
        name: str | None = None,
        minify_remove_blank_lines: bool | None = None,
        output_filename: str | None = None,
        include_preview: bool | None = None,
    ) -> None: ...
    def delete_plan(self, plan_id: int) -> None: ...
    def duplicate_plan(self, plan_id: int, new_name: str) -> Plan: ...

    def get_active_plan_id(self) -> int: ...
    def set_active_plan_id(self, plan_id: int) -> None: ...
    def ensure_default_plan_for_set(self, set_id: int) -> int: ...
