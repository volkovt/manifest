from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

@dataclass(frozen=True)
class AppError(Exception):
    code: str
    message: str
    details: Optional[str] = None
    cause: Optional[BaseException] = None

    def __str__(self) -> str:
        base = f"[{self.code}] {self.message}"
        return base + (f"\n{self.details}" if self.details else "")
