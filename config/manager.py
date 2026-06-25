"""
Configuration Manager for Juninzo.

Handles loading, saving, and managing configuration settings.
Supports profiles, environment variables, and runtime updates.

Author: Juninzo Team
"""

import json
import os
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass, asdict, field
import threading

CONFIG_DIR = Path(__file__).parent.parent.parent / "config"
DEFAULT_CONFIG_FILE = CONFIG_DIR / "config.json"
PROFILES_DIR = CONFIG_DIR / "profiles"


@dataclass
class AudioConfig:
    """Audio configuration settings."""
    wake_word: str = "hey juninzo"
    sensitivity: float = 0.5
    sample_rate: int = 16000
    chunk_size: int = 1024
    silence_threshold: int = 500
    max_recording_seconds: int = 10


@dataclass
class UIConfig:
    """User interface configuration."""
    theme: str = "dark"
    show_hud: bool = True
    hud_position: str = "top-right"
    font_size: int = 14
    animations: bool = True
    voice_feedback: bool = True
    notification_duration: int = 5  # seconds


@dataclass
class MemoryConfig:
    """Memory system configuration."""
    episodic_retention_days: int = 30
    semantic_similarity_threshold: float = 0.7
    working_memory_size: int = 10
    consolidation_interval_minutes: int = 60
    embedding_model: str = "all-MiniLM-L6-v2"


@dataclass
class ProactiveConfig:
    """Proactive intelligence configuration."""
    check_interval_seconds: int = 60
    suggestion_cooldown_minutes: int = 10
    enable_break_reminders: bool = True
    enable_water_reminders: bool = True
    enable_posture_reminders: bool = True
    focus_break_threshold_minutes: int = 90


@dataclass
class PluginConfig:
    """Plugin system configuration."""
    auto_load_plugins: bool = True
    plugin_directories: list = field(default_factory=lambda: ["plugins"])
    sandbox_plugins: bool = True
    max_plugin_memory_mb: int = 100


@dataclass
class JuninzoConfig:
    """Main configuration for Juninzo."""
    audio: AudioConfig = field(default_factory=AudioConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    proactive: ProactiveConfig = field(default_factory=ProactiveConfig)
    plugins: PluginConfig = field(default_factory=PluginConfig)
    
    # Runtime settings
    debug_mode: bool = False
    log_level: str = "INFO"
    version: str = "1.0.0"


class ConfigManager:
    """Manages configuration loading and saving."""
    
    def __init__(self, config_path: Path = None):
        self.config_path = config_path or DEFAULT_CONFIG_FILE
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.profiles_dir = PROFILES_DIR
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        
        self._config: Optional[JuninzoConfig] = None
        self._lock = threading.RLock()
        self._load_config()
    
    def _load_config(self):
        """Load configuration from file."""
        with self._lock:
            if self.config_path.exists():
                try:
                    with open(self.config_path, "r") as f:
                        data = json.load(f)
                    self._config = self._dict_to_config(data)
                except Exception as e:
                    print(f"[Config] Error loading config: {e}")
                    self._config = JuninzoConfig()
            else:
                self._config = JuninzoConfig()
                self.save_config()  # Save defaults
    
    def _dict_to_config(self, data: dict) -> JuninzoConfig:
        """Convert dictionary to JuninzoConfig object."""
        config = JuninzoConfig()
        
        # Update nested dataclasses
        if "audio" in data:
            for key, value in data["audio"].items():
                if hasattr(config.audio, key):
                    setattr(config.audio, key, value)
        
        if "ui" in data:
            for key, value in data["ui"].items():
                if hasattr(config.ui, key):
                    setattr(config.ui, key, value)
        
        if "memory" in data:
            for key, value in data["memory"].items():
                if hasattr(config.memory, key):
                    setattr(config.memory, key, value)
        
        if "proactive" in data:
            for key, value in data["proactive"].items():
                if hasattr(config.proactive, key):
                    setattr(config.proactive, key, value)
        
        if "plugins" in data:
            for key, value in data["plugins"].items():
                if hasattr(config.plugins, key):
                    setattr(config.plugins, key, value)
        
        # Update root fields
        for key in ["debug_mode", "log_level", "version"]:
            if key in data:
                setattr(config, key, data[key])
        
        return config
    
    def _config_to_dict(self) -> dict:
        """Convert JuninzoConfig to dictionary."""
        return asdict(self._config)
    
    def get_config(self) -> JuninzoConfig:
        """Get the current configuration."""
        with self._lock:
            return self._config
    
    def update_config(self, updates: dict):
        """Update configuration with new values."""
        with self._lock:
            # Update nested sections
            for section, values in updates.items():
                if hasattr(self._config, section) and isinstance(values, dict):
                    section_obj = getattr(self._config, section)
                    for key, value in values.items():
                        if hasattr(section_obj, key):
                            setattr(section_obj, key, value)
                elif hasattr(self._config, section):
                    setattr(self._config, section, values)
            
            self.save_config()
    
    def save_config(self):
        """Save current configuration to file."""
        with self._lock:
            try:
                with open(self.config_path, "w") as f:
                    json.dump(self._config_to_dict(), f, indent=2)
            except Exception as e:
                print(f"[Config] Error saving config: {e}")
    
    def reset_to_defaults(self):
        """Reset configuration to defaults."""
        with self._lock:
            self._config = JuninzoConfig()
            self.save_config()
    
    # Profile management
    def save_profile(self, name: str):
        """Save current configuration as a profile."""
        profile_path = self.profiles_dir / f"{name}.json"
        try:
            with open(profile_path, "w") as f:
                json.dump(self._config_to_dict(), f, indent=2)
            print(f"[Config] Profile '{name}' saved.")
        except Exception as e:
            print(f"[Config] Error saving profile: {e}")
    
    def load_profile(self, name: str) -> bool:
        """Load a profile as current configuration."""
        profile_path = self.profiles_dir / f"{name}.json"
        if not profile_path.exists():
            print(f"[Config] Profile '{name}' not found.")
            return False
        
        try:
            with open(profile_path, "r") as f:
                data = json.load(f)
            self._config = self._dict_to_config(data)
            self.save_config()
            print(f"[Config] Profile '{name}' loaded.")
            return True
        except Exception as e:
            print(f"[Config] Error loading profile: {e}")
            return False
    
    def list_profiles(self) -> list:
        """List available profiles."""
        profiles = []
        for profile_file in self.profiles_dir.glob("*.json"):
            profiles.append(profile_file.stem)
        return profiles
    
    def get_value(self, key_path: str, default=None):
        """Get a configuration value by dot-notation path."""
        with self._lock:
            parts = key_path.split(".")
            obj = self._config
            for part in parts:
                if hasattr(obj, part):
                    obj = getattr(obj, part)
                else:
                    return default
            return obj
    
    def set_value(self, key_path: str, value):
        """Set a configuration value by dot-notation path."""
        with self._lock:
            parts = key_path.split(".")
            obj = self._config
            # Navigate to parent
            for part in parts[:-1]:
                if hasattr(obj, part):
                    obj = getattr(obj, part)
                else:
                    return False
            # Set the final attribute
            if hasattr(obj, parts[-1]):
                setattr(obj, parts[-1], value)
                self.save_config()
                return True
            return False


# Global instance
_config_manager: Optional[ConfigManager] = None


def get_config_manager() -> ConfigManager:
    """Get the global config manager instance."""
    global _config_manager
    if _config_manager is None:
        _config_manager = ConfigManager()
    return _config_manager


def get_config() -> JuninzoConfig:
    """Get the current configuration."""
    return get_config_manager().get_config()


# Convenience functions
def get_audio_config() -> AudioConfig:
    return get_config().audio

def get_ui_config() -> UIConfig:
    return get_config().ui

def get_memory_config() -> MemoryConfig:
    return get_config().memory

def get_proactive_config() -> ProactiveConfig:
    return get_config().proactive

def get_plugin_config() -> PluginConfig:
    return get_config().plugins


if __name__ == "__main__":
    print("Juninzo Configuration Manager v1.0")
    
    # Test configuration
    config = get_config()
    print(f"Default wake word: {config.audio.wake_word}")
    print(f"UI theme: {config.ui.theme}")
    
    # Update a setting
    cfg_mgr = get_config_manager()
    cfg_mgr.set_value("audio.wake_word", "hey juninzo assistant")
    print(f"Updated wake word: {get_audio_config().wake_word}")
    
    # List profiles
    print(f"Available profiles: {cfg_mgr.list_profiles()}")
    
    # Save a profile
    cfg_mgr.save_profile("development")
    print("Profile saved!")