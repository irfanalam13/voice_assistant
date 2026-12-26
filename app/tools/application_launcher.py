
"""Safe, allowlisted Linux desktop application launcher."""

import configparser
import shutil
import subprocess
from pathlib import Path
from typing import Callable


APPLICATIONS = {
    "chrome": ("google-chrome", "Google Chrome"),
    "google chrome": ("google-chrome", "Google Chrome"),
    "brave": ("brave-browser", "Brave Browser"),
    "vscode": ("com.microsoft.VSCode", "Visual Studio Code"),
    "vs code": ("com.microsoft.VSCode", "Visual Studio Code"),
    "visual studio code": ("com.microsoft.VSCode", "Visual Studio Code"),
    "kiro": ("kiro", "Kiro"),
    "blender": ("blender", "Blender"),
    "krita": ("org.kde.krita", "Krita"),
    "vlc": ("vlc", "VLC"),
    "pgadmin": ("pgadmin4", "pgAdmin 4"),
    "pgadmin4": ("pgadmin4", "pgAdmin 4"),
    "virtualbox": ("virtualbox", "VirtualBox"),
    "remmina": ("org.remmina.Remmina", "Remmina"),
}

APPLICATION_DIRECTORIES = (
    Path("/usr/share/applications"),
    Path.home() / ".local/share/applications",
)


def _find_desktop_entry(
    desktop_id: str,
    directories: tuple[Path, ...],
) -> Path | None:
    """Find an approved desktop entry in trusted application directories."""

    for directory in directories:
        candidate = directory / f"{desktop_id}.desktop"

        if candidate.is_file():
            return candidate

    return None


def _is_launchable(desktop_file: Path) -> bool:
    """Reject hidden, non-application, or menu-hidden desktop entries."""

    parser = configparser.ConfigParser(interpolation=None)

    try:
        parser.read(desktop_file, encoding="utf-8")
        entry = parser["Desktop Entry"]
    except (OSError, KeyError, configparser.Error):
        return False

    if entry.get("Type") != "Application":
        return False

    if entry.getboolean("Hidden", fallback=False):
        return False

    if entry.getboolean("NoDisplay", fallback=False):
        return False

    return True


def launch_application(
    application: str,
    *,
    runner: Callable | None = None,
    application_dirs: tuple[Path, ...] | None = None,
    launcher_path: str | None = None,
) -> dict:
    """Launch one explicitly approved desktop application."""

    if not isinstance(application, str) or not application.strip():
        raise ValueError("Please specify an application to open.")

    normalized = " ".join(application.casefold().split())

    if normalized not in APPLICATIONS:
        raise ValueError(
            f"Application '{application}' is not in IRRU's approved list."
        )

    desktop_id, display_name = APPLICATIONS[normalized]

    directories = application_dirs or APPLICATION_DIRECTORIES
    desktop_file = _find_desktop_entry(desktop_id, directories)

    if desktop_file is None:
        raise ValueError(f"{display_name} is not installed.")

    if not _is_launchable(desktop_file):
        raise ValueError(f"{display_name} has no launchable desktop entry.")

    executable = launcher_path or shutil.which("gtk-launch")

    if not executable:
        raise ValueError("gtk-launch is not installed.")

    execute = runner or subprocess.run

    try:
        result = execute(
            [executable, desktop_id],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError("Application launch timed out.") from error
    except OSError as error:
        raise ValueError(f"Could not launch {display_name}.") from error

    if result.returncode != 0:
        raise ValueError(f"Could not launch {display_name}.")

    return {
        "application": display_name,
        "desktop_id": desktop_id,
        "status": "launched",
    }
