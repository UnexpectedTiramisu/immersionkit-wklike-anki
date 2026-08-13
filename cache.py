import os
from io import StringIO
from typing import Any, Optional, overload, Union

from ruamel.yaml import YAML

from .paths import (
    CUSTOM_READING_MNEMONICS_PATH,
    KANJI_YAML_PATH,
    LLM_PROMPT_TEMPLATE_PATH,
    LLM_SYSTEM_PROMPT_PATH,
    RADICALS_YAML_PATH,
    VOCABULARY_LLM_PROMPT_TEMPLATE_PATH,
    VOCABULARY_LLM_SYSTEM_PROMPT_PATH,
    VOCABULARY_YAML_PATH,
)

yaml = YAML(typ="safe")
yaml.default_flow_style = False

class ResourceCache:
    def __init__(self) -> None:
        self._known_kanji: Optional[dict[str, Any]] = None
        self._known_vocabulary: Optional[dict[str, Any]] = None
        self._radicals_db: Optional[dict[str, list[str]]] = None
        self._radicals_by_id: Optional[dict[str, dict[str, Any]]] = None
        self._radicals_by_image_filename: Optional[dict[str, dict[str, Any]]] = None
        self._radicals_perceptual_hashes: Optional[dict[str, Any]] = None
        self._prompt_template: Optional[str] = None
        self._system_prompt: Optional[str] = None
        self._vocabulary_prompt_template: Optional[str] = None
        self._vocabulary_system_prompt: Optional[str] = None
        self._custom_reading_mnemonics: Optional[dict[str, Any]] = None

    def load_vocabulary(self) -> dict[str, Any]:
        print(f"[DEBUG] Loading known vocabulary from {VOCABULARY_YAML_PATH}")
        if self._known_vocabulary is not None:
            return self._known_vocabulary

        if not os.path.exists(VOCABULARY_YAML_PATH):
            print(f"[DEBUG] Vocabulary file not found at {VOCABULARY_YAML_PATH}")
            self._known_vocabulary = {}
            return self._known_vocabulary

        with open(VOCABULARY_YAML_PATH, "r", encoding="utf-8") as f:
            self._known_vocabulary = yaml.load(f) or {}
            print("[Debug] Loaded vocabulary data.")

        return self._known_vocabulary

    def known_vocabulary(self) -> dict[str, Any]:
        return self.load_vocabulary()

    def known_kanji(self) -> dict[str, Any]:
        print(f"[DEBUG] Loading known kanji from {KANJI_YAML_PATH}")
        if self._known_kanji is not None:
            return self._known_kanji

        if not os.path.exists(KANJI_YAML_PATH):
            print(f"[DEBUG] Kanji file not found at {KANJI_YAML_PATH}")
            self._known_kanji = {}
            return self._known_kanji

        with open(KANJI_YAML_PATH, "r", encoding="utf-8") as f:
            self._known_kanji = yaml.load(f) or {}
            print("[Debug] Loaded kanji data.")

        return self._known_kanji

    def _load_radicals(self) -> None:
        if (
            self._radicals_db is not None
            and self._radicals_by_id is not None
            and self._radicals_by_image_filename is not None
        ):
            return

        self._radicals_db = {}
        self._radicals_by_id = {}
        self._radicals_by_image_filename = {}

        if not os.path.exists(RADICALS_YAML_PATH):
            print(f"[DEBUG] Radicals file not found at {RADICALS_YAML_PATH}")
            return

        with open(RADICALS_YAML_PATH, "r", encoding="utf-8") as f:
            data = yaml.load(f) or {}

        for radical_id, entry in data.items():
            self._radicals_by_id[str(radical_id)] = entry

            word = entry.get("word")
            if word:
                self._radicals_db[word] = entry["meanings"]

            image_filename = entry.get("image_filename")
            if image_filename:
                self._radicals_by_image_filename[image_filename] = entry
                self._radicals_by_image_filename[f"{image_filename}.png"] = entry

    def radicals_db(self) -> dict[str, list[str]]:
        if self._radicals_db is not None:
            return self._radicals_db

        self._load_radicals()
        return self._radicals_db

    def radical_entry(self, radical_id: Union[str, int]) -> Optional[dict[str, Any]]:
        self._load_radicals()
        return self._radicals_by_id.get(str(radical_id)) if self._radicals_by_id else None

    def radical_id_for_char(self, char: str) -> Optional[int]:
        self._load_radicals()
        if not self._radicals_by_id:
            return None

        for radical_id, entry in self._radicals_by_id.items():
            if entry.get("word") == char:
                return int(radical_id)

        return None

    def radical_entries(self) -> dict[str, dict[str, Any]]:
        self._load_radicals()
        return self._radicals_by_id or {}

    def radicals_perceptual_hashes(self) -> Optional[dict[str, Any]]:
        return self._radicals_perceptual_hashes

    def set_radicals_perceptual_hashes(self, hashes: dict[str, Any]) -> None:
        self._radicals_perceptual_hashes = hashes

    @overload
    def radical_name(self, char: str) -> str:
        ...

    @overload
    def radical_name(self, *, radical_id: Union[str, int]) -> str:
        ...

    @overload
    def radical_name(self, *, image_filename: str) -> str:
        ...

    def radical_name(
        self,
        char: Optional[str] = None,
        *,
        radical_id: Union[str, int, None] = None,
        image_filename: Optional[str] = None,
    ) -> str:
        lookups = [char is not None, radical_id is not None, image_filename is not None]
        if sum(lookups) != 1:
            raise ValueError("Provide exactly one of char, radical_id, or image_filename")

        self._load_radicals()

        meanings: Optional[list[str]] = None
        if char is not None:
            meanings = self.radicals_db().get(char)
        elif radical_id is not None:
            entry = self._radicals_by_id.get(str(radical_id)) if self._radicals_by_id else None
            meanings = entry.get("meanings") if entry else None
        elif image_filename is not None:
            normalized_image_filename = os.path.splitext(os.path.basename(image_filename))[0]
            entry = (
                self._radicals_by_image_filename.get(normalized_image_filename)
                if self._radicals_by_image_filename
                else None
            )
            meanings = entry.get("meanings") if entry else None

        if meanings:
            return meanings[0]
        return "?"

    @overload
    def radical_image_path(self, image_filename: str) -> str:
        ...

    @overload
    def radical_image_path(self, *, radical_id: Union[str, int]) -> Optional[str]:
        ...

    def radical_image_path(
        self,
        image_filename: Optional[str] = None,
        *,
        radical_id: Union[str, int, None] = None,
    ) -> Optional[str]:
        if (image_filename is None) == (radical_id is None):
            raise ValueError("Provide exactly one of image_filename or radical_id")

        if radical_id is not None:
            self._load_radicals()
            entry = self._radicals_by_id.get(str(radical_id)) if self._radicals_by_id else None
            image_filename = entry.get("image_filename") if entry else None
            if not image_filename:
                return None

        filename = os.path.basename(image_filename)
        if not filename.endswith(".png"):
            filename = f"{filename}.png"

        return os.path.join(os.path.dirname(RADICALS_YAML_PATH), "images", filename)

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

    def vocabulary_prompt_template(self) -> str:
        if self._vocabulary_prompt_template is None:
            with open(VOCABULARY_LLM_PROMPT_TEMPLATE_PATH, "r", encoding="utf-8") as f:
                self._vocabulary_prompt_template = f.read()
        return self._vocabulary_prompt_template

    def vocabulary_system_prompt(self) -> str:
        if self._vocabulary_system_prompt is None:
            with open(VOCABULARY_LLM_SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as f:
                self._vocabulary_system_prompt = f.read()
        return self._vocabulary_system_prompt

    def custom_reading_mnemonics(self) -> dict[str, Any]:
        if self._custom_reading_mnemonics is not None:
            return self._custom_reading_mnemonics

        if not os.path.exists(CUSTOM_READING_MNEMONICS_PATH):
            self._custom_reading_mnemonics = {}
            return self._custom_reading_mnemonics

        with open(CUSTOM_READING_MNEMONICS_PATH, "r", encoding="utf-8") as f:
            self._custom_reading_mnemonics = yaml.load(f) or {}
        return self._custom_reading_mnemonics

    def set_custom_reading_mnemonic(self, reading: str, english_word: str, homophone_part: str) -> None:
        custom_mnemonics = self.custom_reading_mnemonics()
        replace_existing = reading in custom_mnemonics
        entry = {
            "english_word": english_word,
            "homophone_part": homophone_part,
        }
        custom_mnemonics[reading] = entry

        if replace_existing:
            with open(CUSTOM_READING_MNEMONICS_PATH, "w", encoding="utf-8") as f:
                yaml.dump(custom_mnemonics, f)
        else:
            stream = StringIO()
            yaml.dump({reading: entry}, stream)

            with open(CUSTOM_READING_MNEMONICS_PATH, "a+", encoding="utf-8") as f:
                f.seek(0, os.SEEK_END)
                if f.tell() > 0:
                    f.seek(f.tell() - 1)
                    if f.read(1) != "\n":
                        f.write("\n")
                f.write(stream.getvalue())

        self._custom_reading_mnemonics = custom_mnemonics

    def clear(self) -> None:
        self._known_kanji = None
        self._known_vocabulary = None
        self._radicals_db = None
        self._radicals_by_id = None
        self._radicals_by_image_filename = None
        self._radicals_perceptual_hashes = None
        self._prompt_template = None
        self._system_prompt = None
        self._vocabulary_prompt_template = None
        self._vocabulary_system_prompt = None
        self._custom_reading_mnemonics = None


resource_cache = ResourceCache()
