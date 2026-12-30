from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ActionResult:
    success: bool
    action: str
    input_sent: bool = False
    verified: bool = False
    message: str = ""
    data: dict | None = None
