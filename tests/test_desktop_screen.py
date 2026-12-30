from app.tools.desktop_control import visual_grounding


def test_visual_grounding_requires_fresh_capture():
    result = visual_grounding.locate_text(
        {"success": False},
        "Settings",
    )
    assert result["success"] is False
    assert "screenshot" in result["reason"].lower()


def test_visual_grounding_rejects_missing_target(tmp_path):
    screenshot = tmp_path / "screen.png"
    screenshot.write_bytes(b"png")
    result = visual_grounding.locate_text(
        {"success": True, "path": str(screenshot)},
        "",
    )
    assert result["success"] is False


def test_visual_grounding_does_not_substring_match_filename(tmp_path):
    from app.tools.desktop_control import visual_grounding
    import subprocess
    screenshot = tmp_path / "fake.png"
    screenshot.write_bytes(b"png")

    original_run = subprocess.run

    def fake_run(*args, **kwargs):
        class Result:
            returncode = 0
            stderr = ""
            stdout = (
                "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\t"
                "top\twidth\theight\tconf\ttext\n"
                "5\t1\t1\t1\t1\t1\t10\t20\t100\t20\t90\tollama_settings.py\n"
            )

        return Result()

    visual_grounding.subprocess.run = fake_run
    try:
        result = visual_grounding.locate_text(
            {
                "success": True,
                "path": str(screenshot),
                "captured_at": __import__("time").time(),
            },
            "Settings",
        )
    finally:
        visual_grounding.subprocess.run = original_run
    assert result["success"] is False
