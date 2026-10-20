import aqt

from typing import Optional
from types import ModuleType
from importlib import import_module

from ..diagnostics.addon_logging import log_action
from ..runtime.state import config

AWESOMETTS_ADDON_ID = "1436550454"

AWESEMETTS_PRESET_NAME = "Microsoft Azure Mayu JP"

def find_addon_by_name(addon_name: str) -> Optional[ModuleType]:
    from aqt import mw
    for name in mw.addonManager.allAddons():
        print("addon name ", name)
        if name == addon_name:
            print(f"Found addon: {name}")
            try:
                return import_module(name)
            except ModuleNotFoundError:
                pass

    return None

awesometts_module = find_addon_by_name(AWESOMETTS_ADDON_ID)
awesometts_addon = getattr(awesometts_module, "awesometts", None)

def get_available_presets():
    """Get all available AwesomeTTS presets"""
    if awesometts_addon is None:
        return {}
    return awesometts_addon.config['presets']

def list_preset_names():
    """Get list of preset names"""
    presets = get_available_presets()
    return list(presets.keys())

def generate_tts_with_preset(note, text, destination_field_name=None):
    """
    Generate TTS audio using an AwesomeTTS preset
    
    Args:
        note: Anki note object
        text: Text to convert to speech
        preset_name: Name of the preset to use
        destination_field_name: Optional field name to append the audio tag to
    """
    if not config.get("auto_generate_tts", True):
        log_action("[TTS] Skipped generation because auto_generate_tts is disabled")
        return

    if awesometts_addon is None:
        log_action("[TTS] Skipped generation because AwesomeTTS is not installed")
        return

    from aqt import mw
    col = mw.col
    if col is None:
        print("[ERROR] Anki collection is not loaded.")
        return
    
    # Get the preset configuration
    presets = awesometts_addon.config['presets']
    
    if AWESEMETTS_PRESET_NAME not in presets:
        raise ValueError(f"Preset '{AWESEMETTS_PRESET_NAME}' not found. Available presets: {list(presets.keys())}")
    
    preset = presets[AWESEMETTS_PRESET_NAME]
    
    def on_success(path):
        """Called when TTS generation succeeds"""
        # Use Anki's media.addFile() to properly register the file
        filename = col.media.addFile(path)
        audio_tag = '[sound:%s]' % filename
        
        if destination_field_name:
            # Overwrite destination field
            note[destination_field_name] = audio_tag
            # Save the note
            col.update_note(note)
        else:
            # Just return the path for manual handling
            print(f"Audio generated: {path}")
    
    def on_failure(exception, text):
        """Called when TTS generation fails"""
        print(f"TTS generation failed: {exception}")
        aqt.utils.showWarning(f"Failed to generate TTS: {exception}")
    
    # Call the TTS service using the preset
    awesometts_addon.router(
        svc_id=preset['service'],
        text=text,
        options=preset,
        callbacks=dict(
            okay=on_success,
            fail=on_failure
        )
    )
