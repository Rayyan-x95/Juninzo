import json
import shutil
from pathlib import Path
from core.paths import BASE_DIR, CONFIG_DIR

ACTIVE_PROFILE_PATH = CONFIG_DIR / "active_profile.json"
PROFILES_DIR = BASE_DIR / "profiles"

def get_active_profile() -> str:
    if not ACTIVE_PROFILE_PATH.exists():
        return "default"
    try:
        data = json.loads(ACTIVE_PROFILE_PATH.read_text(encoding="utf-8"))
        return data.get("active_profile", "default")
    except Exception:
        return "default"

def set_active_profile(profile_name: str) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    ACTIVE_PROFILE_PATH.write_text(
        json.dumps({"active_profile": profile_name}, indent=4),
        encoding="utf-8"
    )

def list_profiles() -> list[str]:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    # Ensure default exists
    ensure_profile_exists("default")
    return sorted([p.name for p in PROFILES_DIR.iterdir() if p.is_dir()])

def ensure_profile_exists(profile_name: str) -> Path:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    profile_dir = PROFILES_DIR / profile_name
    profile_dir.mkdir(parents=True, exist_ok=True)
    
    # Initialize subdirectories
    mem_dir = profile_dir / "memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    skills_dir = profile_dir / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)
    
    # Check and initialize SOUL.md
    soul_path = profile_dir / "SOUL.md"
    if not soul_path.exists():
        global_soul = BASE_DIR / "SOUL.md"
        if global_soul.exists():
            try:
                shutil.copy(global_soul, soul_path)
            except Exception:
                pass
        if not soul_path.exists():
            soul_path.write_text(
                "# Core Persona\n"
                "You are Juninzo, a highly advanced agentic AI assistant.\n"
                "You are capable of executing complex workflows, running code, controlling the computer, and maintaining deep memory.\n"
                "Always act with precision, speed, and helpfulness, sir.",
                encoding="utf-8"
            )
            
    # Check and initialize long_term.json
    lt_path = mem_dir / "long_term.json"
    if not lt_path.exists():
        global_lt = BASE_DIR / "memory" / "long_term.json"
        if global_lt.exists():
            try:
                shutil.copy(global_lt, lt_path)
            except Exception:
                pass
        if not lt_path.exists():
            lt_path.write_text("{}", encoding="utf-8")
            
    # Check and initialize USER.md
    user_md_path = mem_dir / "USER.md"
    if not user_md_path.exists():
        global_user = BASE_DIR / "memory" / "USER.md"
        if global_user.exists():
            try:
                shutil.copy(global_user, user_md_path)
            except Exception:
                pass
        if not user_md_path.exists():
            user_md_path.write_text("# User Information & Preferences\n", encoding="utf-8")
            
    # Check and initialize MEMORY.md
    mem_md_path = mem_dir / "MEMORY.md"
    if not mem_md_path.exists():
        global_mem = BASE_DIR / "memory" / "MEMORY.md"
        if global_mem.exists():
            try:
                shutil.copy(global_mem, mem_md_path)
            except Exception:
                pass
        if not mem_md_path.exists():
            mem_md_path.write_text("# World & Project Memories\n", encoding="utf-8")
            
    # Check and initialize config.yaml
    cfg_path = profile_dir / "config.yaml"
    if not cfg_path.exists():
        cfg_path.write_text(
            "model: \"nvidia/nemotron-3-super-120b-a12b\"\n"
            "model_light: \"nvidia/nemotron-3-nano-30b-a3b\"\n"
            "provider: \"nvidia\"\n"
            "temperature: 1.0\n"
            "top_p: 0.95\n"
            "max_tokens: 16384\n"
            "enable_thinking: true\n"
            "reasoning_budget: 16384\n",
            encoding="utf-8"
        )
        
    return profile_dir

def create_profile(profile_name: str, clone_from: str = "default") -> str:
    profile_name = "".join(c for c in profile_name if c.isalnum() or c in ("-", "_")).strip()
    if not profile_name:
        return "Error: Invalid profile name."
        
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    target_dir = PROFILES_DIR / profile_name
    if target_dir.exists():
        return f"Error: Profile '{profile_name}' already exists."
        
    source_dir = PROFILES_DIR / clone_from
    if not source_dir.exists():
        ensure_profile_exists(clone_from)
        
    try:
        shutil.copytree(source_dir, target_dir)
        return f"Profile '{profile_name}' successfully created by cloning '{clone_from}'."
    except Exception as e:
        return f"Error creating profile: {e}"

def delete_profile(profile_name: str) -> bool:
    if profile_name == "default":
        return False  # Cannot delete default profile
    profile_dir = PROFILES_DIR / profile_name
    if profile_dir.exists() and profile_dir.is_dir():
        try:
            shutil.rmtree(profile_dir)
            if get_active_profile() == profile_name:
                set_active_profile("default")
            return True
        except Exception:
            return False
    return False
