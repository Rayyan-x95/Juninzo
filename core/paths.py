"""
Canonical path definitions for the Juninzo project.

All modules should import paths from here instead of
redefining get_base_dir() locally.
"""
import sys
import os
from pathlib import Path


def _get_base_dir() -> Path:
    """Return the project root, whether running from source or frozen (PyInstaller)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = _get_base_dir()
CONFIG_DIR      = BASE_DIR / "config"
API_CONFIG_PATH = CONFIG_DIR / "api_keys.json"
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"

def get_memory_dir() -> Path:
    from core.profile_manager import get_active_profile, ensure_profile_exists
    profile = get_active_profile()
    profile_dir = ensure_profile_exists(profile)
    return profile_dir / "memory"

def get_memory_path() -> Path:
    return get_memory_dir() / "long_term.json"

def get_soul_path() -> Path:
    from core.profile_manager import get_active_profile, ensure_profile_exists
    profile = get_active_profile()
    profile_dir = ensure_profile_exists(profile)
    return profile_dir / "SOUL.md"

def get_skills_dir() -> Path:
    from core.profile_manager import get_active_profile, ensure_profile_exists
    profile = get_active_profile()
    profile_dir = ensure_profile_exists(profile)
    return profile_dir / "skills"


def get_hermes_skills_dir() -> Path:
    if sys.platform == "win32":
        appdata = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return appdata / "hermes" / "skills"

    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home) / "hermes" / "skills"

    return Path.home() / ".local" / "share" / "hermes" / "skills"

