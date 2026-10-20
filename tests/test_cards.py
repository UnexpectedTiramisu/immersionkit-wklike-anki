from unittest.mock import Mock, patch

from anki_autocard.card_processing.cards import get_kanji_primary_meaning


def test_get_kanji_primary_meaning_prefers_resource_cache():
    jam = Mock()

    with patch("anki_autocard.card_processing.cards.resource_cache.kanji_primary_meaning", return_value="Life"):
        assert get_kanji_primary_meaning("生", jam=jam) == "Life"

    jam.lookup.assert_not_called()


def test_get_kanji_primary_meaning_falls_back_to_jamdict_first_char():
    char_entry = Mock()
    char_entry.meanings.return_value = ["Genuine", "Truth"]
    jam_result = Mock(chars=[char_entry])
    jam = Mock()
    jam.lookup.return_value = jam_result

    with patch("anki_autocard.card_processing.cards.resource_cache.kanji_primary_meaning", return_value=None):
        assert get_kanji_primary_meaning("真", jam=jam) == "Genuine"

    jam.lookup.assert_called_once_with("真")
