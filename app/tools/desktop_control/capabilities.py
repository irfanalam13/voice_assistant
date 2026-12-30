import os
import platform
import shutil
import importlib.util
import subprocess
from pathlib import Path


def _check_ydotool_daemon(executable: str | None, socket_path: str) -> dict:
    if executable is None:
        return {
            "reachable": False,
            "exit_code": None,
            "error": "ydotool executable is unavailable.",
            "status": "executable_missing",
        }
    if not Path(socket_path).exists():
        return {
            "reachable": False,
            "exit_code": None,
            "error": "ydotool daemon socket is missing.",
            "status": "socket_missing",
        }

    env = os.environ.copy()
    env["YDOTOOL_SOCKET"] = socket_path
    try:
        completed = subprocess.run(
            [executable, "key", "0:0"],
            env=env,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        return {
            "reachable": False,
            "exit_code": None,
            "error": str(error),
            "status": "timeout",
        }
    except PermissionError as error:
        return {
            "reachable": False,
            "exit_code": None,
            "error": str(error),
            "status": "permission_error",
        }
    except OSError as error:
        return {
            "reachable": False,
            "exit_code": None,
            "error": str(error),
            "status": "subprocess_error",
        }

    stderr = completed.stderr.strip()
    if completed.returncode == 0:
        return {
            "reachable": True,
            "exit_code": completed.returncode,
            "error": stderr,
            "status": "reachable",
        }
    return {
        "reachable": False,
        "exit_code": completed.returncode,
        "error": stderr or "ydotool daemon health check failed.",
        "status": "command_failed",
    }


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
    socket_exists = Path(socket_path).exists()
    daemon_health = _check_ydotool_daemon(ydotool, socket_path)
    daemon_reachable = daemon_health["reachable"]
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
        "daemon_health_status": daemon_health["status"],
        "daemon_health_exit_code": daemon_health["exit_code"],
        "daemon_health_error": daemon_health["error"],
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
