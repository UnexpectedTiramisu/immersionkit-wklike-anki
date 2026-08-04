from aqt import mw

from .state import get_wk_level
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
                if any(tag.startswith("requires_kanji_") for tag in note.tags):
                    continue

                mw.col.sched.unsuspend_cards([card.id for card in note.cards()])


def is_note_available_for_current_level(tags):
    # get the first tag that contains "unlock_at_wk"
    wk_tags = [x for x in tags if x.startswith("unlock_at_wk_")]
    if not wk_tags:
        return True

    cur_lvl = get_wk_level()
    for wk_tag in wk_tags:
        req_lvl = int(wk_tag.split("unlock_at_wk_")[1])
        if req_lvl > cur_lvl:
            return False

    return True
