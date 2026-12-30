from app.tools.desktop_control.controller import desktop_controller
from app.tools.desktop_control.screen_capture import capture_screen
from app.tools.desktop_control.visual_grounding import describe_screen, locate_text
from app.tools.desktop_control.visual_verification import execute_verified


def get_desktop_capabilities() -> dict:
    return desktop_controller.capabilities()


def desktop_capture_screen() -> dict:
    return capture_screen()


def describe_desktop_screen() -> dict:
    capture = capture_screen()
    if not capture.get("success"):
        return capture
    result = describe_screen(capture)
    if result.get("success"):
        return {
            "success": True,
            "text": result["text"],
            "message": "Fresh local OCR observation:",
        }
    return result


def start_desktop_control() -> dict:
    return vars(desktop_controller.start())


def locate_desktop_text(target: str) -> dict:
    capture = capture_screen()
    return locate_text(capture, target)


def locate_and_click_desktop_text(target: str, confirmed: bool = False, count: int = 1) -> dict:
    if not confirmed:
        raise RuntimeError("Screen-targeted clicking requires explicit confirmation.")
    capture = capture_screen()
    located = locate_text(capture, target)
    if not located.get("success"):
        return located
    point = located["target"]
    moved = desktop_controller.move_absolute(point["x"], point["y"])
    clicked = desktop_controller.click("left", count)
    post_capture = capture_screen()
    sent = moved.input_sent and clicked.input_sent
    return {
        "success": sent,
        "input_sent": sent,
        "verified": False,
        "target": located["target"],
        "post_capture_supported": post_capture.get("supported"),
        "message": (
            "Grounded target input sent. Post-action observation was captured "
            "but the UI result was not semantically verified."
            if sent
            else "Grounded target input was not confirmed."
        ),
    }


def locate_and_move_desktop_text(target: str) -> dict:
    capture = capture_screen()
    located = locate_text(capture, target)
    if not located.get("success"):
        return located
    point = located["target"]
    moved = desktop_controller.move_absolute(point["x"], point["y"])
    return {
        "success": moved.success,
        "input_sent": moved.input_sent,
        "verified": False,
        "target": located["target"],
        "message": "Pointer moved to the grounded target. Result was not visually verified.",
    }


def move_pointer(x: int | None = None, y: int | None = None, dx: int | None = None, dy: int | None = None) -> dict:
    if x is not None or y is not None:
        if x is None or y is None:
            raise ValueError("Absolute pointer movement requires both x and y.")
        result = desktop_controller.move_absolute(x, y)
    else:
        if dx is None or dy is None:
            raise ValueError("Relative pointer movement requires both dx and dy.")
        result = desktop_controller.move_relative(dx, dy)
    return vars(result)


def click_pointer(
    button: str = "left",
    count: int = 1,
    confirmed: bool = False,
    position: str | None = None,
) -> dict:
    if position is not None:
        if not confirmed:
            raise RuntimeError(
                "Screen-coordinate clicking requires explicit confirmation."
            )
        dimensions = capture_screen()
        if not dimensions.get("success"):
            raise RuntimeError(
                dimensions.get(
                    "message",
                    "Screen dimensions are unavailable.",
                )
            )
        width = dimensions.get("width")
        height = dimensions.get("height")
        if not isinstance(width, int) or not isinstance(height, int):
            raise RuntimeError("Screen dimensions are unavailable.")
        if position == "center":
            x, y = width // 2, height // 2
        elif position == "top-left":
            x, y = 0, 0
        elif position == "top-right":
            x, y = width - 1, 0
        elif position == "bottom-left":
            x, y = 0, height - 1
        elif position == "bottom-right":
            x, y = width - 1, height - 1
        else:
            raise ValueError(f"Unsupported screen position: {position}")
        cleanup_dir = dimensions.get("cleanup_dir")
        if isinstance(cleanup_dir, str):
            import shutil
            shutil.rmtree(cleanup_dir, ignore_errors=True)
        result = execute_verified(
            "click_pointer",
            lambda: (
                desktop_controller.move_absolute(x, y),
                desktop_controller.click(button, count, confirmed),
            )[1],
        )
        return vars(result)
    result = execute_verified(
        "click_pointer",
        lambda: desktop_controller.click(button, count, confirmed),
    )
    return vars(result)


def scroll_pointer(steps: int) -> dict:
    result = execute_verified(
        "scroll_pointer",
        lambda: desktop_controller.scroll(steps),
    )
    return vars(result)


def drag_pointer(x1: int, y1: int, x2: int, y2: int, confirmed: bool = False) -> dict:
    return vars(desktop_controller.drag(x1, y1, x2, y2, confirmed))


def desktop_type_text(text: str, confirmed: bool = False) -> dict:
    result = execute_verified(
        "type_text",
        lambda: desktop_controller.type_text(text, confirmed),
        payload=text,
    )
    return vars(result)


def desktop_press_key(key: str, confirmed: bool = False) -> dict:
    result = execute_verified(
        "press_key",
        lambda: desktop_controller.press_key(key, confirmed),
        key=key,
    )
    return vars(result)


def select_and_copy() -> dict:
    select = desktop_controller.press_key("ctrl+a")
    copy = desktop_controller.press_key("ctrl+c")
    return {
        "success": select.success and copy.success,
        "input_sent": select.input_sent and copy.input_sent,
        "verified": False,
        "message": "Select-all and copy input sent. Result was not visually verified.",
    }


def desktop_release_all_inputs() -> dict:
    return vars(desktop_controller.release_all())


def stop_desktop_control() -> dict:
    return vars(desktop_controller.stop())
