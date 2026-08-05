from aqt import mw

from .state import get_wk_level
from .addon_logging import log_action
from .state import set_wk_level
from .tag_config import tag_prefix, unlock_at_wk_tag


def change_wk_level(new_level):
    """Change the current WK level and unsuspend vocabulary cards now unlocked."""
    set_wk_level(new_level)

    if mw and mw.col:
        for level in range(1, new_level + 1):
            tag = unlock_at_wk_tag(level)
            note_ids = mw.col.find_notes(f'deck:"Encountered::Vocabulary" tag:{tag}')

            for nid in note_ids:
                note = mw.col.get_note(nid)
                if any(tag.startswith(tag_prefix("requires_kanji")) for tag in note.tags):
                    continue

                mw.col.sched.unsuspend_cards([card.id for card in note.cards()])


def is_note_available_for_current_level(tags):
    # get the first tag that contains "unlock_at_wk"
    unlock_prefix = tag_prefix("unlock_at_wk")
    wk_tags = [x for x in tags if x.startswith(unlock_prefix)]
    if not wk_tags:
        return True

    cur_lvl = get_wk_level()
    for wk_tag in wk_tags:
        req_lvl = int(wk_tag.split(unlock_prefix)[1])
        if req_lvl > cur_lvl:
            return False

    return True
