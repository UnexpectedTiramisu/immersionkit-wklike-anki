import os
from typing import Any, Optional

from .paths import (
    CUSTOM_READING_MNEMONICS_PATH,
    KANJI_YAML_PATH,
    LLM_PROMPT_TEMPLATE_PATH,
    LLM_SYSTEM_PROMPT_PATH,
    RADICALS_YAML_PATH,
)

import yaml

class ResourceCache:
    def __init__(self) -> None:
        self._known_kanji: Optional[dict[str, Any]] = None
        self._radicals_db: Optional[dict[str, list[str]]] = None
        self._prompt_template: Optional[str] = None
        self._system_prompt: Optional[str] = None
        self._custom_reading_mnemonics: Optional[dict[str, Any]] = None

    def known_kanji(self) -> dict[str, Any]:
        print(f"[DEBUG] Loading known kanji from {KANJI_YAML_PATH}")
        if self._known_kanji is not None:
            return self._known_kanji

        if not os.path.exists(KANJI_YAML_PATH):
            print(f"[DEBUG] Kanji file not found at {KANJI_YAML_PATH}")
            self._known_kanji = {}
            return self._known_kanji

        with open(KANJI_YAML_PATH, "r", encoding="utf-8") as f:
            self._known_kanji = yaml.safe_load(f) or {}
            print("[Debug] Loaded kanji data.")

        return self._known_kanji

    def radicals_db(self) -> dict[str, list[str]]:
        if self._radicals_db is not None:
            return self._radicals_db

        if not os.path.exists(RADICALS_YAML_PATH):
            print(f"[DEBUG] Radicals file not found at {RADICALS_YAML_PATH}")
            self._radicals_db = {}
            return self._radicals_db

        with open(RADICALS_YAML_PATH, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        db: dict[str, list[str]] = {}
        for entry in data.values():
            db[entry["word"]] = entry["meanings"]

        self._radicals_db = db
        return db

    def radical_name(self, char: str) -> str:
        meanings = self.radicals_db().get(char)
        if meanings:
            return meanings[0]
        return "?"

    def prompt_template(self) -> str:
        if self._prompt_template is None:
            with open(LLM_PROMPT_TEMPLATE_PATH, "r", encoding="utf-8") as f:
                self._prompt_template = f.read()
        return self._prompt_template

    def system_prompt(self) -> str:
        if self._system_prompt is None:
            with open(LLM_SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as f:
                self._system_prompt = f.read()
        return self._system_prompt

    def custom_reading_mnemonics(self) -> dict[str, Any]:
        if self._custom_reading_mnemonics is not None:
            return self._custom_reading_mnemonics

        if not os.path.exists(CUSTOM_READING_MNEMONICS_PATH):
            self._custom_reading_mnemonics = {}
            return self._custom_reading_mnemonics

        with open(CUSTOM_READING_MNEMONICS_PATH, "r", encoding="utf-8") as f:
            self._custom_reading_mnemonics = yaml.safe_load(f) or {}
        return self._custom_reading_mnemonics

    def clear(self) -> None:
        self._known_kanji = None
        self._radicals_db = None
        self._prompt_template = None
        self._system_prompt = None
        self._custom_reading_mnemonics = None


resource_cache = ResourceCache()
