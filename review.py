from anki.notes import Note
from aqt import gui_hooks

from .wk import is_note_available_for_current_level
from .addon_logging import log_action
from .tag_config import requires_kanji_tag, tag_prefix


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

                # if the card has an unmet wk unlock requirement, we also do not unsuspend
                if not is_note_available_for_current_level(vocab_note.tags):
                    continue

                if not any(tag.startswith(tag_prefix("requires_kanji")) for tag in vocab_note.tags):
                    print("[DEBUG] Vocab card has no more kanji requirements, unsuspending.")
                    reviewer.mw.col.sched.unsuspend_cards([card.id for card in vocab_note.cards()])
                    log_action(f"[UNSUSPEND] Unsuspended vocabulary card containing kanji {kanji}")

    gui_hooks.reviewer_did_answer_card.append(on_card_reviewed)
