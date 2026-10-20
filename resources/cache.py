import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from io import StringIO
from typing import Any, Iterator, Optional, overload, Union

from ruamel.yaml import YAML

from ..paths import (
    CUSTOM_READING_MNEMONICS_PATH,
    KANJI_YAML_PATH,
    LLM_PROMPT_TEMPLATE_PATH,
    LLM_SYSTEM_PROMPT_PATH,
    RADICALS_YAML_PATH,
    RESOURCE_DATABASE_PATH,
    VOCABULARY_LLM_PROMPT_TEMPLATE_PATH,
    VOCABULARY_LLM_SYSTEM_PROMPT_PATH,
    VOCABULARY_YAML_PATH,
)
from ..japanese.text import first_reading, get_kanji_chars, kata_to_hira

yaml = YAML(typ="safe")
yaml.default_flow_style = False


RESOURCE_DATABASE_SCHEMA_VERSION = 6
_READING_TAG_PATTERN = re.compile(r"<reading>(.*?)</reading>", re.DOTALL)
_READING_KANA_PATTERN = re.compile(r"\(([ぁ-ゖァ-ヺー.]+)\)")
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
_TRAILING_READING_CONTEXT_PATTERN = re.compile(r"[\s\"'“”‘’.,!?;:。]+$")


class ResourceDatabaseUnavailable(RuntimeError):
    pass


def extract_reading_mnemonic_entry(reading_mnemonic: Optional[str]) -> Optional[dict[str, str]]:
    entries = extract_reading_mnemonic_entries(reading_mnemonic)
    return entries[0] if entries else None


def extract_reading_mnemonic_entries(reading_mnemonic: Optional[str]) -> list[dict[str, str]]:
    if not reading_mnemonic:
        return []

    entries = []
    previous_reading_end = 0
    for reading_match in _READING_KANA_PATTERN.finditer(reading_mnemonic):
        mnemonic_text = reading_mnemonic[previous_reading_end : reading_match.start()]
        tag_matches = list(_READING_TAG_PATTERN.finditer(mnemonic_text))
        previous_reading_end = reading_match.end()

        if not tag_matches:
            continue

        first_tag = tag_matches[0]
        phrase_markup = mnemonic_text[first_tag.start() :].strip()
        phrase_markup = _TRAILING_READING_CONTEXT_PATTERN.sub("", phrase_markup).strip()
        english_phrase = _strip_mnemonic_markup(phrase_markup)
        reading = kata_to_hira(reading_match.group(1))

        if not phrase_markup or not english_phrase or not reading:
            continue

        entries.append(
            {
                "english_phrase": english_phrase,
                "reading": reading,
                "reading_mnemonic": f"{phrase_markup} ({reading})",
            }
        )
    return entries


def _reading_mnemonic_with_reading(reading_mnemonic: str, reading: str) -> str:
    return _READING_KANA_PATTERN.sub(f"({reading})", reading_mnemonic, count=1)


def _strip_mnemonic_markup(text: str) -> str:
    text = _HTML_TAG_PATTERN.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return _TRAILING_READING_CONTEXT_PATTERN.sub("", text).strip()


def _word_contains_literal_kana_reading(word: str, reading: str) -> bool:
    if not word or not reading or not get_kanji_chars(word):
        return False

    normalized_reading = kata_to_hira(reading)
    kana_tokens = re.findall(r"[ぁ-ゖァ-ヺー]+", word)
    return normalized_reading in {kata_to_hira(token) for token in kana_tokens}


@contextmanager
def _connect_resource_database() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(RESOURCE_DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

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

    def sqlite_available(self) -> bool:
        if not os.path.exists(RESOURCE_DATABASE_PATH):
            return False

        try:
            with _connect_resource_database() as conn:
                row = conn.execute("PRAGMA user_version").fetchone()
            return row is not None and row[0] == RESOURCE_DATABASE_SCHEMA_VERSION
        except sqlite3.Error:
            return False

    def require_sqlite_database(self) -> None:
        if not self.sqlite_available():
            raise ResourceDatabaseUnavailable(
                "Anki Autocard resource database is unavailable. "
                "Build the SQLite resource database from the Anki Autocard menu before using add-on actions."
            )

    def build_sqlite_database(self) -> dict[str, int]:
        required_paths = [KANJI_YAML_PATH, VOCABULARY_YAML_PATH, RADICALS_YAML_PATH]
        missing_paths = [path for path in required_paths if not os.path.exists(path)]
        if missing_paths:
            raise FileNotFoundError("Missing resource YAML file(s): " + ", ".join(missing_paths))

        with open(KANJI_YAML_PATH, "r", encoding="utf-8") as f:
            kanji_data = yaml.load(f) or {}
        with open(VOCABULARY_YAML_PATH, "r", encoding="utf-8") as f:
            vocabulary_data = yaml.load(f) or {}
        with open(RADICALS_YAML_PATH, "r", encoding="utf-8") as f:
            radicals_data = yaml.load(f) or {}
        custom_homophones = self.custom_reading_mnemonics()

        db_dir = os.path.dirname(RESOURCE_DATABASE_PATH)
        os.makedirs(db_dir, exist_ok=True)

        fd, temp_path = tempfile.mkstemp(prefix="resources.", suffix=".sqlite3", dir=db_dir)
        os.close(fd)

        try:
            conn = sqlite3.connect(temp_path)
            with conn:
                self._create_schema(conn)
                self._insert_kanji_data(conn, kanji_data)
                self._insert_vocabulary_data(conn, vocabulary_data, kanji_data=kanji_data)
                self._insert_radicals_data(conn, radicals_data)
                self._insert_custom_homophones(conn, custom_homophones)
                conn.execute(f"PRAGMA user_version = {RESOURCE_DATABASE_SCHEMA_VERSION}")
            conn.close()
            os.replace(temp_path, RESOURCE_DATABASE_PATH)
        except Exception:
            try:
                os.remove(temp_path)
            except OSError:
                pass
            raise

        self.clear()
        return {
            "kanji": len(kanji_data),
            "vocabulary": len(vocabulary_data),
            "radicals": len(radicals_data),
            "custom_homophones": len(custom_homophones),
        }

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE kanji (
                id TEXT PRIMARY KEY,
                word TEXT NOT NULL UNIQUE,
                primary_meaning TEXT,
                wk_level INTEGER
            );
            CREATE TABLE kanji_readings (
                reading TEXT NOT NULL,
                kanji_id TEXT NOT NULL,
                reading_type TEXT NOT NULL,
                PRIMARY KEY (reading, kanji_id, reading_type)
            );
            CREATE INDEX idx_kanji_readings_kanji_id ON kanji_readings(kanji_id);

            CREATE TABLE kanji_homophones (
                reading TEXT NOT NULL,
                kanji_id TEXT NOT NULL,
                english_phrase TEXT NOT NULL,
                reading_mnemonic TEXT NOT NULL,
                sort_order INTEGER NOT NULL,
                PRIMARY KEY (reading, kanji_id)
            );
            CREATE INDEX idx_kanji_homophones_reading_order ON kanji_homophones(reading, sort_order);

            CREATE TABLE vocabulary (
                id TEXT PRIMARY KEY,
                word TEXT NOT NULL
            );
            CREATE INDEX idx_vocabulary_word ON vocabulary(word);

            CREATE TABLE vocabulary_kanji_readings (
                kanji TEXT NOT NULL,
                reading TEXT NOT NULL,
                vocabulary_id TEXT NOT NULL,
                source_word TEXT NOT NULL,
                sort_order INTEGER NOT NULL,
                PRIMARY KEY (kanji, reading, vocabulary_id)
            );
            CREATE INDEX idx_vocabulary_kanji_readings_kanji
                ON vocabulary_kanji_readings(kanji, sort_order);
            CREATE INDEX idx_vocabulary_kanji_readings_vocabulary_id
                ON vocabulary_kanji_readings(vocabulary_id);

            CREATE TABLE vocabulary_homophones (
                reading TEXT NOT NULL,
                vocabulary_id TEXT NOT NULL,
                source_word TEXT NOT NULL,
                english_phrase TEXT NOT NULL,
                reading_mnemonic TEXT NOT NULL,
                sort_order INTEGER NOT NULL,
                PRIMARY KEY (reading, vocabulary_id)
            );
            CREATE INDEX idx_vocabulary_homophones_lookup
                ON vocabulary_homophones(reading, sort_order);

            CREATE TABLE custom_homophones (
                reading TEXT PRIMARY KEY,
                english_phrase TEXT NOT NULL,
                reading_mnemonic TEXT NOT NULL
            );

            CREATE TABLE radicals (
                id TEXT PRIMARY KEY,
                word TEXT,
                image_filename TEXT,
                search_blob TEXT NOT NULL
            );
            CREATE INDEX idx_radicals_word ON radicals(word);
            CREATE INDEX idx_radicals_image_filename ON radicals(image_filename);

            CREATE TABLE radical_meanings (
                radical_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                meaning TEXT NOT NULL,
                PRIMARY KEY (radical_id, position)
            );

            CREATE TABLE radical_images (
                image_filename TEXT PRIMARY KEY,
                radical_id TEXT NOT NULL
            );
            """
        )

    def _insert_kanji_data(self, conn: sqlite3.Connection, kanji_data: dict[str, Any]) -> None:
        for sort_order, (kanji_id, entry) in enumerate(kanji_data.items()):
            word = entry.get("word")
            if not word:
                continue

            primary_meaning = self._first_kanji_meaning(entry)

            conn.execute(
                "INSERT INTO kanji(id, word, primary_meaning, wk_level) VALUES (?, ?, ?, ?)",
                (str(kanji_id), word, primary_meaning, entry.get("wk_level")),
            )
            for reading in entry.get("readings_on", []) or []:
                conn.execute(
                    "INSERT OR IGNORE INTO kanji_readings(reading, kanji_id, reading_type) VALUES (?, ?, ?)",
                    (reading, str(kanji_id), "on"),
                )
            for reading in entry.get("readings_kun", []) or []:
                conn.execute(
                    "INSERT OR IGNORE INTO kanji_readings(reading, kanji_id, reading_type) VALUES (?, ?, ?)",
                    (reading, str(kanji_id), "kun"),
                )

            reading_entry = extract_reading_mnemonic_entry(entry.get("reading_mnemonic"))
            if not reading_entry:
                continue

            readings = set(entry.get("readings_on", []) or []) | set(entry.get("readings_kun", []) or [])
            for reading in readings:
                homophone_entry = {
                    **reading_entry,
                    "reading": reading,
                    "reading_mnemonic": _reading_mnemonic_with_reading(
                        reading_entry["reading_mnemonic"],
                        reading,
                    ),
                }
                conn.execute(
                    """
                    INSERT OR IGNORE INTO kanji_homophones(
                        reading, kanji_id, english_phrase, reading_mnemonic, sort_order
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        reading,
                        str(kanji_id),
                        homophone_entry["english_phrase"],
                        homophone_entry["reading_mnemonic"],
                        sort_order,
                    ),
                )

    def _insert_vocabulary_data(
        self,
        conn: sqlite3.Connection,
        vocabulary_data: dict[str, Any],
        kanji_data: Optional[dict[str, Any]] = None,
    ) -> None:
        kanji_readings_by_word = self._kanji_readings_by_word(kanji_data or {})

        for sort_order, (vocabulary_id, entry) in enumerate(vocabulary_data.items()):
            word = entry.get("word")
            if not word:
                continue

            conn.execute(
                "INSERT INTO vocabulary(id, word) VALUES (?, ?)",
                (str(vocabulary_id), word),
            )

            self._insert_vocabulary_kanji_readings(
                conn,
                str(vocabulary_id),
                word,
                self._first_vocabulary_reading(entry),
                sort_order,
                kanji_readings_by_word.get,
            )

            extracted_reading_entries = extract_reading_mnemonic_entries(entry.get("reading_mnemonic"))
            if not extracted_reading_entries:
                continue

            for reading_entry in extracted_reading_entries:
                if _word_contains_literal_kana_reading(word, reading_entry["reading"]):
                    continue

                conn.execute(
                    """
                    INSERT OR IGNORE INTO vocabulary_homophones(
                        reading, vocabulary_id, source_word, english_phrase, reading_mnemonic, sort_order
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        reading_entry["reading"],
                        str(vocabulary_id),
                        word,
                        reading_entry["english_phrase"],
                        reading_entry["reading_mnemonic"],
                        sort_order,
                    ),
                )

    def _insert_vocabulary_kanji_readings(
        self,
        conn: sqlite3.Connection,
        vocabulary_id: str,
        word: str,
        reading: str,
        sort_order: int,
        kanji_readings_lookup,
    ) -> None:
        if not reading or not get_kanji_chars(word):
            return

        from ..mnemonics.vocabulary import segment_vocabulary_reading

        for part in segment_vocabulary_reading(word, reading, kanji_readings_lookup=kanji_readings_lookup):
            if part.kind != "kanji" or not part.text or not part.reading:
                continue

            conn.execute(
                """
                INSERT OR IGNORE INTO vocabulary_kanji_readings(
                    kanji, reading, vocabulary_id, source_word, sort_order
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (part.text, part.reading, vocabulary_id, word, sort_order),
            )

    def _first_vocabulary_reading(self, entry: dict[str, Any]) -> str:
        readings = entry.get("readings")
        if isinstance(readings, list):
            return kata_to_hira(str(readings[0]).strip()) if readings else ""
        return kata_to_hira(first_reading(str(readings or "")))

    def _first_kanji_meaning(self, entry: dict[str, Any]) -> Optional[str]:
        meanings = entry.get("meaning")
        if meanings is None:
            meanings = entry.get("meanings")
        if isinstance(meanings, list):
            return str(meanings[0]).strip() if meanings else None
        meaning = str(meanings or "").strip()
        return meaning or None

    def _kanji_readings_by_word(self, kanji_data: dict[str, Any]) -> dict[str, set[str]]:
        readings_by_word: dict[str, set[str]] = {}
        for entry in kanji_data.values():
            word = entry.get("word")
            if not word:
                continue

            readings = readings_by_word.setdefault(word, set())
            for reading in entry.get("readings_on", []) or []:
                readings.add(str(reading))
            for reading in entry.get("readings_kun", []) or []:
                readings.add(str(reading))
        return readings_by_word

    def _insert_radicals_data(self, conn: sqlite3.Connection, radicals_data: dict[str, Any]) -> None:
        for radical_id, entry in radicals_data.items():
            radical_id = str(radical_id)
            meanings = entry.get("meanings") or []
            search_blob = " ".join(
                [
                    radical_id,
                    entry.get("word") or "",
                    entry.get("image_filename") or "",
                    " ".join(str(meaning) for meaning in meanings),
                ]
            ).casefold()

            conn.execute(
                """
                INSERT INTO radicals(id, word, image_filename, search_blob)
                VALUES (?, ?, ?, ?)
                """,
                (
                    radical_id,
                    entry.get("word"),
                    entry.get("image_filename"),
                    search_blob,
                ),
            )

            for position, meaning in enumerate(meanings):
                conn.execute(
                    "INSERT INTO radical_meanings(radical_id, position, meaning) VALUES (?, ?, ?)",
                    (radical_id, position, str(meaning)),
                )

            image_filename = entry.get("image_filename")
            if image_filename:
                conn.execute(
                    "INSERT OR REPLACE INTO radical_images(image_filename, radical_id) VALUES (?, ?)",
                    (image_filename, radical_id),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO radical_images(image_filename, radical_id) VALUES (?, ?)",
                    (f"{image_filename}.png", radical_id),
                )

    def _insert_custom_homophones(self, conn: sqlite3.Connection, custom_homophones: dict[str, Any]) -> None:
        for reading, entry in custom_homophones.items():
            reading_mnemonic = entry.get("reading_mnemonic")
            reading_entry = extract_reading_mnemonic_entry(reading_mnemonic)
            if reading_entry and reading_entry["reading"] != reading:
                reading_entry = None
            if not reading or not reading_entry:
                continue

            conn.execute(
                """
                INSERT OR REPLACE INTO custom_homophones(reading, english_phrase, reading_mnemonic)
                VALUES (?, ?, ?)
                """,
                (reading, reading_entry["english_phrase"], reading_entry["reading_mnemonic"]),
            )

    def kanji_entry_for_word(self, word: str) -> Optional[dict[str, Any]]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                row = conn.execute(
                    "SELECT id, word, primary_meaning, wk_level FROM kanji WHERE word = ?",
                    (word,),
                ).fetchone()
            if not row:
                return None
            readings = self._kanji_readings_by_type(row["id"])
            return {
                "word": row["word"],
                "primary_meaning": row["primary_meaning"],
                "wk_level": row["wk_level"],
                "readings_on": readings["on"],
                "readings_kun": readings["kun"],
            }

        for entry in self.known_kanji().values():
            if entry.get("word") == word:
                return entry
        return None

    def kanji_primary_meaning(self, word: str) -> Optional[str]:
        self.require_sqlite_database()

        with _connect_resource_database() as conn:
            row = conn.execute("SELECT primary_meaning FROM kanji WHERE word = ?", (word,)).fetchone()
        return row["primary_meaning"] if row and row["primary_meaning"] else None

    def _kanji_readings_by_type(self, kanji_id: str) -> dict[str, list[str]]:
        with _connect_resource_database() as conn:
            rows = conn.execute(
                """
                SELECT reading, reading_type
                FROM kanji_readings
                WHERE kanji_id = ?
                ORDER BY reading_type, reading
                """,
                (kanji_id,),
            ).fetchall()

        readings = {"on": [], "kun": []}
        for row in rows:
            readings.setdefault(row["reading_type"], []).append(row["reading"])
        return readings

    def kanji_exists(self, word: str) -> bool:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                row = conn.execute("SELECT 1 FROM kanji WHERE word = ? LIMIT 1", (word,)).fetchone()
            return row is not None

        return self.kanji_entry_for_word(word) is not None

    def kanji_level(self, word: str) -> Optional[int]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                row = conn.execute("SELECT wk_level FROM kanji WHERE word = ?", (word,)).fetchone()
            return row["wk_level"] if row else None

        entry = self.kanji_entry_for_word(word)
        return entry.get("wk_level") if entry else None

    def kanji_readings(self, word: str) -> set[str]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                rows = conn.execute(
                    """
                    SELECT kr.reading
                    FROM kanji_readings kr
                    JOIN kanji k ON k.id = kr.kanji_id
                    WHERE k.word = ?
                    """,
                    (word,),
                ).fetchall()
            return {row["reading"] for row in rows}

        entry = self.kanji_entry_for_word(word)
        if not entry:
            return set()
        return set(entry.get("readings_on", []) or []) | set(entry.get("readings_kun", []) or [])

    def vocabulary_kanji_readings(self, word: str) -> set[str]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                rows = conn.execute(
                    """
                    SELECT reading
                    FROM vocabulary_kanji_readings
                    WHERE kanji = ?
                    """,
                    (word,),
                ).fetchall()
            return {row["reading"] for row in rows}

        return set()

    def kanji_homophone(self, reading: str) -> Optional[dict[str, Any]]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                custom_row = conn.execute(
                    """
                    SELECT english_phrase, reading_mnemonic
                    FROM custom_homophones
                    WHERE reading = ?
                    """,
                    (reading,),
                ).fetchone()
                if custom_row:
                    return {
                        "kanji": "",
                        "english_phrase": custom_row["english_phrase"],
                        "reading": reading,
                        "reading_mnemonic": custom_row["reading_mnemonic"],
                    }

                row = conn.execute(
                    """
                    SELECT k.word, kh.english_phrase, kh.reading_mnemonic
                    FROM kanji_homophones kh
                    JOIN kanji k ON k.id = kh.kanji_id
                    WHERE kh.reading = ?
                    ORDER BY kh.sort_order
                    LIMIT 1
                    """,
                    (reading,),
                ).fetchone()
            if not row:
                return None
            return {
                "kanji": row["word"],
                "english_phrase": row["english_phrase"],
                "reading": reading,
                "reading_mnemonic": row["reading_mnemonic"],
            }

        return None

    def vocabulary_homophone(self, reading: str) -> Optional[dict[str, Any]]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                custom_row = conn.execute(
                    """
                    SELECT english_phrase, reading_mnemonic
                    FROM custom_homophones
                    WHERE reading = ?
                    """,
                    (reading,),
                ).fetchone()
                if custom_row:
                    return {
                        "word": "",
                        "english_phrase": custom_row["english_phrase"],
                        "reading": reading,
                        "reading_mnemonic": custom_row["reading_mnemonic"],
                    }

                row = conn.execute(
                    """
                    SELECT source_word, english_phrase, reading_mnemonic
                    FROM vocabulary_homophones
                    WHERE reading = ?
                    ORDER BY sort_order
                    LIMIT 1
                    """,
                    (reading,),
                ).fetchone()
            if not row:
                return None
            return {
                "word": row["source_word"],
                "english_phrase": row["english_phrase"],
                "reading": reading,
                "reading_mnemonic": row["reading_mnemonic"],
            }

        return None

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
        if self.sqlite_available():
            return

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
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                rows = conn.execute(
                    """
                    SELECT r.word, rm.meaning
                    FROM radicals r
                    JOIN radical_meanings rm ON rm.radical_id = r.id
                    WHERE r.word IS NOT NULL
                    ORDER BY r.id, rm.position
                    """
                ).fetchall()
            radicals: dict[str, list[str]] = {}
            for row in rows:
                radicals.setdefault(row["word"], []).append(row["meaning"])
            return radicals

        if self._radicals_db is not None:
            return self._radicals_db

        self._load_radicals()
        return self._radicals_db

    def radical_entry(self, radical_id: Union[str, int]) -> Optional[dict[str, Any]]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                row = conn.execute(
                    "SELECT id, word, image_filename FROM radicals WHERE id = ?",
                    (str(radical_id),),
                ).fetchone()
            return self._radical_entry_from_row(row) if row else None

        self._load_radicals()
        return self._radicals_by_id.get(str(radical_id)) if self._radicals_by_id else None

    def radical_id_for_char(self, char: str) -> Optional[int]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                row = conn.execute("SELECT id FROM radicals WHERE word = ?", (char,)).fetchone()
            return int(row["id"]) if row else None

        self._load_radicals()
        if not self._radicals_by_id:
            return None

        for radical_id, entry in self._radicals_by_id.items():
            if entry.get("word") == char:
                return int(radical_id)

        return None

    def radical_entries(self) -> dict[str, dict[str, Any]]:
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                rows = conn.execute(
                    "SELECT id, word, image_filename FROM radicals ORDER BY CAST(id AS INTEGER), id"
                ).fetchall()
            return {row["id"]: self._radical_entry_from_row(row) for row in rows}

        self._load_radicals()
        return self._radicals_by_id or {}

    def search_radical_entries(self, query: str = "") -> dict[str, dict[str, Any]]:
        if not self.sqlite_available():
            entries = self.radical_entries()
            if not query:
                return entries
            normalized_query = query.casefold()
            return {
                radical_id: entry
                for radical_id, entry in entries.items()
                if normalized_query
                in " ".join(
                    [
                        str(radical_id),
                        entry.get("word") or "",
                        entry.get("image_filename") or "",
                        " ".join(str(meaning) for meaning in entry.get("meanings") or []),
                    ]
                ).casefold()
            }

        with _connect_resource_database() as conn:
            if query:
                rows = conn.execute(
                    """
                    SELECT id, word, image_filename
                    FROM radicals
                    WHERE search_blob LIKE ?
                    ORDER BY CAST(id AS INTEGER), id
                    """,
                    (f"%{query.casefold()}%",),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, word, image_filename FROM radicals ORDER BY CAST(id AS INTEGER), id"
                ).fetchall()
        return {row["id"]: self._radical_entry_from_row(row) for row in rows}

    def _radical_entry_from_row(self, row: sqlite3.Row) -> dict[str, Any]:
        with _connect_resource_database() as conn:
            meaning_rows = conn.execute(
                """
                SELECT meaning
                FROM radical_meanings
                WHERE radical_id = ?
                ORDER BY position
                """,
                (row["id"],),
            ).fetchall()

        entry = {
            "meanings": [meaning_row["meaning"] for meaning_row in meaning_rows],
        }
        if row["word"] is not None:
            entry["word"] = row["word"]
        if row["image_filename"] is not None:
            entry["image_filename"] = row["image_filename"]
        return entry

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
            entry = self.radical_entry(radical_id)
            meanings = entry.get("meanings") if entry else None
        elif image_filename is not None:
            normalized_image_filename = os.path.splitext(os.path.basename(image_filename))[0]
            if self.sqlite_available():
                with _connect_resource_database() as conn:
                    row = conn.execute(
                        """
                        SELECT r.id, r.word, r.image_filename
                        FROM radical_images ri
                        JOIN radicals r ON r.id = ri.radical_id
                        WHERE ri.image_filename = ?
                        """,
                        (normalized_image_filename,),
                    ).fetchone()
                entry = self._radical_entry_from_row(row) if row else None
            else:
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
            entry = self.radical_entry(radical_id)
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

    def set_custom_reading_mnemonic(self, reading: str, reading_mnemonic: str) -> None:
        custom_mnemonics = self.custom_reading_mnemonics()
        replace_existing = reading in custom_mnemonics
        entry = {
            "reading_mnemonic": reading_mnemonic,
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
        if self.sqlite_available():
            with _connect_resource_database() as conn:
                with conn:
                    self._insert_custom_homophones(conn, {reading: entry})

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
