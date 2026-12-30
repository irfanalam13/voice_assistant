import os
import shutil
import socket as unix_socket
from pathlib import Path


def detect_desktop_capabilities() -> dict:
    session_type = os.getenv("XDG_SESSION_TYPE", "").lower()
    wayland = session_type == "wayland" or bool(os.getenv("WAYLAND_DISPLAY"))
    ydotool = shutil.which("ydotool")
    configured_socket = os.getenv("YDOTOOL_SOCKET")
    candidates = [
        configured_socket,
        f"/run/user/{os.getuid()}/.ydotool_socket",
        "/tmp/.ydotool_socket",
    ]
    socket_path = next(
        (candidate for candidate in candidates if candidate and Path(candidate).exists()),
        configured_socket or f"/run/user/{os.getuid()}/.ydotool_socket",
    )
    daemon_reachable = False
    if Path(socket_path).exists():
        try:
            probe = unix_socket.socket(unix_socket.AF_UNIX, unix_socket.SOCK_STREAM)
            probe.settimeout(0.15)
            probe.connect(socket_path)
            daemon_reachable = True
        except OSError:
            daemon_reachable = False
        finally:
            try:
                probe.close()
            except UnboundLocalError:
                pass
    uinput_access = Path("/dev/uinput").exists()
    return {
        "platform": "linux",
        "session_type": session_type or ("wayland" if wayland else "unknown"),
        "wayland": wayland,
        "desktop": os.getenv("XDG_CURRENT_DESKTOP", ""),
        "backend": "ydotool-uinput",
        "ydotool_installed": ydotool is not None,
        "daemon_socket": socket_path,
        "daemon_reachable": daemon_reachable,
        "uinput": uinput_access,
        "mouse_keyboard": bool(ydotool and daemon_reachable),
        "screen_capture": True,
        "screen_capture_reason": (
            "Permission-controlled XDG portal Screenshot backend is available "
            "when the desktop grants capture."
        ),
        "visual_grounding": shutil.which("tesseract") is not None,
    }
