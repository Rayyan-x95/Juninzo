# image_generator.py
import io
import sys
import time
import subprocess
from pathlib import Path
from google import genai
from google.genai import types

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except AttributeError:
    pass

def _get_api_key() -> str:
    from memory.config_manager import get_gemini_key
    return get_gemini_key() or ""

def _get_desktop() -> Path:
    from config import is_linux
    import os
    if is_linux():
        xdg = os.environ.get("XDG_DESKTOP_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Desktop"

def _open_image(path: Path) -> None:
    from config import is_windows, is_mac
    try:
        if is_windows():
            subprocess.Popen(["cmd", "/c", "start", "", str(path)], shell=False)
        elif is_mac():
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as e:
        print(f"[ImageGen] ⚠️ Could not open image: {e}")

def image_generator(parameters: dict, player=None, speak=None) -> str:
    prompt = parameters.get("prompt", "").strip()
    output_path_str = parameters.get("output_path", "").strip()
    aspect_ratio = parameters.get("aspect_ratio", "1:1").strip()

    if not prompt:
        return "Please describe what you want me to generate, sir."

    api_key = _get_api_key()
    if not api_key:
        return "Gemini API key is not configured, sir. Please configure it first."

    if player:
        player.write_log(f"[ImageGen] Generating: {prompt[:40]}")
    if speak:
        speak("Generating the image now, sir. This will take a few seconds.")

    print(f"[ImageGen] Prompt: {prompt} | Ratio: {aspect_ratio}")

    try:
        client = genai.Client(api_key=api_key)
        result = client.models.generate_images(
            model='imagen-4.0-generate-001',
            prompt=prompt,
            config=types.GenerateImagesConfig(
                number_of_images=1,
                output_mime_type="image/jpeg",
                aspect_ratio=aspect_ratio
            )
        )

        if not result.generated_images:
            return "No image was generated. Please try again with a different prompt, sir."

        generated_image = result.generated_images[0]
        
        # Resolve output path
        desktop = _get_desktop()
        if output_path_str:
            out_path = Path(output_path_str)
            if not out_path.is_absolute():
                out_path = desktop / out_path
        else:
            ts = int(time.time())
            out_path = desktop / f"juninzo_design_{ts}.jpg"

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(generated_image.image.image_bytes)

        print(f"[ImageGen] Saved: {out_path}")
        _open_image(out_path)

        msg = f"I have generated the image for you, sir. Saved to {out_path.name}."
        if speak:
            speak(msg)
        return f"{msg}\nPath: {out_path}"

    except Exception as e:
        print(f"[ImageGen] ❌ Error: {e}")
        return f"Image generation failed, sir: {e}"
