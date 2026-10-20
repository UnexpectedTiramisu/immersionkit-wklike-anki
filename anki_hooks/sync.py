import requests
import aqt

from ..card_processing.suspension import unsuspend_note_cards_if_ready
from ..diagnostics.addon_logging import log_action
from ..runtime.state import config
from ..config.tag_config import tag_prefix


def before_sync():
    print("[DEBUG] Before sync hook called")
    if config.get("mode") == "client":
        try:
            print("[DEBUG] Trying to call server")
            response = requests.post(
                f"http://{config.get('server_url')}:{config.get('server_anki_connect_port')}",
                json={
                    "action": "sync",
                    "version": 6,
                },
            )
            print(f"[DEBUG] Server response: {response.text}")
        except Exception as e:
            print(f"[ERROR] Error calling server: {e}")
    else:
        print("[DEBUG] Not in client mode, skipping sync request on other machine")


def after_sync():
    print("[DEBUG] After sync hook called")
    col = aqt.mw.col
    if not col:
        print("[DEBUG] Collection not found after sync, skipping kanji requirement reconciliation")
        return

    reconciled_count = reconcile_graduated_kanji_requirements(col)
    if reconciled_count:
        log_action(f"[SYNC] Reconciled kanji requirements for {reconciled_count} vocabulary notes")


def reconcile_graduated_kanji_requirements(col) -> int:
    required_prefix = tag_prefix("requires_kanji")
    vocab_note_ids = col.find_notes(
        f'deck:"Encountered::Vocabulary" is:suspended tag:{required_prefix}*'
    )

    reconciled_count = 0
    for nid in vocab_note_ids:
        vocab_note = col.get_note(nid)
        required_tags = [
            tag for tag in vocab_note.tags
            if tag.startswith(required_prefix)
        ]
        if not required_tags:
            continue

        removed_any = False
        for required_tag in required_tags:
            kanji = required_tag.split(required_prefix, 1)[1]
            if not kanji or not _kanji_has_graduated(col, kanji):
                continue

            vocab_note.tags.remove(required_tag)
            removed_any = True
            log_action(f"[SYNC] Removed satisfied kanji requirement {required_tag} from vocabulary note {nid}")

        if not removed_any:
            continue

        vocab_note.flush()
        unsuspend_note_cards_if_ready(vocab_note)
        reconciled_count += 1

    return reconciled_count


def _kanji_has_graduated(col, kanji: str) -> bool:
    kanji_note_ids = col.find_notes(
        f'deck:"Encountered::Kanji" note:"Encountered Kanji Model" kanji:"{kanji}"'
    )

    for nid in kanji_note_ids:
        kanji_note = col.get_note(nid)
        if any(card.type == 2 for card in kanji_note.cards()):
            return True

    return False
