import json
from datetime import datetime
from core.paths import get_memory_path

def update_memory(data: dict) -> None:
    """Update long-term memory with new values under categories."""
    path = get_memory_path()
    if path.exists():
        try:
            memory = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            memory = {}
    else:
        memory = {}

    today = datetime.now().strftime("%Y-%m-%d")

    for category, keys in data.items():
        if category not in memory:
            memory[category] = {}
        for key, val_dict in keys.items():
            if isinstance(val_dict, dict):
                value = val_dict.get("value")
            else:
                value = val_dict
            memory[category][key] = {
                "value": value,
                "updated": today
            }

    path.write_text(json.dumps(memory, indent=2), encoding="utf-8")


def forget_memory_fn(key: str, category: str = "notes") -> str:
    """Remove a key-value memory entry from a specific category."""
    path = get_memory_path()
    if not path.exists():
        return "No memories found to forget, sir."
    try:
        memory = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return f"Error reading memories: {e}"

    if category in memory and key in memory[category]:
        del memory[category][key]
        path.write_text(json.dumps(memory, indent=2), encoding="utf-8")
        return f"Forgot {category}/{key}, sir."
    else:
        return f"Could not find key '{key}' in category '{category}', sir."
