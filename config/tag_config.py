import os

import yaml

from ..paths import TAG_CONFIG_PATH


DEFAULT_ANKI_TAGS = {
    "processed": "aa_processed",
    "source_staging": "aa_source_staging_{note_id}",
    "requires_kanji": "requires_kanji_{kanji}",
    "requires_manual_radical_assignment": "requires_manual_radical_assignment",
    "requires_manual_homophone_config": "requires_manual_homophone_config",
    "requires_vocabulary_reading_mnemonic": "requires_vocabulary_reading_mnemonic",
    "unlock_at_wk": "unlock_at_wk_{level}",
    "mnemonic_failed": "autocard_mnemonic_failed",
}

DEFAULT_AUTOGENERATION_EXCLUDE_TAGS = [
    "mnemonic_failed",
]

DEFAULT_LLM_MODEL = "google/gemma-4-31b"


def _load_config():
    if not os.path.exists(TAG_CONFIG_PATH):
        return {
            "anki_tags": DEFAULT_ANKI_TAGS.copy(),
            "autogeneration_exclude_tags": DEFAULT_AUTOGENERATION_EXCLUDE_TAGS.copy(),
            "keyboard_shortcuts": {},
            "llm": {"model": DEFAULT_LLM_MODEL},
        }

    with open(TAG_CONFIG_PATH, "r", encoding="utf-8") as config_file:
        return yaml.safe_load(config_file) or {}


def get_anki_tag(name):
    tags = _load_config().get("anki_tags", {})
    return tags.get(name, DEFAULT_ANKI_TAGS[name])


def get_autogeneration_exclude_tags():
    config = _load_config()
    configured_tags = config.get("autogeneration_exclude_tags", DEFAULT_AUTOGENERATION_EXCLUDE_TAGS)
    anki_tags = config.get("anki_tags", {})

    return [
        anki_tags.get(tag, DEFAULT_ANKI_TAGS.get(tag, tag))
        for tag in configured_tags
    ]


def get_keyboard_shortcut(name):
    shortcuts = _load_config().get("keyboard_shortcuts", {})
    return shortcuts.get(name, "")


def get_llm_model():
    llm_config = _load_config().get("llm", {})
    return llm_config.get("model", DEFAULT_LLM_MODEL)


def format_anki_tag(name, **values):
    return get_anki_tag(name).format(**values)


def source_staging_tag(note_id):
    return format_anki_tag("source_staging", note_id=note_id)


def requires_kanji_tag(kanji):
    return format_anki_tag("requires_kanji", kanji=kanji)


def unlock_at_wk_tag(level):
    return format_anki_tag("unlock_at_wk", level=level)


def tag_prefix(name):
    return get_anki_tag(name).split("{", 1)[0]
