
import json
import os

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OLLAMA_EMBED_URL = os.getenv(
    "OLLAMA_EMBED_URL",
    "http://127.0.0.1:11434/api/embed",
)

EMBEDDING_MODEL = os.getenv(
    "OLLAMA_EMBED_MODEL",
    "nomic-embed-text",
)

REQUEST_TIMEOUT = 120


def generate_embedding(text: str) -> list[float]:
    """Generate a semantic embedding using a local Ollama model."""

    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")

    payload = {
        "model": EMBEDDING_MODEL,
        "input": text.strip(),
    }

    request = Request(
        OLLAMA_EMBED_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            result = json.loads(response.read().decode("utf-8"))

        embeddings = result.get("embeddings", [])

        if not embeddings or not embeddings[0]:
            raise RuntimeError("Ollama returned an empty embedding.")

        vector = embeddings[0]

        if len(vector) != 768:
            raise RuntimeError(
                f"Unexpected embedding dimensions: {len(vector)}"
            )

        return vector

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
