"""
Backward compatibility stub for configuration management.
Redirects key retrieval to core paths API configuration.
"""
import json
from core.paths import API_CONFIG_PATH

def get_gemini_key() -> str:
    """Retrieve the Gemini API key from the active configuration file."""
    try:
        with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f).get("gemini_api_key", "")
    except Exception:
        return ""
