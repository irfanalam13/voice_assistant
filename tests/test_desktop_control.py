import pytest
import subprocess
from types import SimpleNamespace

from app.tools.desktop_control.controller import DesktopController
from app.tools.desktop_control.safety import (
    validate_click_count,
    validate_coordinate,
    validate_key,
    validate_scroll_steps,
    validate_text,
)
from app.tools.desktop_control import capabilities
from app.tools.desktop_control.wayland_backend import YdotoolWaylandBackend
from app.tools.desktop_control import tools


class FakeBackend:
    name = "fake"

    def __init__(self):
        self.calls = []

    def capabilities(self):
        return {"platform": "test", "mouse_keyboard": True}

    def move_relative(self, dx, dy):
        self.calls.append(("move_relative", dx, dy))
        return {"input_sent": True}

    def move_absolute(self, x, y):
        self.calls.append(("move_absolute", x, y))
        return {"input_sent": True}

    def click(self, button, count=1):
        self.calls.append(("click", button, count))
        return {"input_sent": True}

    def scroll(self, dx, dy):
        self.calls.append(("scroll", dx, dy))
        return {"input_sent": True}

    def drag(self, x1, y1, x2, y2):
        self.calls.append(("drag", x1, y1, x2, y2))
        return {"input_sent": True}

    def type_text(self, text):
        self.calls.append(("type", text))
        return {"input_sent": True}

    def press_key(self, key):
        self.calls.append(("key", key))
        return {"input_sent": True}

    def release_all(self):
        self.calls.append(("release",))
        return {"input_sent": True}


def test_controller_valid_actions():
    backend = FakeBackend()
    controller = DesktopController(backend)
    controller.start()
    assert controller.move_absolute(400, 300).input_sent
    assert controller.click("left", 2).input_sent
    assert controller.type_text("hello", confirmed=True).input_sent
    assert backend.calls


def test_coordinate_click_requires_confirmation(monkeypatch):
    monkeypatch.setattr(
        tools,
        "capture_screen",
        lambda: pytest.fail("Capture must not occur before confirmation"),
    )
    with pytest.raises(RuntimeError, match="explicit confirmation"):
        tools.click_pointer(position="center")


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        ("center", (960, 540)),
        ("top-left", (0, 0)),
        ("top-right", (1919, 0)),
        ("bottom-left", (0, 1079)),
        ("bottom-right", (1919, 1079)),
    ],
)
def test_coordinate_click_maps_position_from_screen_dimensions(
    monkeypatch,
    position,
    expected,
):
    calls = []
    monkeypatch.setattr(
        tools,
        "capture_screen",
        lambda: {
            "success": True,
            "width": 1920,
            "height": 1080,
        },
    )
    monkeypatch.setattr(
        tools.desktop_controller,
        "move_absolute",
        lambda x, y: calls.append(("move", x, y)),
    )
    monkeypatch.setattr(
        tools.desktop_controller,
        "click",
        lambda button, count, confirmed: (
            calls.append(("click", button, count, confirmed))
            or SimpleNamespace(success=True, input_sent=True)
        ),
    )
    monkeypatch.setattr(
        tools,
        "execute_verified",
        lambda tool_name, action_fn, **kwargs: action_fn(),
    )
    tools.click_pointer(position=position, confirmed=True)
    assert calls == [
        ("move", expected[0], expected[1]),
        ("click", "left", 1, True),
    ]


def test_coordinate_click_missing_dimensions_returns_clear_error(monkeypatch):
    monkeypatch.setattr(
        tools,
        "capture_screen",
        lambda: {"success": False, "message": "Portal denied"},
    )
    with pytest.raises(RuntimeError, match="Portal denied"):
        tools.click_pointer(position="center", confirmed=True)


@pytest.mark.parametrize("value", [-1, 10001, "400", True])
def test_invalid_coordinates(value):
    with pytest.raises(ValueError):
        validate_coordinate(value, "x")


@pytest.mark.parametrize("count", [0, 4, True])
def test_invalid_click_count(count):
    with pytest.raises(ValueError):
        validate_click_count(count)


@pytest.mark.parametrize("steps", [51, -51, True])
def test_invalid_scroll(steps):
    with pytest.raises(ValueError):
        validate_scroll_steps(steps)


def test_text_and_key_validation():
    with pytest.raises(ValueError):
        validate_text("x" * 2001)
    with pytest.raises(ValueError):
        validate_text("hello\x00")
    with pytest.raises(ValueError):
        validate_key("power")
    assert validate_key("Enter") == "enter"


def test_stop_releases_inputs():
    backend = FakeBackend()
    controller = DesktopController(backend)
    controller.start()
    controller.stop()
    assert backend.calls[-1] == ("release",)
    with pytest.raises(RuntimeError):
        controller.move_absolute(1, 1)


def test_backend_input_not_sent_is_not_success():
    class NotSentBackend(FakeBackend):
        def move_relative(self, dx, dy):
            self.calls.append(("move_relative", dx, dy))
            return {"input_sent": False}

    controller = DesktopController(NotSentBackend())
    controller.start()
    result = controller.move_relative(1, 1)
    assert result.success is False
    assert result.input_sent is False


def test_exception_releases_inputs():
    class FailingBackend(FakeBackend):
        def move_relative(self, dx, dy):
            raise RuntimeError("backend failed")

    backend = FailingBackend()
    controller = DesktopController(backend)
    controller.start()
    with pytest.raises(RuntimeError, match="backend failed"):
        controller.move_relative(1, 1)
    assert backend.calls[-1] == ("release",)


def test_keyboard_success_result_has_structured_execution_metadata():
    backend = FakeBackend()
    controller = DesktopController(backend)
    controller.start()
    result = controller.press_key("enter")
    assert result.success is True
    assert result.data["tool_name"] == "press_key"
    assert result.data["action_attempted"] == "press_key"
    assert result.data["backend_command_result"]["status"] == "success"
    assert result.data["input_visually_verified"] is False
    assert result.data["input_verification_status"] == "not_verified"


def test_keyboard_failure_is_not_visually_verified():
    class FailingKeyboardBackend(FakeBackend):
        def press_key(self, key):
            raise RuntimeError("ydotool failed")

    controller = DesktopController(FailingKeyboardBackend())
    controller.start()
    with pytest.raises(RuntimeError, match="ydotool failed"):
        controller.press_key("enter")


def test_ydotool_missing_executable(monkeypatch):
    backend = YdotoolWaylandBackend()
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.shutil.which",
        lambda name: None,
    )
    with pytest.raises(RuntimeError, match="ydotool is not installed"):
        backend._run("key", "28:1", "28:0")


def test_ydotool_missing_socket(monkeypatch):
    backend = YdotoolWaylandBackend()
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.shutil.which",
        lambda name: "/usr/bin/ydotool",
    )
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.Path.exists",
        lambda self: False,
    )
    with pytest.raises(RuntimeError, match="daemon socket is unavailable"):
        backend._run("key", "28:1", "28:0")


def test_ydotool_timeout_is_runtime_error(monkeypatch):
    backend = YdotoolWaylandBackend()
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.shutil.which",
        lambda name: "/usr/bin/ydotool",
    )
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.Path.exists",
        lambda self: True,
    )

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(["ydotool"], 15)

    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.subprocess.run",
        timeout,
    )
    with pytest.raises(RuntimeError, match="timed out"):
        backend._run("key", "28:1", "28:0")


def test_ydotool_success_returns_structured_command_result(monkeypatch):
    backend = YdotoolWaylandBackend()
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.shutil.which",
        lambda name: "/usr/bin/ydotool",
    )
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.Path.exists",
        lambda self: True,
    )

    class Success:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.subprocess.run",
        lambda *args, **kwargs: Success(),
    )
    result = backend._run("key", "28:1", "28:0")
    assert result["input_sent"] is True
    assert result["command_result"]["status"] == "success"
    assert result["command_result"]["returncode"] == 0


def test_ydotool_scroll_uses_both_wheel_axes_and_configured_socket(
    monkeypatch,
):
    monkeypatch.setenv("YDOTOOL_SOCKET", "/tmp/test-ydotool")
    backend = YdotoolWaylandBackend()
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.shutil.which",
        lambda name: "/usr/bin/ydotool",
    )
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.Path.exists",
        lambda self: True,
    )
    calls = []

    class Success:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return Success()

    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.subprocess.run",
        fake_run,
    )
    result = backend.scroll(0, -3)
    assert result["input_sent"] is True
    assert calls[0][0] == [
        "/usr/bin/ydotool",
        "mousemove",
        "--wheel",
        "-x",
        "0",
        "-y",
        "-3",
    ]
    assert calls[0][1]["env"]["YDOTOOL_SOCKET"] == "/tmp/test-ydotool"
    assert calls[0][1]["check"] is False
    assert "shell" not in calls[0][1]
    run_result = backend._run("key", "28:1", "28:0")
    assert run_result["input_sent"] is True
    assert calls[1][1]["env"]["YDOTOOL_SOCKET"] == "/tmp/test-ydotool"


def test_ydotool_scroll_zero_axes_remains_noop(monkeypatch):
    backend = YdotoolWaylandBackend()
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.subprocess.run",
        lambda *args, **kwargs: pytest.fail("subprocess must not run"),
    )
    assert backend.scroll(0, 0) == {"input_sent": True}


def test_ydotool_nonzero_exit_is_runtime_error(monkeypatch):
    backend = YdotoolWaylandBackend()
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.shutil.which",
        lambda name: "/usr/bin/ydotool",
    )
    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.Path.exists",
        lambda self: True,
    )

    class Failed:
        returncode = 1
        stdout = ""
        stderr = "daemon unavailable"

    monkeypatch.setattr(
        "app.tools.desktop_control.wayland_backend.subprocess.run",
        lambda *args, **kwargs: Failed(),
    )
    with pytest.raises(RuntimeError, match="daemon unavailable"):
        backend._run("key", "28:1", "28:0")


def _capability_env(monkeypatch, session="wayland"):
    monkeypatch.setenv("XDG_SESSION_TYPE", session)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Test Desktop")
    monkeypatch.setenv("YDOTOOL_SOCKET", "/tmp/test-ydotool")
    monkeypatch.setattr(capabilities.os, "getuid", lambda: 1000)
    monkeypatch.setattr(capabilities.platform, "system", lambda: "Linux")
    monkeypatch.setattr(capabilities.importlib.util, "find_spec", lambda name: object())


def test_capabilities_missing_ydotool(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: None)
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) in {
        "/tmp/test-ydotool", "/dev/uinput",
    })
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)

    monkeypatch.setattr(
        capabilities.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("subprocess must not run"),
    )
    result = capabilities.detect_desktop_capabilities()
    assert result["ydotool_installed"] is False
    assert result["input_backend_ready"] is False
    assert result["input_injection_verified"] is False
    assert result["input_verification_status"] == "not_verified"


def test_capabilities_missing_socket(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/bin/ydotool")
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) == "/dev/uinput")
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)
    result = capabilities.detect_desktop_capabilities()
    assert result["daemon_socket_exists"] is False
    assert result["daemon_reachable"] is False
    assert result["input_backend_ready"] is False


def test_capabilities_unreachable_socket(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/bin/ydotool")
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) in {
        "/tmp/test-ydotool", "/dev/uinput",
    })
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)

    class Failed:
        returncode = 1
        stderr = "daemon unavailable"

    monkeypatch.setattr(
        capabilities.subprocess,
        "run",
        lambda *args, **kwargs: Failed(),
    )
    result = capabilities.detect_desktop_capabilities()
    assert result["daemon_socket_exists"] is True
    assert result["daemon_reachable"] is False
    assert result["input_backend_ready"] is False


def test_uinput_exists_does_not_verify_injection(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/bin/ydotool")
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) in {
        "/tmp/test-ydotool", "/dev/uinput",
    })
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)

    class Success:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(
        capabilities.subprocess,
        "run",
        lambda *args, **kwargs: Success(),
    )
    result = capabilities.detect_desktop_capabilities()
    assert result["uinput_exists"] is True
    assert result["input_backend_ready"] is True
    assert result["input_injection_verified"] is False
    assert result["input_verification_status"] == "not_verified"


def test_successful_ydotool_noop_sets_daemon_reachable(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/bin/ydotool")
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) in {
        "/tmp/test-ydotool", "/dev/uinput",
    })
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)
    calls = []

    class Success:
        returncode = 0
        stderr = ""

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return Success()

    monkeypatch.setattr(capabilities.subprocess, "run", fake_run)
    result = capabilities.detect_desktop_capabilities()
    assert result["daemon_reachable"] is True
    assert result["input_backend_ready"] is True
    assert result["input_injection_verified"] is False
    assert calls[0][0] == ["/usr/bin/ydotool", "key", "0:0"]
    assert calls[0][1]["env"]["YDOTOOL_SOCKET"] == "/tmp/test-ydotool"
    assert calls[0][1]["timeout"] == 2
    assert calls[0][1]["check"] is False
    assert "shell" not in calls[0][1]


def test_ydotool_nonzero_exit_sets_daemon_unreachable(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/bin/ydotool")
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) in {
        "/tmp/test-ydotool", "/dev/uinput",
    })
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)

    class Failed:
        returncode = 2
        stderr = "permission denied"

    monkeypatch.setattr(
        capabilities.subprocess,
        "run",
        lambda *args, **kwargs: Failed(),
    )
    result = capabilities.detect_desktop_capabilities()
    assert result["daemon_reachable"] is False
    assert result["daemon_health_exit_code"] == 2
    assert result["daemon_health_error"] == "permission denied"
    assert result["daemon_health_status"] == "command_failed"


def test_ydotool_timeout_sets_daemon_unreachable(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/bin/ydotool")
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) in {
        "/tmp/test-ydotool", "/dev/uinput",
    })
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(["ydotool", "key", "0:0"], 2)

    monkeypatch.setattr(capabilities.subprocess, "run", timeout)
    result = capabilities.detect_desktop_capabilities()
    assert result["daemon_reachable"] is False
    assert result["daemon_health_status"] == "timeout"


def test_socket_missing_does_not_run_ydotool(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(capabilities.shutil, "which", lambda name: "/usr/bin/ydotool")
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: str(self) == "/dev/uinput")
    monkeypatch.setattr(capabilities.os, "access", lambda *args: True)
    monkeypatch.setattr(
        capabilities.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("subprocess must not run"),
    )
    result = capabilities.detect_desktop_capabilities()
    assert result["daemon_socket_exists"] is False
    assert result["daemon_reachable"] is False
    assert result["daemon_health_status"] == "socket_missing"


def test_tesseract_and_screenshot_permission_are_independent(monkeypatch):
    _capability_env(monkeypatch)
    monkeypatch.setattr(
        capabilities.shutil,
        "which",
        lambda name: "/usr/bin/tesseract" if name == "tesseract" else None,
    )
    monkeypatch.setattr(capabilities.Path, "exists", lambda self: False)
    result = capabilities.detect_desktop_capabilities()
    assert result["tesseract_installed"] is True
    assert result["visual_grounding"] is True
    assert result["screenshot_portal_available"] is True
    assert result["screen_capture_verified"] is False
    assert result["screen_capture_status"] == "not_tested"
    assert result["screenshot_permission_status"] == "unknown"
