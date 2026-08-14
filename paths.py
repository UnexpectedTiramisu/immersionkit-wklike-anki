import os
import sys


ADDON_DIR = os.path.abspath(os.path.dirname(__file__))
LIB_PATH = os.path.join(ADDON_DIR, "lib")


def ensure_vendor_path() -> None:
    if LIB_PATH not in sys.path:
        sys.path.insert(0, LIB_PATH)


ensure_vendor_path()

KANJI_YAML_PATH = os.path.abspath(os.path.join(ADDON_DIR, "..", "wanikani", "kanji.yaml"))
VOCABULARY_YAML_PATH = os.path.abspath(os.path.join(ADDON_DIR, "..", "wanikani", "vocabulary.yaml"))
RADICALS_YAML_PATH = os.path.abspath(os.path.join(ADDON_DIR, "..", "wanikani", "radicals.yaml"))
RESOURCE_DATABASE_PATH = os.path.join(ADDON_DIR, "resources.sqlite3")
LOGFILE_PATH = os.path.join(ADDON_DIR, "addon.log")
CONFIG_PATH = os.path.join(ADDON_DIR, "addon_config.yaml")
TAG_CONFIG_PATH = os.path.join(ADDON_DIR, "config.yaml")
CUSTOM_READING_MNEMONICS_PATH = os.path.join(ADDON_DIR, "custom_reading_mnemonics.yaml")
LLM_PROMPT_TEMPLATE_PATH = os.path.join(ADDON_DIR, "llm_config", "llm_prompt_template.md")
LLM_SYSTEM_PROMPT_PATH = os.path.join(ADDON_DIR, "llm_config", "llm_system_prompt.md")
VOCABULARY_LLM_PROMPT_TEMPLATE_PATH = os.path.join(ADDON_DIR, "llm_config", "vocabulary_llm_prompt_template.md")
VOCABULARY_LLM_SYSTEM_PROMPT_PATH = os.path.join(ADDON_DIR, "llm_config", "vocabulary_llm_system_prompt.md")
KANJIVG_BASE_PATH = os.path.join(ADDON_DIR, "radical_decomposition", "kanjivg-master", "kanji")
