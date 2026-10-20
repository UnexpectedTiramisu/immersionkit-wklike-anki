import subprocess

from ..diagnostics.addon_logging import log_action


def send_notification(title, message):
    """Send a macOS notification."""
    try:
        message = message.replace('"', '\\"')
        applescript = f'display notification "{message}" with title "{title}"'
        subprocess.run(["osascript", "-e", applescript], check=False)
        log_action(f"[NOTIFICATION] {title}: {message}")
    except Exception as e:
        log_action(f"[ERROR] Failed to send notification: {e}")
