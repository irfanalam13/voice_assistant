
import subprocess

import pytest

from app.tools.application_launcher import launch_application


def create_desktop_entry(tmp_path, desktop_id, *, hidden=False, no_display=False):
    desktop_file = tmp_path / f"{desktop_id}.desktop"

    desktop_file.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={desktop_id}\n"
        "Exec=/usr/bin/example\n"
        f"Hidden={'true' if hidden else 'false'}\n"
        f"NoDisplay={'true' if no_display else 'false'}\n",
        encoding="utf-8",
    )

    return desktop_file


def test_launch_approved_application(tmp_path):
    create_desktop_entry(tmp_path, "google-chrome")

    calls = []

    def fake_runner(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "", "")

    result = launch_application(
        "chrome",
        runner=fake_runner,
        application_dirs=(tmp_path,),
        launcher_path="/usr/bin/gtk-launch",
    )

    assert result["application"] == "Google Chrome"
    assert result["status"] == "launched"
    assert calls[0][0] == [
        "/usr/bin/gtk-launch",
        "google-chrome",
    ]
    assert calls[0][1]["timeout"] == 8


def test_reject_unapproved_application():
    with pytest.raises(ValueError, match="not in IRRU's approved list"):
        launch_application("terminal")


def test_reject_empty_application():
    with pytest.raises(ValueError, match="specify an application"):
        launch_application(" ")


def test_reject_missing_application(tmp_path):
    with pytest.raises(ValueError, match="not installed"):
        launch_application(
            "chrome",
            application_dirs=(tmp_path,),
            launcher_path="/usr/bin/gtk-launch",
        )


@pytest.mark.parametrize(
    "hidden,no_display",
    [
        (True, False),
        (False, True),
    ],
)
def test_reject_hidden_desktop_entry(tmp_path, hidden, no_display):
    create_desktop_entry(
        tmp_path,
        "google-chrome",
        hidden=hidden,
        no_display=no_display,
    )

    with pytest.raises(ValueError, match="no launchable desktop entry"):
        launch_application(
            "chrome",
            application_dirs=(tmp_path,),
            launcher_path="/usr/bin/gtk-launch",
        )


def test_launcher_failure_is_reported(tmp_path):
    create_desktop_entry(tmp_path, "google-chrome")

    def failed_runner(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "Launch failed")

    with pytest.raises(ValueError, match="Could not launch"):
        launch_application(
            "chrome",
            runner=failed_runner,
            application_dirs=(tmp_path,),
            launcher_path="/usr/bin/gtk-launch",
        )


def test_shell_is_never_used(tmp_path):
    create_desktop_entry(tmp_path, "google-chrome")

    calls = []

    def fake_runner(command, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(command, 0, "", "")

    launch_application(
        "chrome",
        runner=fake_runner,
        application_dirs=(tmp_path,),
        launcher_path="/usr/bin/gtk-launch",
    )

    assert calls[0].get("shell") is not True
