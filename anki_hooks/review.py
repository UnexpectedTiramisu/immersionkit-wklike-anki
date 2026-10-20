from anki.notes import Note
from aqt import gui_hooks

from ..card_processing.suspension import unsuspend_note_cards_if_ready
from ..diagnostics.addon_logging import log_action
from ..config.tag_config import requires_kanji_tag


def setup_review_hook():
    """Setup the review hook to handle unsuspending vocabulary cards."""

    def on_card_reviewed(reviewer, card, ease):
        print(f"[DEBUG] Review hook called for card {card.id}")
        deck_name = reviewer.mw.col.decks.name(card.did)
        print(f"[DEBUG] Deck name: {deck_name}")
        if not deck_name.startswith("Encountered::Kanji"):
            return

        note = card.note()
        kanji = note["kanji"]

        print(f"[DEBUG] Kanji card reviewed: {kanji}, card type {card.type}")

        if card.type == 2:
            print(f"[DEBUG] Kanji card graduated: {kanji}")
            col = reviewer.mw.col
            vocab_notes = col.find_notes(f'deck:"Encountered::Vocabulary" kanji:*{kanji}*')

            required_tag = requires_kanji_tag(kanji)

            for nid in vocab_notes:
                vocab_note: Note = col.get_note(nid)
                if required_tag not in vocab_note.tags:
                    continue

                vocab_note.tags.remove(required_tag)
                vocab_note.flush()

                if unsuspend_note_cards_if_ready(vocab_note):
                    print("[DEBUG] Vocab card has no more kanji requirements, unsuspending.")
                    log_action(f"[UNSUSPEND] Unsuspended vocabulary card containing kanji {kanji}")

    gui_hooks.reviewer_did_answer_card.append(on_card_reviewed)
