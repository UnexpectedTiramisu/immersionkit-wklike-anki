import os
import sys
import re
import threading
import time
import subprocess
import traceback

import anki
import requests
from anki import hooks
import aqt

import importlib

# --- Jamdict installation for Anki portability ---
# To install jamdict for Anki, run:
#   pip install --upgrade jamdict jamdict-data -t lib/
# Then, import from the 'lib' directory:
lib_path = os.path.join(os.path.dirname(__file__), 'lib')
if lib_path not in sys.path:
    sys.path.insert(0, lib_path)

# Add vendor directory to module search path
parent_dir = os.path.abspath(os.path.dirname(__file__))
vendor_dir = os.path.join(parent_dir, 'lib')

sys.path.append(vendor_dir)

from jamdict import Jamdict  # For kanji lookup
import yaml

from .most_common_reading import get_most_common_reading

from .tts import generate_tts_with_preset

from .addon_config import AddonConfig

from .llm_handler import get_reading_and_meaning_mnemonic

from .utils import kata_to_hira

from aqt import gui_hooks

# --- Anki Addon: Kanji Card Auto-Generator ---

# Path to kanji.yaml (update as needed)
KANJI_YAML_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'wanikani', 'kanji.yaml'))
RADICALS_YAML_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'wanikani', 'radicals.yaml'))


LOGFILE_PATH = os.path.join(os.path.dirname(__file__), 'addon.log')
CONFIG_PATH = os.path.join(os.path.dirname(__file__), 'addon_config.yaml')
CUSTOM_READING_MNEMONICS_PATH = os.path.join(os.path.dirname(__file__), 'custom_reading_mnemonics.yaml')

# Module-level cache for kanji.yaml
_known_kanji_cache = None
_radicals_db_cache = None

# Create a global config instance
config = AddonConfig(CONFIG_PATH)
CUR_WK_LEVEL = config.get('wk_level', 1)  # Default to level 1 if not set
_kanji_data = None  # Cache for kanji data from yaml

# --- Logging ---
def log_action(msg):
    print(f"[DEBUG] Logging: {msg}")
    with open(LOGFILE_PATH, 'a', encoding='utf-8') as f:
        f.write(msg + '\n')

def send_notification(title, message):
    """Send a macOS notification."""
    try:
        # Escape double quotes in the message
        message = message.replace('"', '\\"')
        # Use osascript to send a notification
        applescript = f'display notification "{message}" with title "{title}"'
        subprocess.run(["osascript", "-e", applescript], check=False)
        log_action(f"[NOTIFICATION] {title}: {message}")
    except Exception as e:
        log_action(f"[ERROR] Failed to send notification: {e}")

def get_mode():
    return config.get('mode', 'client')


def set_mode(mode):
    config.set('mode', mode)


def change_wk_level(new_level):
    """Change the current WK level and handle card unsuspension"""
    global CUR_WK_LEVEL
    old_level = CUR_WK_LEVEL
    CUR_WK_LEVEL = new_level

    # Save the new level to config
    config.set('wk_level', new_level)

    # Find and unsuspend cards tagged for this level or lower
    from aqt import mw
    if mw and mw.col:
        for level in range(1, new_level + 1):
            tag = f"unlock_at_wk_{level}"
            note_ids = mw.col.find_notes(f'deck:"Encountered::Vocabulary" tag:{tag}')

            for nid in note_ids:
                note = mw.col.get_note(nid)
                for card in note.cards():
                    if card.queue == -1:  # If suspended
                        card.queue = 0  # Set to new
                        card.flush()
                        log_action(f"[UNSUSPEND] Unsuspended vocabulary card for level {level}")

def load_known_kanji():
    """Load kanji data from kanji.yaml"""
    print(f"[DEBUG] Loading known kanji from {KANJI_YAML_PATH}")
    global _kanji_data
    if _kanji_data is not None:
        return _kanji_data

    if not os.path.exists(KANJI_YAML_PATH):
        print(f"[DEBUG] Kanji file not found at {KANJI_YAML_PATH}")
        _kanji_data = {}
        return _kanji_data

    with open(KANJI_YAML_PATH, 'r', encoding='utf-8') as f:
        _kanji_data = yaml.safe_load(f)
        print("[Debug] Loaded kanji data.")

    return _kanji_data

def load_radicals_db():
    global _radicals_db_cache
    if _radicals_db_cache is not None:
        return _radicals_db_cache
    if not os.path.exists(RADICALS_YAML_PATH):
        _radicals_db_cache = {}
        return _radicals_db_cache
    with open(RADICALS_YAML_PATH, 'r', encoding='utf-8') as f:
        data = yaml.safe_load(f)
    # Map from character to meanings array
    db = {}
    for entry in data.values():
        db[entry['word']] = entry['meanings']
    _radicals_db_cache = db
    return db

def get_radical_name(char):
    db = load_radicals_db()
    meanings = db.get(char)
    if meanings and len(meanings) > 0:
        return meanings[0]
    return '?'

# --- Card Existence Checks ---
def card_exists(col, model_name, field_name, value, subdeck_specifier = ''):
    """Return True if a note with the given value in the given field exists in any 'Encountered::' subdeck."""
    model = col.models.by_name(model_name)
    if not model:
        return False
    idx = None
    for i, f in enumerate(model['flds']):
        if f['name'] == field_name:
            idx = i
            break
    if idx is None:
        return False
    for nid in col.find_notes(f'deck:Encountered{subdeck_specifier}* {field_name}:"{value}"'):
        return True
    return False

# --- Card Creation Functions ---

def should_create_kanji_card(char):
    """Determine if we should create a kanji card"""
    kanji_data = load_known_kanji()

    # If kanji is not in the data file, we should create a card
    if char not in [entry['word'] for entry in kanji_data.values()]:
        return True

    # If kanji is in the file, we don't create a card regardless of level
    return False

def get_kanji_level(char):
    """Get the WK level for a kanji, returns None if kanji not in data"""
    kanji_data = load_known_kanji()
    for entry in kanji_data.values():
        if entry['word'] == char:
            return entry.get('wk_level')
    return None

def create_kanji_card(kanji_char, col):
    """
    Create a new Anki card for the given kanji character using the 'Encountered Kanji Model'.
    Only meanings, kanji, and readings (on/kun) are filled for now.
    """
    if card_exists(col, 'Encountered Kanji Model', 'kanji', kanji_char, subdeck_specifier='::Kanji'):
        log_action(f"[SKIP] Kanji card for '{kanji_char}' already exists.")
        return False
    # Find the exact kanji entry for meanings
    # Jamdict instance (singleton)
    jam = Jamdict()
    k_result = jam.lookup(kanji_char)
    k_entry = None
    if k_result and k_result.chars:
        for entry in k_result.chars:
            if entry.literal == kanji_char:
                k_entry = entry
                break
    if not k_entry:
        log_action(f"[WARN] No jamdict entry for kanji: {kanji_char}")
        return False
    meanings_val = k_entry.meanings(english_only=True) if callable(k_entry.meanings) else k_entry.meanings
    meanings = '; '.join(str(m) for m in meanings_val) if meanings_val else ''  # type: ignore
    reading_on, reading_kun = get_most_common_reading(kanji_char)

    # Filter out redundant components
    def filter_redundant_components(components):
        """Remove components that are already contained in other components."""
        if not components:
            return []

        # Create a dictionary to store each component and its sub-components
        component_dict = {}
        for comp in components:
            # Look up this component in the dictionary
            comp_result = jam.lookup(comp)
            if comp_result and comp_result.chars:
                for entry in comp_result.chars:
                    if entry.literal == comp:
                        component_dict[comp] = entry.components if hasattr(entry, 'components') else []
                        break
            else:
                component_dict[comp] = []

        # Filter out redundant components
        filtered_components = []
        for comp in components:
            is_redundant = False
            for other_comp in components:
                if comp != other_comp and comp in component_dict.get(other_comp, []):
                    print(f"[DEBUG] Removed redundant component {comp}, already contained in {other_comp}")
                    is_redundant = True
                    break
            if not is_redundant:
                filtered_components.append(comp)

        return filtered_components

    # Radicals and radical names
    filtered_components = filter_redundant_components(k_entry.components) if hasattr(k_entry, 'components') else []
    radicals = ', '.join(filtered_components) if filtered_components else ''
    radical_names = ', '.join(get_radical_name(c) for c in filtered_components) if filtered_components else ''
    fields = [
        meanings,         # meanings
        kanji_char,       # kanji
        reading_on,       # reading_on
        reading_kun,      # reading_kun
        '', '',           # meaning_mnemonic, reading_mnemonic
        radicals,         # radicals
        radical_names,    # radical_names
        '',            #     audio, (other fields)
        '',            # uuid
        ''              # source
    ]
    model = col.models.by_name('Encountered Kanji Model')
    note = col.new_note(model)
    note.fields = []
    for i, value in enumerate(fields):
        note.fields.append(value)
    # Set deck to 'Encountered::Kanji'

    deck = col.decks.by_name('Encountered::Kanji')
    col.add_note(note, deck['id'])
    log_action(f"[ADD] Kanji card: {fields}")

    # Handle supplemntary stuff
    # 1. Generate TTS
    # pass the reading that is not null
    reading_for_tts = reading_on if reading_on else reading_kun
    generate_tts_with_preset(note, reading_for_tts, "audio")

    return True

def create_word_card(word, kana, kanji_chars, meaning, source, col, suspend=False, tag=None):
    """
    Create a new Anki card for the given word using the 'Encountered Word Model'.
    meanings, word, readings, kanji, kanji_names are filled for now.

    Args:
        word: The word in Japanese
        kana: Reading in kana
        kanji_chars: List of kanji characters in the word
        meaning: English meaning
        col: Anki collection
        suspend: Whether to create the card in suspended state (default: False)
    """
    if card_exists(col, 'Encountered Word Model', 'word', word):
        log_action(f"[SKIP] Word card for '{word}' already exists.")
        return False
    # Only use jamdict to find the meaning if none was supplied
    # Jamdict instance (singleton)
    jam = Jamdict()

    if not meaning:
        result = jam.lookup(word)
        if result.entries:
            meanings = '; '.join(str(g) for g in result.entries[0].senses[0].gloss) if result.entries[0].senses else ''
        else:
            meanings = ''
    else:
        meanings = meaning
    # kanji_names: primary meaning of each kanji
    kanji_names = []
    for char in kanji_chars:
        kresult = jam.lookup(char)
        if kresult.chars:
            # Use only the first meaning, as a string
            meanings_val = kresult.chars[0].meanings(english_only=True) if callable(kresult.chars[0].meanings) else kresult.chars[0].meanings
            kanji_names.append(str(meanings_val[0]) if meanings_val else '')
        else:
            kanji_names.append('')
    kanji_names_str = ', '.join(kanji_names)
    # Get the model and ensure the number of fields matches
    model = col.models.by_name('Encountered Word Model')
    note = col.new_note(model)
    model_fields = [f['name'] for f in model['flds']]
    print(f"[DEBUG] Word: {word}, Kana: {kana}, Kanji: {kanji_chars}, Meaning: {meanings}")
    # Prepare fields in order: meanings, word, readings, meaning_mnemonic, reading_mnemonic, kanji, kanji_names, type, sentences, uuid
    fields = [
        meanings,         # meanings
        word,             # word
        kana,             # readings
        '', '',           # meaning_mnemonic, reading_mnemonic
        ', '.join(kanji_chars), # kanji
        kanji_names_str,  # kanji_names
        '', '', '',    # type, sentences, audio
        '',             # uuid
        source              # source
    ]

    note.fields = []

    for i, value in enumerate(fields):
        note.fields.append(value)

    # Set deck to 'Encountered::Vocabulary'
    deck = col.decks.by_name('Encountered::Vocabulary')
    note_id = col.add_note(note, deck['id'])

    # Suspend the card if requested
    if suspend:
        # Get all cards generated from this note
        cards = note.cards()
        for card in cards:
            card.queue = -1  # -1 represents suspended state
            card.flush()

    # Add tag if available
    if tag:
        note.add_tag(tag)

    log_action(f"[ADD] Word card: {fields} {'(suspended)' if suspend else ''}")

    # Generate TTS
    generate_tts_with_preset(note, kana, "audio")

    return True

# --- Delete Note from Staging ---
def delete_note(note):
    log_action(f"[DELETE] Staging note: {note['Japanese']} the note has the following id: {note.id}")
    note.col.remove_notes([note.id])

# --- Hook for new note creation ---
def remove_kana(text):
    # Remove all hiragana and katakana from the string
    return re.sub(r'[\u3040-\u30ff]', '', text)

notes_to_process = []

def on_note_added(col, note, deck_id):
    # Only queue the note's identifying info

    deck = col.decks.by_name("Encountered::Staging")
    if deck is None:
        return

    if deck['id'] != deck_id:
        return

    if len(note.keys()) == 0:
        print(f"[DEBUG] Note added: {note.keys()}")
        return

    print(f"[DEBUG] Note added: {note.keys()}")

    note_info = {
        'fields': {k: note[k] for k in note.keys()},
        'deck': 'Encountered::Staging',
        'preserve_original': False
    }

    notes_to_process.append(note_info)
    # Do not process here; let the poller or menu action call process_queued_notes()

# Add this function to handle browser menu action
def setup_browser_menu(browser: aqt.browser.Browser):
    from aqt.qt import QMenu, QAction

    def on_process_selected():
        # Get selected notes
        selected_notes = browser.selectedNotes()
        if not selected_notes:
            # Show warning if no notes selected
            from aqt.utils import showWarning
            showWarning("Please select some notes first.")
            return

        # Queue the selected notes
        for note_id in selected_notes:
            note = browser.mw.col.get_note(note_id)

            deck_id = note.cards()[0].current_deck_id() if note.cards() else None
            deck_name = ''
            if deck_id:
                deck_name = aqt.mw.col.decks.get(deck_id)['name']

            note_info = {
                'fields': {k: note[k] for k in note.keys()},
                'deck': deck_name,
                'preserve_original': True  # Flag to indicate this note shouldn't be deleted
            }
            notes_to_process.append(note_info)
            log_action(f"[QUEUE] Manual queue of note from {note_info['deck']}")

        # Process the queued notes
        process_queued_notes()

        # Refresh browser view
        browser.model.reset()


    """Create an imgfetcher menu and add browser actions to it."""
    menu = aqt.qt.QMenu("AutoCard", browser.form.menubar)
    browser.form.menubar.addMenu(menu)

    gen_from_cards_action = aqt.qt.QAction('&Create Kanji/Vocab Cards from selection', browser.form.menubar)
    gen_from_cards_action.setStatusTip('Fetches')
    gen_from_cards_action.triggered.connect(on_process_selected)
    menu.addAction(gen_from_cards_action)

    # Add action to generate mnemonics for selected cards
    def on_generate_mnemonics():
        # Get selected notes
        selected_notes = browser.selectedNotes()
        if not selected_notes:
            # Show warning if no notes selected
            from aqt.utils import showWarning
            showWarning("Please select some notes first.")
            return

        # Process the selected notes in a background thread to avoid blocking UI
        def process_mnemonics():
            processed_notes = process_kanji_cards_for_mnemonics(selected_notes)
            # Refresh browser view on the main thread
            aqt.mw.taskman.run_on_main(browser.model.reset)
            # Send notification
            send_notification("Mnemonic Generation Complete", f"Generated mnemonics for {len(processed_notes)} cards")

        threading.Thread(target=process_mnemonics, daemon=True).start()

    gen_mnemonics_action = aqt.qt.QAction('Generate &Mnemonics for selected cards', browser.form.menubar)
    gen_mnemonics_action.setStatusTip('Generates mnemonics for selected kanji cards')
    gen_mnemonics_action.triggered.connect(on_generate_mnemonics)
    menu.addAction(gen_mnemonics_action)

    # Add action to generate mnemonics for a single selected card with text editing
    def on_generate_single_mnemonic():
        # Get selected notes
        selected_notes = browser.selectedNotes()
        if not selected_notes:
            # Show warning if no notes selected
            from aqt.utils import showWarning
            showWarning("Please select a note first.")
            return

        # Ensure only one note is selected
        if len(selected_notes) > 1:
            from aqt.utils import showWarning
            showWarning("Please select only one note.")
            return

        note_id = selected_notes[0]
        note = browser.mw.col.get_note(note_id)

        # Create dialog for editing text
        from aqt.qt import QDialog, QVBoxLayout, QLabel, QTextEdit, QDialogButtonBox, Qt

        dialog = QDialog(browser)
        dialog.setWindowTitle("Edit Text for Mnemonic Generation")

        layout = QVBoxLayout()

        # Get meaning and reading from note
        meaning = note['meanings'] if 'meanings' in note else ''
        if ";" in meaning:
            meaning = meaning.split(";")[0]

        reading_for_mnemonic = kata_to_hira(note['reading_on']) if note['reading_on'] else note['reading_kun']
        radicals = note['radicals_names'].split(", ") if 'radicals_names' in note else []

        # Add labels and text edits for meaning and reading
        layout.addWidget(QLabel("Meaning:"))
        meaning_edit = QTextEdit()
        meaning_edit.setText(meaning)
        layout.addWidget(meaning_edit)

        layout.addWidget(QLabel("Reading:"))
        reading_edit = QTextEdit()
        reading_edit.setText(reading_for_mnemonic)
        layout.addWidget(reading_edit)

        layout.addWidget(QLabel("Radicals (comma separated):"))
        radicals_edit = QTextEdit()
        radicals_edit.setText(", ".join(radicals))
        layout.addWidget(radicals_edit)

        # Add buttons
        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Horizontal,
            dialog
        )
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        dialog.setLayout(layout)

        # Show dialog and handle result
        if dialog.exec():
            # Get edited values
            edited_meaning = meaning_edit.toPlainText()
            edited_reading = reading_edit.toPlainText()
            edited_radicals = [r.strip() for r in radicals_edit.toPlainText().split(",")]

            # Process in background thread
            def process_single_mnemonic():
                try:
                    # Generate mnemonics
                    meaning_mnemonic, reading_mnemonic = get_reading_and_meaning_mnemonic(
                        edited_meaning, edited_radicals, edited_reading, load_known_kanji()
                    )

                    # Update note
                    note['meaning_mnemonic'] = meaning_mnemonic
                    note['reading_mnemonic'] = reading_mnemonic
                    browser.mw.col.update_note(note)

                    # Refresh browser view on the main thread
                    aqt.mw.taskman.run_on_main(browser.model.reset)

                    log_action(f"[INFO] Mnemonics for note: {note.id} generated with edited text.")

                    # Send notification
                    kanji = note['kanji'] if 'kanji' in note else ''
                    send_notification("Mnemonic Generation Complete", f"Generated mnemonics for kanji: {kanji}")
                except Exception as e:
                    log_action(f"[ERROR] Failed to generate mnemonics for note: {note.id}, error: {e}")
                    traceback.print_exc()
                    # Show error on main thread
                    from aqt.utils import showWarning
                    aqt.mw.taskman.run_on_main(lambda: showWarning(f"Error generating mnemonics: {e}"))

            threading.Thread(target=process_single_mnemonic, daemon=True).start()

    gen_single_mnemonic_action = aqt.qt.QAction('Generate Mnemonic for &Single Card (with editing)', browser.form.menubar)
    gen_single_mnemonic_action.setStatusTip('Generates mnemonics for a single selected kanji card with text editing')
    gen_single_mnemonic_action.triggered.connect(on_generate_single_mnemonic)
    menu.addAction(gen_single_mnemonic_action)


def setup_menu(mw):
    from aqt.qt import QAction, QMenu, QDialog, QVBoxLayout, QSpinBox, QDialogButtonBox

    def open_logfile():
        os.system(f'open "{LOGFILE_PATH}"')

    def open_custom_reading_mnemonics_file():
        os.system(f'open "{CUSTOM_READING_MNEMONICS_PATH}"')

    def set_client_mode():
        set_mode('client')
        log_action('[MODE] Switched to client mode')

    def set_server_mode():
        set_mode('server')
        log_action('[MODE] Switched to server mode')

    def show_wk_level_dialog():
        # Create dialog
        dialog = QDialog(mw)
        dialog.setWindowTitle("Modify WK Level")

        # Create layout
        layout = QVBoxLayout()

        # Create spin box for level input
        level_input = QSpinBox(dialog)
        level_input.setMinimum(1)
        level_input.setMaximum(60)  # WK has 60 levels
        level_input.setValue(CUR_WK_LEVEL)  # Set current level
        layout.addWidget(level_input)

        # Create button box
        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            dialog
        )
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        dialog.setLayout(layout)

        # Show dialog and handle result
        if dialog.exec():
            new_level = level_input.value()
            change_wk_level(new_level)
            log_action(f'[LEVEL] Changed WK level to {new_level}')

    # Create menu
    menu = QMenu('CardAutoGen', mw)

    # Add log file action
    action_log = QAction('Open Logfile', mw)
    action_log.triggered.connect(open_logfile)
    menu.addAction(action_log)

    action_custom_reading_mnemonics = QAction('Configure Custom Reading Mnemonics', mw)
    action_custom_reading_mnemonics.triggered.connect(open_custom_reading_mnemonics_file)
    menu.addAction(action_custom_reading_mnemonics)

    # Add WK level action
    action_wk = QAction('Modify WK Level', mw)
    action_wk.triggered.connect(show_wk_level_dialog)
    menu.addAction(action_wk)

    # Add mode actions
    action_client = QAction('Is client mode', mw)
    action_client.setCheckable(True)
    action_server = QAction('Is server mode', mw)
    action_server.setCheckable(True)

    mode = get_mode()
    action_client.setChecked(mode == 'client')
    action_server.setChecked(mode == 'server')

    def toggle_client():
        if not action_client.isChecked():
            action_client.setChecked(True)
        action_server.setChecked(False)
        set_client_mode()

    def toggle_server():
        if not action_server.isChecked():
            action_server.setChecked(True)
        action_client.setChecked(False)
        set_server_mode()

    action_client.triggered.connect(toggle_client)
    action_server.triggered.connect(toggle_server)

    menu.addAction(action_client)
    menu.addAction(action_server)

    # Add automatic mnemonic generation toggle
    action_auto_mnemonic = QAction('Automatic mnemonic generation', mw)
    action_auto_mnemonic.setCheckable(True)
    action_auto_mnemonic.setChecked(config.get('auto_mnemonic_generation', True))

    def toggle_auto_mnemonic():
        config.set('auto_mnemonic_generation', action_auto_mnemonic.isChecked())
        log_action(f'[CONFIG] Automatic mnemonic generation set to {action_auto_mnemonic.isChecked()}')

    action_auto_mnemonic.triggered.connect(toggle_auto_mnemonic)
    menu.addAction(action_auto_mnemonic)

    mw.form.menuTools.addMenu(menu)


# Modify the process_queued_notes function to respect preserve_original flag
def process_queued_notes():
    print(f"[DEBUG] Processing queued notes: {notes_to_process}")
    if not notes_to_process:
        return

    col = aqt.mw.col
    new_kanji = []

    while notes_to_process:
        note_info = notes_to_process.pop(0)
        fields = note_info['fields']
        source_deck = note_info['deck']
        preserve_original = note_info.get('preserve_original', False)

        # Build a search query for the note in Encountered::Staging
        query = f'deck:"Encountered::Staging"'
        for field, value in note_info['fields'].items():
            # only add the field if it's not empty
            if value and value != '' and len(value) < 32:
                query += f' {field}:"{value}"'

        note_ids = col.find_notes(query)
        print(f"[DEBUG] Query: {query}, note_ids: {note_ids}")
        for nid in note_ids:
            note = col.get_note(nid)
            # Extract kanji/vocab information with field name handling
            kanji_field = ''
            kana_field = ''
            meaning_field = ''

            word_source = source_deck

            print(f"Note model: {note.note_type()['name']}")

            # Try different field name patterns
            if note.note_type()['name'] == 'Yomitan Encountered':
                word_source = note['SourceURL']
                kanji_field = note['Japanese']
                kana_field = note['Kana']
                meaning_field = note['English']
            elif note.note_type()['name'] == 'DaKanji':
                word_source = "DaKanji"
                kanji_field = note['Kanji']
                kana_field = note['Kana']
                meaning_field = note['Translations']
            else:
                # Fallback to original field names
                kanji_field = note['kanji']
                kana_field = note['kana']
                meaning_field = note['meaning']

            if not kana_field or not meaning_field:
                log_action(f"[ERROR] Missing kana or meaning for note: {note.id}, skipping.")
                continue

            # Process kanji characters
            kanji_only = get_kanji_chars(kanji_field)

            suspend = False
            max_level = 0
            for char in kanji_only:
                if should_create_kanji_card(char):
                    if create_kanji_card(char, col):
                        new_kanji.append(char)
                        print(f"[DEBUG] Kanji {char} created.")
                else:
                    level = get_kanji_level(char)
                    if level and level > CUR_WK_LEVEL:
                        suspend = True
                        max_level = max(max_level, level)

            # Create vocabulary card
            tag = f"unlock_at_wk_{max_level}" if suspend else None
            did_create_note = create_word_card(
                kanji_field,
                kana_field,
                list(kanji_only),
                meaning_field,
                word_source,
                col,
                suspend=suspend,
                tag=tag
            )

            # Only delete the original note if it's from Staging and preserve_original is False
            if source_deck == 'Encountered::Staging' and not preserve_original:
                    log_action(f"[DELETE] Staging note: {kanji_field} / {kana_field} the note has the following id: {nid}")
                    col.remove_notes([nid])
            else:
                log_action(f"[INFO] Staging note: {kanji_field} not deleted. preserve_original = {preserve_original}")

            print("I am HERE")


def find_kanji_notes_with_generatable_mnemonics():
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in find_kanji_notes_with_generatable_mnemonics, skipping.")
        return

    # Build a search query for notes in Encountered::Kanji that need mnemonics
    query = (
        'deck:"Encountered::Kanji" '
        '(reading_mnemonic: OR meaning_mnemonic:) '  # ':' with no string after it matches empty fields
        '-tag:autocard_mnemonic_failed'  # exclude notes with failure tag
    )

    print(f"[DEBUG] Query: {query}")

    return col.find_notes(query)

def process_kanji_cards_for_mnemonics(note_ids: list[int] = None):
    col = aqt.mw.col
    if not col:
        log_action("[ERROR] Collection not found in process_kanji_cards_for_mnemonics, skipping.")
        return

    for note_id in note_ids:
        note = col.get_note(note_id)

        print(f"[DEBUG] Generating mnemonics for {note['kanji']}")

        # get mnemonics from llm
        try:
            meanings = note['meanings'] if note['meanings'] else ''
            meaning = meanings
            if ";" in meanings:
                meaning = meanings.split(";")[0]

            #note['meaning_mnemonic'], original_meaning_story = get_meaning_mnemonic(meaning, note['radicals_names'].split(", "))
            reading_for_mnemonic = kata_to_hira(note['reading_on']) if note['reading_on'] else note['reading_kun']
            meaning_mnemonic, reading_mnemonic = get_reading_and_meaning_mnemonic(meaning, note['radicals_names'].split(", "), reading_for_mnemonic, load_known_kanji())
            #note['reading_mnemonic'] = get_reading_mnemonic(reading_for_mnemonic, meaning, original_meaning_story, load_known_kanji())

            note['meaning_mnemonic'] = meaning_mnemonic
            note['reading_mnemonic'] = reading_mnemonic

            col.update_note(note)
            log_action(f"[INFO] Mnemonics for note: {note.id} generated.")
        except Exception as e:
            # add autocard_mnemonic_failed tag
            log_action(f"[ERROR] Failed to generate mnemonics for note: {note.id}, error: {e}")
            traceback.print_exc()
            note.add_tag('autocard_mnemonic_failed')
        # todo write the error to the note's info field


    return note_ids


# --- Hook for new note creation ---
def get_kanji_chars(text):
    # Remove all hiragana and katakana from the string
    return re.sub(r'[^\u4e00-\u9faf]', '', text)

def setup_review_hook():
    """Setup the review hook to handle unsuspending vocabulary cards."""

    def on_card_reviewed(reviewer, card, ease):
        print(f"[DEBUG] Review hook called for card {card.id}")
        # Check if the card is from Encountered::Kanji deck
        deck_name = reviewer.mw.col.decks.name(card.did)
        print(f"[DEBUG] Deck name: {deck_name}")
        if not deck_name.startswith("Encountered::Kanji"):
            return

        note = card.note()
        kanji = note['kanji']  # Get the kanji character from the card


        print(f"[DEBUG] Kanji card reviewed: {kanji}, card type {card.type}")

        # Check if the card has graduated from learning
        if card.type == 2:  # 2 represents "mature" cards that have graduated from learning
            print(f"[DEBUG] Kanji card graduated: {kanji}")
            # Search for vocabulary cards containing this kanji
            col = reviewer.mw.col
            vocab_notes = col.find_notes(f'deck:"Encountered::Vocabulary" kanji:*{kanji}*')

            for nid in vocab_notes:
                note = col.get_note(nid)
                # Unsuspend all cards from this note
                for card in note.cards():
                    if card.queue == -1:  # If card is suspended
                        card.queue = 0  # 0 represents "new" state
                        card.flush()
                        log_action(f"[UNSUSPEND] Unsuspended vocabulary card containing kanji {kanji}")

    # Register the hook
    gui_hooks.reviewer_did_answer_card.append(on_card_reviewed)

def before_sync():
    print(f"[DEBUG] Before sync hook called")
    # if we are in client mode, try to call the server
    if config.get('mode') == 'client':
        try:
            print(f"[DEBUG] Trying to call server")
            response = requests.post(f"http://{config.get('server_url')}:{config.get('server_anki_connect_port')}", json={
                'action': 'sync',
                'version': 6
            })
            print(f"[DEBUG] Server response: {response.text}")
        except Exception as e:
            print(f"[ERROR] Error calling server: {e}")
    else:
        print(f"[DEBUG] Not in client mode, skipping sync request on other machine")

# Add this to the initialization code
def init():
    # Existing init code...

    # Add browser menu
    from aqt.gui_hooks import browser_menus_did_init
    browser_menus_did_init.append(setup_browser_menu)

hooks.note_will_be_added.append(on_note_added)

setup_menu(aqt.mw)

anki.hooks.addHook(
    'browser.setupMenus',
    setup_browser_menu
)

gui_hooks.sync_will_start.append(before_sync)

print(f"[DEBUG] Menu setup complete")

load_known_kanji()

def poll_queue():
    while True:
        process_queued_notes()
        time.sleep(5)  # Check every 5 seconds

def deferred_editing_queue():
    while True:
        if config.get('auto_mnemonic_generation', True):
            gen_mnemonics_note_ids = find_kanji_notes_with_generatable_mnemonics()
            process_kanji_cards_for_mnemonics(gen_mnemonics_note_ids)
        time.sleep(10)

# Start the poller in a background thread (safe if process_queued_notes only uses the DB, not GUI)
threading.Thread(target=poll_queue, daemon=True).start()
threading.Thread(target=deferred_editing_queue, daemon=True).start()

# Add this to the initialization code
setup_review_hook()
