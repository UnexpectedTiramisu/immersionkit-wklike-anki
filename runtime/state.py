from ..config.addon_config import AddonConfig
from ..paths import CONFIG_PATH


config = AddonConfig(CONFIG_PATH)
notes_to_process: list[dict] = []
CUR_WK_LEVEL = config.get("wk_level", 1)


def get_mode() -> str:
    return config.get("mode", "client")


def set_mode(mode: str) -> None:
    config.set("mode", mode)


def get_wk_level() -> int:
    return CUR_WK_LEVEL


def set_wk_level(level: int) -> None:
    global CUR_WK_LEVEL
    CUR_WK_LEVEL = level
    config.set("wk_level", level)
