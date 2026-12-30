import shutil
import struct
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from app.tools.desktop_control.portal import portal_screenshot


def _portal_file(uri: str) -> Path:
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        raise ValueError("Portal screenshot URI is not a local file URI.")
    path = Path(unquote(parsed.path))
    if not path.is_file():
        raise ValueError("Portal screenshot file is unavailable.")
    return path


def _png_size(path: Path) -> tuple[int, int] | None:
    with path.open("rb") as image:
        header = image.read(24)
    if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", header[16:24])
    return None


def capture_screen() -> dict:
    result = portal_screenshot(interactive=False)
    if not result.get("success"):
        return {
            "success": False,
            "supported": False,
            "message": result.get("message", "Portal screenshot capture failed."),
        }

    try:
        source = _portal_file(result["uri"])
        temp_dir = Path(tempfile.mkdtemp(prefix="irru-screen-"))
        local = temp_dir / "screenshot.png"
        shutil.copy2(source, local)
        try:
            pictures = Path.home() / "Pictures"
            if (
                source.parent == pictures
                and source.name.startswith("Screenshot-")
            ):
                source.unlink()
        except OSError:
            pass
        size = _png_size(local)
        if size is None:
            shutil.rmtree(temp_dir)
            return {
                "success": False,
                "supported": True,
                "message": "Captured screenshot format could not be read.",
            }
        return {
            "success": True,
            "supported": True,
            "path": str(local),
            "width": size[0],
            "height": size[1],
            "cleanup_dir": str(temp_dir),
            "captured_at": time.time(),
            "message": "Portal screenshot captured.",
        }
    except (OSError, ValueError) as error:
        return {
            "success": False,
            "supported": True,
            "message": str(error),
        }
