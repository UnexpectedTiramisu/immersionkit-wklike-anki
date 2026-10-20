from anki_autocard.mnemonics import llm_handler, vocabulary as vocabulary_mnemonics


class StubResourceCache:
    def __init__(self, kanji_readings=None, vocabulary_kanji_readings=None):
        self._kanji_readings = kanji_readings or {}
        self._vocabulary_kanji_readings = vocabulary_kanji_readings or {}

    def kanji_readings(self, kanji):
        return self._kanji_readings.get(kanji, set())

    def vocabulary_kanji_readings(self, kanji):
        return self._vocabulary_kanji_readings.get(kanji, set())


def segment_with_readings(word, reading, readings):
    return vocabulary_mnemonics.segment_vocabulary_reading(
        word,
        reading,
        kanji_readings_lookup=lambda kanji: readings.get(kanji, set()),
    )


def test_segment_vocabulary_reading_uses_vocabulary_kanji_readings_as_known_readings():
    original_resource_cache = vocabulary_mnemonics.resource_cache
    vocabulary_mnemonics.resource_cache = StubResourceCache(
        kanji_readings={
            "不": {"ふ"},
            "問": {"と.う"},
        },
        vocabulary_kanji_readings={
            "問": {"もん"},
        },
    )

    try:
        parts = vocabulary_mnemonics.segment_vocabulary_reading("不問", "ふもん")
    finally:
        vocabulary_mnemonics.resource_cache = original_resource_cache

    assert [(part.text, part.reading, part.needs_mnemonic) for part in parts] == [
        ("不", "ふ", False),
        ("問", "もん", False),
    ]


def test_segment_vocabulary_reading_accepts_voiced_kana_variants():
    parts = segment_with_readings(
        "脱衣所",
        "だついじょ",
        {
            "脱": {"だつ"},
            "衣": {"い"},
            "所": {"しょ"},
        },
    )

    assert [(part.text, part.reading, part.needs_mnemonic) for part in parts] == [
        ("脱", "だつ", False),
        ("衣", "い", False),
        ("所", "じょ", False),
    ]


def test_segment_vocabulary_reading_accepts_handakuten_variants():
    assert segment_with_readings("表", "ぴょう", {"表": {"ひょう"}})[0].needs_mnemonic is False
    assert segment_with_readings("不", "ぷ", {"不": {"ふ"}})[0].needs_mnemonic is False
    assert segment_with_readings("不", "ふ", {"不": {"ぷ"}})[0].needs_mnemonic is False


def test_segment_vocabulary_reading_isolates_unknown_kanji_part():
    parts = segment_with_readings(
        "大小所",
        "だいしょうじょ",
        {
            "大": {"だい"},
            "小": {"しょう"},
        },
    )

    assert [(part.text, part.reading, part.needs_mnemonic) for part in parts] == [
        ("大", "だい", False),
        ("小", "しょう", False),
        ("所", "じょ", True),
    ]


def test_vocabulary_homophone_target_readings_only_returns_unknown_segment(monkeypatch):
    monkeypatch.setattr(
        vocabulary_mnemonics,
        "resource_cache",
        StubResourceCache(
            kanji_readings={
                "大": {"だい"},
                "小": {"しょう"},
            },
        ),
    )

    assert llm_handler.vocabulary_homophone_target_readings("大小所", "だいしょうじょ") == ["じょ"]


def test_segment_vocabulary_reading_preserves_compound_fallback_when_no_parts_are_known():
    parts = segment_with_readings("未知", "みち", {})

    assert [(part.text, part.reading, part.kind, part.needs_mnemonic) for part in parts] == [
        ("未知", "みち", "compound", True),
    ]
