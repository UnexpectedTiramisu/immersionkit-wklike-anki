import sqlite3
from unittest.mock import patch

from anki_autocard.resources.cache import (
    ResourceCache,
    ResourceDatabaseUnavailable,
    extract_reading_mnemonic_entry,
    extract_reading_mnemonic_entries,
)


def test_extract_reading_mnemonic_entry_combines_multiple_reading_tags():
    mnemonic = (
        "That <reading>u</reading>ni's <reading>ru</reading>de "
        "<reading>sigh</reading>ing\n(うるさい)"
    )

    assert extract_reading_mnemonic_entry(mnemonic) == {
        "english_phrase": "uni's rude sighing",
        "reading": "うるさい",
        "reading_mnemonic": "<reading>u</reading>ni's <reading>ru</reading>de <reading>sigh</reading>ing (うるさい)",
    }


def test_extract_reading_mnemonic_entry_keeps_single_tag_suffix():
    mnemonic = "Use <reading>engli</reading>sh\n(えんぐりっしゅ)"

    assert extract_reading_mnemonic_entry(mnemonic) == {
        "english_phrase": "english",
        "reading": "えんぐりっしゅ",
        "reading_mnemonic": "<reading>engli</reading>sh (えんぐりっしゅ)",
    }


def test_extract_reading_mnemonic_entry_trims_trailing_quotes():
    mnemonic = '"<reading>yah</reading>." (や)'

    assert extract_reading_mnemonic_entry(mnemonic) == {
        "english_phrase": "yah",
        "reading": "や",
        "reading_mnemonic": "<reading>yah</reading> (や)",
    }


def test_extract_reading_mnemonic_entry_allows_punctuation_after_kana():
    mnemonic = "<reading>key</reading> (き)."

    assert extract_reading_mnemonic_entry(mnemonic) == {
        "english_phrase": "key",
        "reading": "き",
        "reading_mnemonic": "<reading>key</reading> (き)",
    }


def test_extract_reading_mnemonic_entry_finds_quoted_structure_inside_text():
    mnemonic = 'The sign says "<reading>yah</reading>" (や) before anything else.'

    assert extract_reading_mnemonic_entry(mnemonic) == {
        "english_phrase": "yah",
        "reading": "や",
        "reading_mnemonic": "<reading>yah</reading> (や)",
    }


def test_extract_reading_mnemonic_entries_finds_independent_structures():
    mnemonic = 'Use "<reading>yah</reading>" (や), then "<reading>mean</reading>" (みん).'

    assert extract_reading_mnemonic_entries(mnemonic) == [
        {
            "english_phrase": "yah",
            "reading": "や",
            "reading_mnemonic": "<reading>yah</reading> (や)",
        },
        {
            "english_phrase": "mean",
            "reading": "みん",
            "reading_mnemonic": "<reading>mean</reading> (みん)",
        },
    ]


def test_extract_reading_mnemonic_entry_keeps_full_multi_word_phrase():
    mnemonic = "<reading>ca</reading>t <reading>ya</reading>rd <reading>bo</reading>x (きゃぼ)"

    assert extract_reading_mnemonic_entry(mnemonic) == {
        "english_phrase": "cat yard box",
        "reading": "きゃぼ",
        "reading_mnemonic": mnemonic,
    }


def test_extract_reading_mnemonic_entry_rejects_missing_structured_kana():
    mnemonic = "Use <reading>engli</reading>sh for the reading えんぐりっしゅ"

    assert extract_reading_mnemonic_entry(mnemonic) is None


def test_insert_vocabulary_data_skips_literal_kana_suffix_homophones():
    conn = sqlite3.connect(":memory:")
    cache = ResourceCache()
    cache._create_schema(conn)

    cache._insert_vocabulary_data(
        conn,
        {
            "1": {
                "word": "進む",
                "reading_mnemonic": "<reading>moo</reading> (む)",
            },
        },
    )

    row = conn.execute("SELECT 1 FROM vocabulary_homophones WHERE reading = ?", ("む",)).fetchone()

    assert row is None


def test_insert_vocabulary_data_skips_malformed_reading_mnemonics():
    conn = sqlite3.connect(":memory:")
    cache = ResourceCache()
    cache._create_schema(conn)

    cache._insert_vocabulary_data(
        conn,
        {
            "1": {
                "word": "仮名",
                "reading_mnemonic": "Use <reading>comma</reading> for かな",
            },
        },
    )

    row = conn.execute("SELECT 1 FROM vocabulary_homophones").fetchone()

    assert row is None


def test_insert_vocabulary_data_keeps_whole_kana_word_homophones():
    conn = sqlite3.connect(":memory:")
    cache = ResourceCache()
    cache._create_schema(conn)

    cache._insert_vocabulary_data(
        conn,
        {
            "1": {
                "word": "うるさい",
                "reading_mnemonic": (
                    "That <reading>u</reading>ni's <reading>ru</reading>de "
                    "<reading>sigh</reading>ing\n(うるさい)"
                ),
            },
        },
    )

    row = conn.execute(
        "SELECT english_phrase, reading_mnemonic FROM vocabulary_homophones WHERE reading = ?",
        ("うるさい",),
    ).fetchone()

    assert row == (
        "uni's rude sighing",
        "<reading>u</reading>ni's <reading>ru</reading>de <reading>sigh</reading>ing (うるさい)",
    )


def test_insert_vocabulary_data_inserts_independent_reading_structures():
    conn = sqlite3.connect(":memory:")
    cache = ResourceCache()
    cache._create_schema(conn)

    cache._insert_vocabulary_data(
        conn,
        {
            "1": {
                "word": "山民",
                "reading_mnemonic": (
                    'Use "<reading>yah</reading>" (や), then '
                    '"<reading>mean</reading>" (みん).'
                ),
            },
        },
    )

    rows = conn.execute(
        """
        SELECT reading, english_phrase, reading_mnemonic
        FROM vocabulary_homophones
        ORDER BY reading
        """
    ).fetchall()

    assert rows == [
        ("みん", "mean", "<reading>mean</reading> (みん)"),
        ("や", "yah", "<reading>yah</reading> (や)"),
    ]


def test_insert_custom_homophones_uses_reading_mnemonic_schema():
    conn = sqlite3.connect(":memory:")
    cache = ResourceCache()
    cache._create_schema(conn)

    reading_mnemonic = (
        "<reading>ca</reading>t <reading>ya</reading>rd "
        "<reading>bo</reading>x (きゃぼ)"
    )
    cache._insert_custom_homophones(
        conn,
        {
            "きゃぼ": {
                "reading_mnemonic": reading_mnemonic,
            },
        },
    )

    row = conn.execute(
        """
        SELECT reading, english_phrase, reading_mnemonic
        FROM custom_homophones
        """
    ).fetchone()

    assert row == ("きゃぼ", "cat yard box", reading_mnemonic)


def test_insert_vocabulary_data_inserts_single_kanji_reading_from_first_reading():
    conn = sqlite3.connect(":memory:")
    cache = ResourceCache()
    cache._create_schema(conn)

    cache._insert_vocabulary_data(
        conn,
        {
            "1": {
                "word": "火",
                "readings": ["ヒ", "ほ"],
            },
        },
    )

    row = conn.execute(
        """
        SELECT kanji, reading, vocabulary_id, source_word
        FROM vocabulary_kanji_readings
        """
    ).fetchone()

    assert row == ("火", "ひ", "1", "火")


def test_insert_kanji_data_stores_primary_meaning_from_first_meaning():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    cache = ResourceCache()
    cache._create_schema(conn)

    cache._insert_kanji_data(
        conn,
        {
            "1": {
                "word": "生",
                "meaning": ["Life", "Birth"],
            },
        },
    )

    row = conn.execute("SELECT primary_meaning FROM kanji WHERE word = ?", ("生",)).fetchone()

    assert row["primary_meaning"] == "Life"


def test_kanji_primary_meaning_returns_cached_value():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    cache = ResourceCache()
    cache._create_schema(conn)
    cache._insert_kanji_data(
        conn,
        {
            "1": {
                "word": "生",
                "meaning": ["Life", "Birth"],
            },
        },
    )

    with (
        patch("anki_autocard.resources.cache._connect_resource_database", return_value=conn),
        patch.object(cache, "sqlite_available", return_value=True),
    ):
        assert cache.kanji_primary_meaning("生") == "Life"


def test_kanji_primary_meaning_requires_sqlite_database():
    cache = ResourceCache()

    with patch.object(cache, "sqlite_available", return_value=False):
        try:
            cache.kanji_primary_meaning("生")
        except ResourceDatabaseUnavailable as error:
            assert "Build the SQLite resource database" in str(error)
        else:
            raise AssertionError("Expected ResourceDatabaseUnavailable")


def test_insert_vocabulary_data_splits_multi_kanji_readings_from_known_kanji_data():
    conn = sqlite3.connect(":memory:")
    cache = ResourceCache()
    cache._create_schema(conn)

    cache._insert_vocabulary_data(
        conn,
        {
            "10": {
                "word": "大小",
                "readings": ["だいしょう"],
            },
        },
        kanji_data={
            "1": {
                "word": "大",
                "readings_on": ["だい"],
            },
            "2": {
                "word": "小",
                "readings_on": ["しょう"],
            },
        },
    )

    rows = conn.execute(
        """
        SELECT kanji, reading, vocabulary_id, source_word
        FROM vocabulary_kanji_readings
        ORDER BY kanji
        """
    ).fetchall()

    assert rows == [
        ("大", "だい", "10", "大小"),
        ("小", "しょう", "10", "大小"),
    ]


def test_vocabulary_kanji_readings_returns_cached_readings():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    cache = ResourceCache()
    cache._create_schema(conn)
    conn.execute(
        """
        INSERT INTO vocabulary_kanji_readings(kanji, reading, vocabulary_id, source_word, sort_order)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("問", "もん", "10", "不問", 0),
    )

    with (
        patch("anki_autocard.resources.cache._connect_resource_database", return_value=conn),
        patch.object(cache, "sqlite_available", return_value=True),
    ):
        assert cache.vocabulary_kanji_readings("問") == {"もん"}
