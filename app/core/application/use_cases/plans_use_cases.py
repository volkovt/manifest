from __future__ import annotations

from app.core.application.ports.plan_store_port import Plan, PlanList, PlanStorePort


class ListPlansUseCase:
    def __init__(self, store: PlanStorePort) -> None:
        self._store = store

    def execute(self, set_id: int) -> PlanList:
        return self._store.list_plans(set_id)


class CreatePlanUseCase:
    def __init__(self, store: PlanStorePort) -> None:
        self._store = store

    def execute(self, set_id: int, name: str) -> Plan:
        return self._store.create_plan(set_id, name)


class UpdatePlanUseCase:
    def __init__(self, store: PlanStorePort) -> None:
        self._store = store

    def execute(
        self,
        plan_id: int,
        *,
        name: str | None = None,
        minify_remove_blank_lines: bool | None = None,
        output_filename: str | None = None,
        include_preview: bool | None = None,
    ) -> None:
        self._store.update_plan(
            plan_id,
            name=name,
            minify_remove_blank_lines=minify_remove_blank_lines,
            output_filename=output_filename,
            include_preview=include_preview,
        )


class DeletePlanUseCase:
    def __init__(self, store: PlanStorePort) -> None:
        self._store = store

    def execute(self, plan_id: int) -> None:
        self._store.delete_plan(plan_id)


class DuplicatePlanUseCase:
    def __init__(self, store: PlanStorePort) -> None:
        self._store = store

    def execute(self, plan_id: int, new_name: str) -> Plan:
        return self._store.duplicate_plan(plan_id, new_name)


class GetActivePlanUseCase:
    def __init__(self, store: PlanStorePort) -> None:
        self._store = store

    def execute(self) -> int:
        return self._store.get_active_plan_id()


class SetActivePlanUseCase:
    def __init__(self, store: PlanStorePort) -> None:
        self._store = store

    def execute(self, plan_id: int) -> None:
        self._store.set_active_plan_id(plan_id)
