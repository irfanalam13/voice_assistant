import threading
from time import monotonic

from app.tools.desktop_control.models import ActionResult
from app.tools.desktop_control.safety import (
    validate_button,
    validate_click_count,
    validate_coordinate,
    validate_key,
    validate_relative,
    validate_scroll_steps,
    validate_text,
)
from app.tools.desktop_control.wayland_backend import YdotoolWaylandBackend


class DesktopController:
    def __init__(self, backend=None):
        self.backend = backend or YdotoolWaylandBackend()
        self._lock = threading.Lock()
        self._active = False
        self._stopped = False

    def capabilities(self):
        return self.backend.capabilities()

    def stop(self):
        with self._lock:
            self._stopped = True
            self._active = False
        try:
            released = self.backend.release_all()
        except Exception as error:
            return ActionResult(
                False,
                "stop_desktop_control",
                False,
                False,
                f"Desktop control stopped, but input release failed: {error}",
            )
        if not released.get("input_sent"):
            return ActionResult(
                False,
                "stop_desktop_control",
                False,
                False,
                "Desktop control stopped, but input release was not confirmed.",
            )
        return ActionResult(True, "stop_desktop_control", True, False, "Desktop control stopped.")

    def _begin(self):
        if self._stopped:
            raise RuntimeError("Desktop control is stopped. Start a new desktop session.")
        with self._lock:
            self._active = True

    def start(self):
        with self._lock:
            self._stopped = False
            self._active = True
        return ActionResult(True, "start_desktop_control", False, False, "Desktop control active.")

    def _run_with_cleanup(self, operation, *args):
        try:
            return operation(*args)
        except Exception as error:
            try:
                cleanup = self.backend.release_all()
            except Exception as cleanup_error:
                raise RuntimeError(
                    f"{error}; input cleanup also failed: {cleanup_error}"
                ) from error
            if not cleanup.get("input_sent"):
                raise RuntimeError(
                    f"{error}; input cleanup was not confirmed"
                ) from error
            raise

    def _action_result(self, action, result, message):
        sent = bool(result.get("input_sent"))
        backend_result = result.get("command_result")
        if backend_result is None:
            backend_result = {
                "status": "success" if sent else "failed",
                "input_sent": sent,
            }
        return ActionResult(
            sent,
            action,
            sent,
            False,
            message if sent else "The desktop backend did not confirm input was sent.",
            data={
                "tool_name": action,
                "action_attempted": action,
                "backend_command_result": backend_result,
                "success": sent,
                "error": None,
                "input_sent": sent,
                "input_visually_verified": False,
                "input_verification_status": "not_verified",
            },
        )

    def status(self):
        return {"active": self._active, "stopped": self._stopped}

    def move_relative(self, dx, dy):
        self._begin()
        dx = validate_relative(dx, "dx")
        dy = validate_relative(dy, "dy")
        result = self._run_with_cleanup(self.backend.move_relative, dx, dy)
        return self._action_result("move_pointer", result, "Pointer movement input sent.")

    def move_absolute(self, x, y):
        self._begin()
        x = validate_coordinate(x, "x")
        y = validate_coordinate(y, "y")
        result = self._run_with_cleanup(self.backend.move_absolute, x, y)
        return self._action_result("move_pointer", result, "Pointer movement input sent.")

    def click(self, button="left", count=1, confirmed=False):
        self._begin()
        button = validate_button(button)
        count = validate_click_count(count)
        if button == "right" and not confirmed:
            raise RuntimeError("Right-click requires explicit confirmation.")
        result = self._run_with_cleanup(self.backend.click, button, count)
        return self._action_result("click_pointer", result, "Pointer click input sent.")

    def scroll(self, steps):
        self._begin()
        steps = validate_scroll_steps(steps)
        dy = -steps
        result = self._run_with_cleanup(self.backend.scroll, 0, dy)
        return self._action_result("scroll_pointer", result, "Scroll input sent.")

    def drag(self, x1, y1, x2, y2, confirmed=False):
        self._begin()
        if not confirmed:
            raise RuntimeError("Drag requires explicit confirmation.")
        points = [validate_coordinate(x, name) for x, name in (
            (x1, "x1"), (y1, "y1"), (x2, "x2"), (y2, "y2")
        )]
        result = self._run_with_cleanup(self.backend.drag, *points)
        return self._action_result("drag_pointer", result, "Drag input sent.")

    def type_text(self, text, confirmed=False):
        self._begin()
        text = validate_text(text)
        result = self._run_with_cleanup(self.backend.type_text, text)
        return self._action_result("type_text", result, "Typing input sent.")

    def press_key(self, key, confirmed=False):
        self._begin()
        key = validate_key(key)
        result = self._run_with_cleanup(self.backend.press_key, key)
        return self._action_result("press_key", result, "Key input sent.")

    def release_all(self):
        result = self.backend.release_all()
        sent = bool(result.get("input_sent"))
        return ActionResult(sent, "release_all_inputs", sent, False, "Inputs released." if sent else "Input release was not confirmed.")


desktop_controller = DesktopController()
