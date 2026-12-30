import csv
import re
import subprocess
import time
from pathlib import Path


def locate_text(screen_capture: dict, target: str, confidence_threshold: float = 70.0) -> dict:
    if not screen_capture.get("success") or not screen_capture.get("path"):
        return {
            "success": False,
            "reason": "No fresh supported screenshot observation.",
        }
    captured_at = screen_capture.get("captured_at")
    if not isinstance(captured_at, (int, float)) or time.time() - captured_at > 5:
        return {"success": False, "reason": "No fresh supported screenshot observation."}
    path = Path(screen_capture["path"])
    if not path.is_file():
        return {"success": False, "reason": "Screenshot file is unavailable."}
    if not isinstance(target, str) or not target.strip():
        return {"success": False, "reason": "Target text is missing."}

    completed = subprocess.run(
        ["tesseract", str(path), "stdout", "--psm", "11", "tsv"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if completed.returncode != 0:
        return {
            "success": False,
            "reason": completed.stderr.strip() or "Local OCR failed.",
        }

    target_lower = target.strip().lower()
    matches = []
    reader = csv.DictReader(completed.stdout.splitlines(), delimiter="\t")
    for row in reader:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            confidence = float(row.get("conf") or -1)
            left = int(row["left"])
            top = int(row["top"])
            width = int(row["width"])
            height = int(row["height"])
        except (TypeError, ValueError, KeyError):
            continue
        target_pattern = re.compile(
            rf"(?<![\w]){re.escape(target_lower)}(?![\w])",
            re.IGNORECASE,
        )
        if target_pattern.search(text) and confidence >= confidence_threshold:
            matches.append({
                "text": text,
                "confidence": confidence,
                "x": left + width // 2,
                "y": top + height // 2,
            })

    if not matches:
        return {"success": False, "reason": "Target was not found with sufficient confidence."}
    if len(matches) > 1:
        return {
            "success": False,
            "reason": "Multiple targets matched.",
            "matches": matches,
        }
    return {
        "success": True,
        "target": matches[0],
        "verified_observation": True,
    }


def describe_screen(screen_capture: dict) -> dict:
    if not screen_capture.get("success") or not screen_capture.get("path"):
        return {"success": False, "reason": "No fresh supported screenshot observation."}
    captured_at = screen_capture.get("captured_at")
    if not isinstance(captured_at, (int, float)) or time.time() - captured_at > 5:
        return {"success": False, "reason": "No fresh supported screenshot observation."}
    path = Path(screen_capture["path"])
    completed = subprocess.run(
        ["tesseract", str(path), "stdout", "--psm", "11"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if completed.returncode != 0:
        return {"success": False, "reason": completed.stderr.strip() or "Local OCR failed."}
    text = completed.stdout.strip()
    if not text:
        return {"success": False, "reason": "No readable text was observed."}
    return {"success": True, "text": text, "verified_observation": True}


def observe_screen_layout(screen_capture: dict) -> dict:
    if not screen_capture.get("success") or not screen_capture.get("path"):
        return {"success": False, "reason": "No fresh supported screenshot observation."}
    captured_at = screen_capture.get("captured_at")
    if not isinstance(captured_at, (int, float)) or time.time() - captured_at > 5:
        return {"success": False, "reason": "No fresh supported screenshot observation."}
    path = Path(screen_capture["path"])
    completed = subprocess.run(
        ["tesseract", str(path), "stdout", "--psm", "11", "tsv"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if completed.returncode != 0:
        return {
            "success": False,
            "reason": completed.stderr.strip() or "Local OCR failed.",
        }
    rows = []
    reader = csv.DictReader(completed.stdout.splitlines(), delimiter="\t")
    for row in reader:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            rows.append({
                "text": text,
                "confidence": float(row.get("conf") or -1),
                "left": int(row["left"]),
                "top": int(row["top"]),
                "width": int(row["width"]),
                "height": int(row["height"]),
            })
        except (TypeError, ValueError, KeyError):
            continue
    return {
        "success": True,
        "text": " ".join(row["text"] for row in rows),
        "rows": rows,
        "verified_observation": True,
    }
