import os
import platform
import shutil
import socket as unix_socket
import importlib.util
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
    configured_socket = os.getenv("YDOTOOL_SOCKET")
    socket_path = next(
        (candidate for candidate in candidates if candidate and Path(candidate).exists()),
        configured_socket or f"/run/user/{os.getuid()}/.ydotool_socket",
    )
    socket_exists = Path(socket_path).exists()
    daemon_reachable = False
    if socket_exists:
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
    uinput_exists = Path("/dev/uinput").exists()
    uinput_access = uinput_exists and os.access("/dev/uinput", os.R_OK | os.W_OK)
    if not uinput_exists:
        uinput_access_status = "device_missing"
    elif uinput_access:
        uinput_access_status = "accessible"
    else:
        uinput_access_status = "not_accessible"

    tesseract_installed = shutil.which("tesseract") is not None
    portal_dependencies_available = (
        importlib.util.find_spec("dbus_next") is not None
    )
    portal_implementation_available = (
        importlib.util.find_spec("app.tools.desktop_control.portal") is not None
    )
    screenshot_portal_available = (
        portal_dependencies_available and portal_implementation_available
    )
    input_backend_ready = bool(
        ydotool and daemon_reachable and uinput_exists and uinput_access
    )

    return {
        "platform": platform.system().lower() or "unknown",
        "session_type": session_type or ("wayland" if wayland else "unknown"),
        "wayland": wayland,
        "desktop": os.getenv("XDG_CURRENT_DESKTOP", ""),
        "backend": "ydotool-uinput",
        "ydotool_installed": ydotool is not None,
        "daemon_socket_configured": configured_socket,
        "daemon_socket": socket_path,
        "daemon_socket_exists": socket_exists,
        "daemon_reachable": daemon_reachable,
        "uinput": uinput_exists,
        "uinput_exists": uinput_exists,
        "uinput_access": uinput_access,
        "uinput_access_status": uinput_access_status,
        "input_backend_ready": input_backend_ready,
        "input_injection_verified": False,
        "input_verification_status": "not_verified",
        "mouse_keyboard": input_backend_ready,
        "tesseract_installed": tesseract_installed,
        "visual_grounding": tesseract_installed,
        "screenshot_portal_dependencies_available": portal_dependencies_available,
        "screenshot_portal_implementation_available": portal_implementation_available,
        "screenshot_portal_available": screenshot_portal_available,
        "screen_capture": screenshot_portal_available,
        "screen_capture_verified": False,
        "screen_capture_status": "not_tested",
        "screenshot_permission_status": "unknown",
        "screen_capture_reason": (
            "Portal implementation and dependencies are available; "
            "capture and permission remain untested."
            if screenshot_portal_available
            else "Portal implementation or dependencies are unavailable."
        ),
    }
