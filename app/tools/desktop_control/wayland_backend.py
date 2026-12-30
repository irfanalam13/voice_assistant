import os
import shutil
import socket
import subprocess
from pathlib import Path


KEY_CODES = {
    "enter": "28",
    "escape": "1",
    "tab": "15",
    "arrowleft": "105",
    "arrowright": "106",
    "arrowup": "103",
    "arrowdown": "108",
    "backspace": "14",
    "delete": "111",
}

SHORTCUT_CODES = {
    "ctrl+a": ["29:1", "30:1", "30:0", "29:0"],
    "ctrl+c": ["29:1", "46:1", "46:0", "29:0"],
    "ctrl+v": ["29:1", "47:1", "47:0", "29:0"],
    "ctrl+s": ["29:1", "31:1", "31:0", "29:0"],
}


class YdotoolWaylandBackend:
    name = "ydotool-uinput"

    def __init__(self):
        configured = os.getenv("YDOTOOL_SOCKET")
        candidates = [
            configured,
            f"/run/user/{os.getuid()}/.ydotool_socket",
            "/tmp/.ydotool_socket",
        ]
        reachable = None
        for candidate in candidates:
            if not candidate or not Path(candidate).exists():
                continue
            try:
                probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                probe.settimeout(0.15)
                probe.connect(candidate)
                probe.close()
                reachable = candidate
                break
            except OSError:
                continue
        self._socket = reachable or (
            configured or f"/run/user/{os.getuid()}/.ydotool_socket"
        )

    def capabilities(self) -> dict:
        from app.tools.desktop_control.capabilities import detect_desktop_capabilities

        return detect_desktop_capabilities()

    def _run(self, *args: str) -> dict:
        executable = shutil.which("ydotool")
        if executable is None:
            raise RuntimeError("ydotool is not installed.")
        if not Path(self._socket).exists():
            raise RuntimeError(
                "ydotool daemon socket is unavailable. Start ydotoold "
                "and configure /dev/uinput permissions."
            )
        env = os.environ.copy()
        env["YDOTOOL_SOCKET"] = self._socket
        try:
            completed = subprocess.run(
                [executable, *args],
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("ydotool input command timed out.") from error
        except PermissionError as error:
            raise RuntimeError(
                "ydotool input command permission was denied."
            ) from error
        except OSError as error:
            raise RuntimeError(
                f"ydotool input command could not start: {error}"
            ) from error
        if completed.returncode != 0:
            raise RuntimeError(
                completed.stderr.strip() or "ydotool input command failed."
            )
        command = args[0] if args else "unknown"
        return {
            "input_sent": True,
            "command_result": {
                "status": "success",
                "command": command,
                "returncode": completed.returncode,
                "stdout": completed.stdout.strip(),
                "stderr": completed.stderr.strip(),
            },
        }

    def move_relative(self, dx: int, dy: int) -> dict:
        return self._run("mousemove", "-x", str(dx), "-y", str(dy))

    def move_absolute(self, x: int, y: int) -> dict:
        return self._run("mousemove", "--absolute", "-x", str(x), "-y", str(y))

    def click(self, button: str, count: int = 1) -> dict:
        code = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}[button]
        if count == 1:
            return self._run("click", code)
        return self._run("click", "--repeat", str(count), "--next-delay", "50", code)

    def scroll(self, dx: int, dy: int) -> dict:
        if dx == 0 and dy == 0:
            return {"input_sent": True}
        self._run(
            "mousemove",
            "--wheel",
            "-x",
            str(dx),
            "-y",
            str(dy),
        )
        return {"input_sent": True}

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> dict:
        self.move_absolute(x1, y1)
        self._run("click", "0x40")
        self.move_absolute(x2, y2)
        self._run("click", "0x80")
        return {"input_sent": True}

    def type_text(self, text: str) -> dict:
        return self._run("type", text)

    def press_key(self, key: str) -> dict:
        if key in SHORTCUT_CODES:
            return self._run("key", *SHORTCUT_CODES[key])
        code = KEY_CODES[key]
        return self._run("key", f"{code}:1", f"{code}:0")

    def release_all(self) -> dict:
        releases = ["29:0", "56:0", "42:0", "54:0", "125:0"]
        self._run("key", *releases)
        self._run("click", "0x80")
        return {"input_sent": True}
