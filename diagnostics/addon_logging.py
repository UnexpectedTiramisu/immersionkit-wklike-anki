from ..paths import LOGFILE_PATH


def log_action(msg: str) -> None:
    print(f"[DEBUG] Logging: {msg}")
    with open(LOGFILE_PATH, "a", encoding="utf-8") as f:
        f.write(msg + "\n")
