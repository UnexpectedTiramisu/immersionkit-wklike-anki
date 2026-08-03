from aqt import mw

from .addon_logging import log_action
from .state import set_wk_level


def change_wk_level(new_level):
    """Change the current WK level and unsuspend vocabulary cards now unlocked."""
    set_wk_level(new_level)

    if mw and mw.col:
        for level in range(1, new_level + 1):
            tag = f"unlock_at_wk_{level}"
            note_ids = mw.col.find_notes(f'deck:"Encountered::Vocabulary" tag:{tag}')

            for nid in note_ids:
                note = mw.col.get_note(nid)
                for card in note.cards():
                    if card.queue == -1:
                        card.queue = 0
                        card.flush()
                        log_action(f"[UNSUSPEND] Unsuspended vocabulary card for level {level}")
