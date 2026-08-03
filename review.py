from aqt import gui_hooks

from .addon_logging import log_action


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

            # todo cannot unsuspend bsaed on one kanji passing learn stage, if more than one kanji was present - remove tag and check for no more kanji tags
            for nid in vocab_notes:
                note = col.get_note(nid)
                for card in note.cards():
                    if card.queue == -1:
                        card.queue = 0
                        card.flush()
                        log_action(f"[UNSUSPEND] Unsuspended vocabulary card containing kanji {kanji}")

    gui_hooks.reviewer_did_answer_card.append(on_card_reviewed)
