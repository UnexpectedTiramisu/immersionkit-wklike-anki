from anki_autocard.mnemonics.llm_handler import tag_reading_homophone


def test_tag_reading_homophone_uses_custom_reading_markup():
    result = tag_reading_homophone(
        "Imagine cat yard box near the door.",
        {
            "english_phrase": "cat yard box",
            "reading": "きゃぼ",
            "reading_mnemonic": (
                "<reading>ca</reading>t <reading>ya</reading>rd "
                "<reading>bo</reading>x (きゃぼ)"
            ),
        },
    )

    assert result == (
        "Imagine <reading>ca</reading>t <reading>ya</reading>rd "
        "<reading>bo</reading>x (きゃぼ) near the door."
    )
