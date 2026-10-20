from aqt import mw

from ..runtime.state import set_wk_level
from ..card_processing.suspension import is_note_available_for_current_level, unsuspend_note_cards_if_ready
from ..config.tag_config import unlock_at_wk_tag


def change_wk_level(new_level):
    """Change the current WK level and unsuspend vocabulary cards now unlocked."""
    set_wk_level(new_level)

    if mw and mw.col:
        for level in range(1, new_level + 1):
            tag = unlock_at_wk_tag(level)
            note_ids = mw.col.find_notes(f'deck:"Encountered::Vocabulary" tag:{tag}')

            for nid in note_ids:
                note = mw.col.get_note(nid)
                unsuspend_note_cards_if_ready(note)
