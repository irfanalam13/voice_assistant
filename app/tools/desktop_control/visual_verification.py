import hashlib
import re
import shutil
from dataclasses import replace
from pathlib import Path

from app.tools.desktop_control.screen_capture import capture_screen
from app.tools.desktop_control.visual_grounding import observe_screen_layout


def _cleanup_capture(capture: dict) -> None:
    cleanup_dir = capture.get("cleanup_dir")
    if isinstance(cleanup_dir, str):
        shutil.rmtree(cleanup_dir, ignore_errors=True)


def _screen_hash(capture: dict) -> str | None:
    path = capture.get("path")
    if not isinstance(path, str):
        return None
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _text_sequence(observation: dict) -> str:
    rows = observation.get("rows")
    if not isinstance(rows, list) or not rows:
        return _normalize_text(str(observation.get("text", "")))
    return _normalize_text(" ".join(
        str(row.get("text", ""))
        for row in rows
        if isinstance(row, dict)
    ))


def _layout_changed(baseline: dict, post: dict) -> bool:
    baseline_rows = baseline.get("rows")
    post_rows = post.get("rows")
    if not isinstance(baseline_rows, list) or not isinstance(post_rows, list):
        return False
    if _text_sequence(baseline) != _text_sequence(post):
        return False
    baseline_tops = [
        row.get("top")
        for row in baseline_rows
        if isinstance(row, dict)
    ]
    post_tops = [
        row.get("top")
        for row in post_rows
        if isinstance(row, dict)
    ]
    return bool(baseline_tops) and baseline_tops != post_tops


def _screen_changed(baseline_capture: dict, post_capture: dict) -> bool:
    baseline_hash = _screen_hash(baseline_capture)
    post_hash = _screen_hash(post_capture)
    return bool(baseline_hash and post_hash and baseline_hash != post_hash)


def _ocr_observation(capture: dict) -> dict:
    observation = observe_screen_layout(capture)
    if not observation.get("success"):
        return {
            "available": False,
            "reason": observation.get("reason", "Local OCR was unavailable."),
        }
    return {
        "available": True,
        "text": observation.get("text", ""),
        "rows": observation.get("rows", []),
    }


def _verification(status: str, reason: str) -> dict:
    return {
        "input_visually_verified": status == "verified",
        "input_verification_status": status,
        "verification_reason": reason,
    }


def _with_verification(action_result, verification: dict):
    data = dict(action_result.data or {})
    data.update({
        "input_sent": action_result.input_sent,
        "input_visually_verified": verification["input_visually_verified"],
        "input_verification_status": verification["input_verification_status"],
        "verification_reason": verification["verification_reason"],
    })
    return replace(
        action_result,
        verified=verification["input_visually_verified"],
        data=data,
    )


def _verify_type_text(
    baseline_capture: dict,
    post_capture: dict,
    baseline_ocr: dict,
    post_ocr: dict,
    payload: str,
) -> dict:
    normalized_payload = _normalize_text(payload)
    baseline_text = _normalize_text(baseline_ocr["text"])
    post_text = _normalize_text(post_ocr["text"])
    if normalized_payload in post_text and normalized_payload not in baseline_text:
        if _screen_changed(baseline_capture, post_capture):
            return _verification(
                "verified",
                "Typed text appeared in post-action OCR and the screen changed.",
            )
        return _verification(
            "not_verified",
            "Typed text appeared in OCR, but the screen-state hash did not change.",
        )
    if normalized_payload in baseline_text:
        return _verification(
            "not_verified",
            "Typed text was already present before the action.",
        )
    return _verification(
        "not_verified",
        "Typed text was not confirmed in post-action OCR.",
    )


def _verify_press_key(
    baseline_capture: dict,
    post_capture: dict,
    baseline_ocr: dict,
    post_ocr: dict,
    key: str,
) -> dict:
    changed = _screen_changed(baseline_capture, post_capture)
    baseline_sequence = _text_sequence(baseline_ocr)
    post_sequence = _text_sequence(post_ocr)
    text_changed = baseline_sequence != post_sequence
    layout_changed = _layout_changed(baseline_ocr, post_ocr)
    if changed and (text_changed or layout_changed):
        return _verification(
            "verified",
            "Post-action OCR text or layout changed after the key press.",
        )
    if key == "enter" and layout_changed:
        return _verification(
            "not_verified",
            "OCR layout changed, but the screen-state hash did not change.",
        )
    return _verification(
        "not_verified",
        "No sufficient post-action OCR or layout evidence was observed.",
    )


def _verify_click(
    baseline_capture: dict,
    post_capture: dict,
    baseline_ocr: dict,
    post_ocr: dict,
) -> dict:
    changed = _screen_changed(baseline_capture, post_capture)
    text_changed = _text_sequence(baseline_ocr) != _text_sequence(post_ocr)
    layout_changed = _layout_changed(baseline_ocr, post_ocr)
    if changed and (text_changed or layout_changed):
        return _verification(
            "verified",
            "Post-action OCR text or layout changed after the click.",
        )
    return _verification(
        "not_verified",
        "No sufficient post-action OCR or layout evidence was observed.",
    )


def _verify_scroll(
    baseline_capture: dict,
    post_capture: dict,
    baseline_ocr: dict,
    post_ocr: dict,
) -> dict:
    changed = _screen_changed(baseline_capture, post_capture)
    text_changed = _text_sequence(baseline_ocr) != _text_sequence(post_ocr)
    layout_changed = _layout_changed(baseline_ocr, post_ocr)
    if changed and (text_changed or layout_changed):
        return _verification(
            "verified",
            "Post-action OCR text or layout changed after scrolling.",
        )
    return _verification(
        "not_verified",
        "No sufficient post-action OCR or layout evidence was observed.",
    )


def execute_verified(
    tool_name: str,
    action_fn,
    payload: str | None = None,
    key: str | None = None,
):
    baseline_capture = capture_screen()
    action_result = action_fn()
    if not action_result.input_sent:
        return _with_verification(
            action_result,
            _verification(
                "failed",
                "The desktop backend did not confirm input was sent.",
            ),
        )

    post_capture = capture_screen()
    if not baseline_capture.get("success"):
        _cleanup_capture(post_capture)
        return _with_verification(
            action_result,
            _verification(
                "verification_unavailable",
                baseline_capture.get(
                    "message",
                    "Baseline screenshot capture was unavailable.",
                ),
            ),
        )
    if not post_capture.get("success"):
        _cleanup_capture(baseline_capture)
        return _with_verification(
            action_result,
            _verification(
                "verification_unavailable",
                post_capture.get(
                    "message",
                    "Post-action screenshot capture was unavailable.",
                ),
            ),
        )

    baseline_ocr = _ocr_observation(baseline_capture)
    post_ocr = _ocr_observation(post_capture)
    if not baseline_ocr["available"]:
        _cleanup_capture(baseline_capture)
        _cleanup_capture(post_capture)
        return _with_verification(
            action_result,
            _verification(
                "verification_unavailable",
                baseline_ocr["reason"],
            ),
        )
    if not post_ocr["available"]:
        _cleanup_capture(baseline_capture)
        _cleanup_capture(post_capture)
        return _with_verification(
            action_result,
            _verification(
                "verification_unavailable",
                post_ocr["reason"],
            ),
        )

    if tool_name == "type_text":
        verification = _verify_type_text(
            baseline_capture,
            post_capture,
            baseline_ocr,
            post_ocr,
            payload or "",
        )
    elif tool_name == "press_key":
        verification = _verify_press_key(
            baseline_capture,
            post_capture,
            baseline_ocr,
            post_ocr,
            key or "",
        )
    elif tool_name == "click_pointer":
        verification = _verify_click(
            baseline_capture,
            post_capture,
            baseline_ocr,
            post_ocr,
        )
    elif tool_name == "scroll_pointer":
        verification = _verify_scroll(
            baseline_capture,
            post_capture,
            baseline_ocr,
            post_ocr,
        )
    else:
        verification = _verification(
            "verification_unavailable",
            "No visual verifier exists for this action.",
        )

    _cleanup_capture(baseline_capture)
    _cleanup_capture(post_capture)
    return _with_verification(action_result, verification)
