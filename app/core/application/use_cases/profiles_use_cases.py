from __future__ import annotations

from dataclasses import dataclass
from typing import List

from app.core.application.ports.profile_store_port import Profile, ProfileList, ProfileStorePort


class ListProfilesUseCase:
    def __init__(self, store: ProfileStorePort) -> None:
        self._store = store

    def execute(self) -> ProfileList:
        return self._store.list_profiles()


class CreateProfileUseCase:
    def __init__(self, store: ProfileStorePort) -> None:
        self._store = store

    def execute(self, name: str) -> Profile:
        return self._store.create_profile(name)


class DeleteProfileUseCase:
    def __init__(self, store: ProfileStorePort) -> None:
        self._store = store

    def execute(self, profile_id: int) -> None:
        self._store.delete_profile(profile_id)


class GetActiveProfileUseCase:
    def __init__(self, store: ProfileStorePort) -> None:
        self._store = store

    def execute(self) -> int:
        return self._store.get_active_profile_id()


class SetActiveProfileUseCase:
    def __init__(self, store: ProfileStorePort) -> None:
        self._store = store

    def execute(self, profile_id: int) -> None:
        self._store.set_active_profile_id(profile_id)
