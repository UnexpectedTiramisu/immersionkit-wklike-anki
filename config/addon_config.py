import yaml
import os

MNEMONIC_GENERATION_ALWAYS = "always"
MNEMONIC_GENERATION_LOCKED = "locked"
MNEMONIC_GENERATION_NEVER = "never"

MNEMONIC_GENERATION_MODES = {
    MNEMONIC_GENERATION_ALWAYS,
    MNEMONIC_GENERATION_LOCKED,
    MNEMONIC_GENERATION_NEVER,
}


def normalize_mnemonic_generation_mode(value):
    if value in MNEMONIC_GENERATION_MODES:
        return value

    return MNEMONIC_GENERATION_ALWAYS


class AddonConfig:
    def __init__(self, config_path):
        self.config_path = config_path
        self.default_config = {
            'mode': 'client',
            'wk_level': 1,
            'mnemonic_generation_mode': MNEMONIC_GENERATION_ALWAYS,
            'auto_generate_tts': True,
            'show_manual_work_on_main_screen': False,
        }
        self._config = None
        self.load()

    def load(self):
        """Load configuration from file"""
        if not os.path.exists(self.config_path):
            self._config = self.default_config.copy()
            self.save()
            return

        with open(self.config_path, 'r', encoding='utf-8') as f:
            self._config = yaml.safe_load(f) or {}

        # Ensure all default values exist
        for key, value in self.default_config.items():
            if key not in self._config:
                self._config[key] = value

        self._config["mnemonic_generation_mode"] = normalize_mnemonic_generation_mode(
            self._config["mnemonic_generation_mode"]
        )

        self.save()  # Save to ensure any missing defaults are written

    def save(self):
        """Save configuration to file"""
        with open(self.config_path, 'w', encoding='utf-8') as f:
            yaml.safe_dump(self._config, f)

    def get(self, key, default=None):
        """Get a configuration value"""
        return self._config.get(key, default)

    def set(self, key, value):
        """Set a configuration value"""
        self._config[key] = value
        self.save()
