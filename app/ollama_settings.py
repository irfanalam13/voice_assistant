"""Validated settings shared by local Ollama clients."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass


def _positive_int(
    environ: Mapping[str, str],
    name: str,
    default: int,
) -> int:
    value = environ.get(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return parsed


@dataclass(frozen=True)
class OllamaSettings:
    """Validated local Ollama request and generation settings."""

    request_timeout: int = 120
    context_size: int = 3072
    max_generated_tokens: int = 512
    keep_alive: str = "5m"

    @classmethod
    def from_environment(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> "OllamaSettings":
        """Read validated settings while retaining current defaults."""
        values = os.environ if environ is None else environ
        keep_alive = values.get("OLLAMA_KEEP_ALIVE", "5m").strip()
        if not re.fullmatch(
            r"(?:-1|0|\d+(?:\.\d+)?(?:ns|us|µs|ms|s|m|h)?)",
            keep_alive,
        ):
            raise ValueError("OLLAMA_KEEP_ALIVE must be a valid duration.")

        return cls(
            request_timeout=_positive_int(
                values,
                "OLLAMA_TIMEOUT_SECONDS",
                120,
            ),
            context_size=_positive_int(values, "OLLAMA_NUM_CTX", 3072),
            max_generated_tokens=_positive_int(
                values,
                "OLLAMA_NUM_PREDICT",
                512,
            ),
            keep_alive=keep_alive,
        )


SETTINGS = OllamaSettings.from_environment()
