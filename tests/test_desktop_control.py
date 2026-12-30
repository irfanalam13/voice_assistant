import pytest

from app.tools.desktop_control.controller import DesktopController
from app.tools.desktop_control.safety import (
    validate_click_count,
    validate_coordinate,
    validate_key,
    validate_scroll_steps,
    validate_text,
)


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
