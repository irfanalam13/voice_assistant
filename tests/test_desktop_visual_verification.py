from dataclasses import dataclass

from app.tools.desktop_control import visual_verification
from app.tools.desktop_control.models import ActionResult


@dataclass
class Capture:
    success: bool
    path: str | None = None
    message: str = ""


def _action_result(sent=True):
    return ActionResult(
        sent,
        "type_text",
        sent,
        False,
        "Input sent." if sent else "Input was not confirmed.",
        data={
            "tool_name": "type_text",
            "action_attempted": "type_text",
            "backend_command_result": {
                "status": "success" if sent else "failed",
            },
            "success": sent,
            "error": None,
            "input_sent": sent,
            "input_visually_verified": False,
            "input_verification_status": "not_verified",
            "verification_reason": "Not yet verified.",
        },
    )


def _capture(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content)
    return {"success": True, "path": str(path)}


def test_type_text_verified_when_payload_appears_and_screen_changes(
    tmp_path,
    monkeypatch,
):
    captures = iter([
        _capture(tmp_path, "baseline.png", b"baseline"),
        _capture(tmp_path, "post.png", b"post"),
    ])
    observations = iter([
        {"success": True, "text": "old text", "rows": []},
        {
            "success": True,
            "text": "old text hello one two three",
            "rows": [],
        },
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    monkeypatch.setattr(
        visual_verification,
        "observe_screen_layout",
        lambda capture: next(observations),
    )
    calls = []
    result = visual_verification.execute_verified(
        "type_text",
        lambda: (calls.append("action") or _action_result()),
        payload="hello one two three",
    )
    assert calls == ["action"]
    assert result.verified is True
    assert result.data["input_visually_verified"] is True
    assert result.data["input_verification_status"] == "verified"
    assert "Typed text appeared" in result.data["verification_reason"]


def test_type_text_not_verified_when_payload_does_not_appear(
    tmp_path,
    monkeypatch,
):
    captures = iter([
        _capture(tmp_path, "baseline.png", b"baseline"),
        _capture(tmp_path, "post.png", b"post"),
    ])
    observations = iter([
        {"success": True, "text": "old text", "rows": []},
        {"success": True, "text": "old text", "rows": []},
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    monkeypatch.setattr(
        visual_verification,
        "observe_screen_layout",
        lambda capture: next(observations),
    )
    result = visual_verification.execute_verified(
        "type_text",
        lambda: _action_result(),
        payload="hello one two three",
    )
    assert result.verified is False
    assert result.data["input_verification_status"] == "not_verified"
    assert "not confirmed" in result.data["verification_reason"]


def test_enter_verified_when_ocr_layout_changes(tmp_path, monkeypatch):
    captures = iter([
        _capture(tmp_path, "baseline.png", b"baseline"),
        _capture(tmp_path, "post.png", b"post"),
    ])
    observations = iter([
        {
            "success": True,
            "text": "hello",
            "rows": [{"text": "hello", "top": 10}],
        },
        {
            "success": True,
            "text": "hello",
            "rows": [{"text": "hello", "top": 30}],
        },
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    monkeypatch.setattr(
        visual_verification,
        "observe_screen_layout",
        lambda capture: next(observations),
    )
    result = visual_verification.execute_verified(
        "press_key",
        lambda: _action_result(),
        key="enter",
    )
    assert result.verified is True
    assert result.data["input_verification_status"] == "verified"


def test_tab_not_verified_without_sufficient_evidence(tmp_path, monkeypatch):
    captures = iter([
        _capture(tmp_path, "baseline.png", b"baseline"),
        _capture(tmp_path, "post.png", b"post"),
    ])
    observations = iter([
        {
            "success": True,
            "text": "hello",
            "rows": [{"text": "hello", "top": 10}],
        },
        {
            "success": True,
            "text": "hello",
            "rows": [{"text": "hello", "top": 10}],
        },
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    monkeypatch.setattr(
        visual_verification,
        "observe_screen_layout",
        lambda capture: next(observations),
    )
    result = visual_verification.execute_verified(
        "press_key",
        lambda: _action_result(),
        key="tab",
    )
    assert result.verified is False
    assert result.data["input_verification_status"] == "not_verified"


def test_click_verified_when_ocr_text_changes(tmp_path, monkeypatch):
    captures = iter([
        _capture(tmp_path, "baseline.png", b"baseline"),
        _capture(tmp_path, "post.png", b"post"),
    ])
    observations = iter([
        {"success": True, "text": "button", "rows": []},
        {"success": True, "text": "dialog open", "rows": []},
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    monkeypatch.setattr(
        visual_verification,
        "observe_screen_layout",
        lambda capture: next(observations),
    )
    result = visual_verification.execute_verified(
        "click_pointer",
        lambda: _action_result(),
    )
    assert result.verified is True


def test_scroll_verified_when_layout_changes(tmp_path, monkeypatch):
    captures = iter([
        _capture(tmp_path, "baseline.png", b"baseline"),
        _capture(tmp_path, "post.png", b"post"),
    ])
    observations = iter([
        {
            "success": True,
            "text": "one two",
            "rows": [
                {"text": "one", "top": 10},
                {"text": "two", "top": 20},
            ],
        },
        {
            "success": True,
            "text": "one two",
            "rows": [
                {"text": "one", "top": 30},
                {"text": "two", "top": 40},
            ],
        },
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    monkeypatch.setattr(
        visual_verification,
        "observe_screen_layout",
        lambda capture: next(observations),
    )
    result = visual_verification.execute_verified(
        "scroll_pointer",
        lambda: _action_result(),
    )
    assert result.verified is True


def test_capture_unavailable_returns_verification_unavailable(
    tmp_path,
    monkeypatch,
):
    captures = iter([
        {"success": False, "message": "Portal denied"},
        _capture(tmp_path, "post.png", b"post"),
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    result = visual_verification.execute_verified(
        "type_text",
        lambda: _action_result(),
        payload="hello",
    )
    assert result.verified is False
    assert result.data["input_verification_status"] == "verification_unavailable"
    assert result.data["verification_reason"] == "Portal denied"


def test_input_not_sent_returns_failed_without_post_capture(monkeypatch):
    calls = []
    monkeypatch.setattr(
        visual_verification,
        "capture_screen",
        lambda: calls.append("capture") or {"success": True, "path": "/tmp/base"},
    )
    result = visual_verification.execute_verified(
        "press_key",
        lambda: _action_result(sent=False),
        key="enter",
    )
    assert calls == ["capture"]
    assert result.verified is False
    assert result.data["input_verification_status"] == "failed"
    assert result.data["input_sent"] is False


def test_ocr_unavailable_returns_verification_unavailable(
    tmp_path,
    monkeypatch,
):
    captures = iter([
        _capture(tmp_path, "baseline.png", b"baseline"),
        _capture(tmp_path, "post.png", b"post"),
    ])
    monkeypatch.setattr(visual_verification, "capture_screen", lambda: next(captures))
    monkeypatch.setattr(
        visual_verification,
        "observe_screen_layout",
        lambda capture: {"success": False, "reason": "Tesseract failed"},
    )
    result = visual_verification.execute_verified(
        "click_pointer",
        lambda: _action_result(),
    )
    assert result.data["input_verification_status"] == "verification_unavailable"
    assert result.data["verification_reason"] == "Tesseract failed"
