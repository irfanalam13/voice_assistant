import json
import math
import os

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.ollama_settings import SETTINGS
from app.performance import measure_stage


OLLAMA_EMBED_URL = os.getenv(
    "OLLAMA_EMBED_URL",
    "http://127.0.0.1:11434/api/embed",
)

EMBEDDING_MODEL = os.getenv(
    "OLLAMA_EMBED_MODEL",
    "nomic-embed-text",
)

REQUEST_TIMEOUT = SETTINGS.request_timeout
KEEP_ALIVE = SETTINGS.keep_alive


def generate_embedding(text: str) -> list[float]:
    """Generate a validated semantic embedding using local Ollama."""

    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")

    payload = {
        "model": EMBEDDING_MODEL,
        "input": text.strip(),
        "keep_alive": KEEP_ALIVE,
    }

    request = Request(
        OLLAMA_EMBED_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with measure_stage("ollama_embedding_generation"):
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                result = json.loads(response.read().decode("utf-8"))

        embeddings = result.get("embeddings")

        if not isinstance(embeddings, list) or not embeddings:
            raise RuntimeError("Ollama returned no embeddings.")

        vector = embeddings[0]

        if not isinstance(vector, list) or not vector:
            raise RuntimeError("Ollama returned an empty or invalid embedding.")

        if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            for value in vector
        ):
            raise RuntimeError("Ollama returned an invalid embedding value.")

        return [float(value) for value in vector]

    except HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Ollama embedding HTTP error {error.code}: {details}"
        ) from error

    except URLError as error:
        raise RuntimeError(
            "Cannot connect to Ollama embedding service."
        ) from error

    except TimeoutError as error:
        raise RuntimeError(
            "Embedding generation timed out."
        ) from error
