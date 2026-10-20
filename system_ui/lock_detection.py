import ctypes
import os
import platform
import subprocess


def is_system_locked():
    system = platform.system()

    if system == "Darwin":
        return _is_macos_locked()

    if system == "Linux":
        return _is_linux_locked()

    if system == "Windows":
        return _is_windows_locked()

    return False


def _is_macos_locked():
    try:
        result = subprocess.run(
            ["ioreg", "-n", "Root", "-d1"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False

    return '"IOConsoleLocked" = Yes' in result.stdout


def _is_linux_locked():
    session_id = os.environ.get("XDG_SESSION_ID")
    if not session_id:
        return False

    try:
        result = subprocess.run(
            ["loginctl", "show-session", session_id, "-p", "LockedHint", "--value"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False

    return result.stdout.strip().lower() == "yes"


def _is_windows_locked():
    desktop = ctypes.windll.user32.OpenInputDesktop(0, False, 0x0100)
    if not desktop:
        return True

    try:
        return not bool(ctypes.windll.user32.SwitchDesktop(desktop))
    finally:
        ctypes.windll.user32.CloseDesktop(desktop)
