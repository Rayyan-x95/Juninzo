import asyncio
import re
import threading
import json
import sys
import traceback
from datetime import datetime

# Prevent UnicodeEncodeError when printing emojis/unicode characters on Windows terminal
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(errors='replace')
        sys.stderr.reconfigure(errors='replace')
    except Exception:
        pass

import sounddevice as sd
from google import genai
from google.genai import types
from ui import JuninzoUI
from core.paths import API_CONFIG_PATH, PROMPT_PATH
from core.tool_registry import TOOL_DECLARATIONS, execute_tool
from actions.ambient_awareness.monitor import AmbientAwarenessMonitor



LIVE_MODEL          = "models/gemini-2.5-flash-native-audio-preview-12-2025"
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024
MAX_BACKOFF         = 120   # max seconds between reconnect attempts

def _get_api_key() -> str:
    """Read Gemini API key from config file, with fallback to environment."""
    import os
    # 1️⃣ Environment variable – highest priority (useful for Docker/CI)
    if key := os.getenv("GEMINI_API_KEY"):
        return key.strip()
    # 2️⃣ Existing file
    if API_CONFIG_PATH.is_file():
        try:
            data = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            if key := data.get("gemini_api_key", "").strip():
                return key
        except Exception:
            pass  # fall through to prompt
    # 3️⃣ No key yet – ask the user (GUI if a QApplication exists)
    from PyQt6.QtWidgets import QInputDialog, QMessageBox, QApplication, QLineEdit
    app = QApplication.instance() or QApplication([])
    while True:
        text, ok = QInputDialog.getText(
            None,
            "Juninzo Setup",
            "Enter your Gemini API key (get one at https://aistudio.google.com):",
            QLineEdit.EchoMode.Password,
        )
        if not ok:                     # user cancelled
            QMessageBox.critical(None, "Setup aborted",
                                 "Juninzo cannot run without a Gemini API key.")
            sys.exit(1)
        if text.strip():
            # Save for next run
            API_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            API_CONFIG_PATH.write_text(
                json.dumps({"gemini_api_key": text.strip()}, indent=2),
                encoding="utf-8",
            )
            return text.strip()
        QMessageBox.warning(None, "Invalid input", "Key cannot be empty.")


def _load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "You are JUNINZO, Ninety5 Industries' AI assistant. "
            "Be concise, direct, and always use the provided tools to complete tasks. "
            "Never simulate or guess results — always call the appropriate tool."
        )

def _load_soul() -> str:
    from core.paths import get_soul_path
    soul_path = get_soul_path()
    if soul_path.exists():
        try:
            return soul_path.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    return "You are Juninzo, a helpful AI assistant."

def _load_markdown_memory() -> str:
    from core.paths import get_memory_path
    user_path = get_memory_path().parent / "USER.md"
    mem_path = get_memory_path().parent / "MEMORY.md"
    parts = []
    
    if user_path.exists():
        try:
            content = user_path.read_text(encoding="utf-8").strip()
            if content:
                parts.append(content)
        except Exception:
            pass
            
    if mem_path.exists():
        try:
            content = mem_path.read_text(encoding="utf-8").strip()
            if content:
                parts.append(content)
        except Exception:
            pass
            
    return "\n\n".join(parts)

_SKILLS_INDEX_CACHE = None

def _build_skills_index() -> str:
    global _SKILLS_INDEX_CACHE
    if _SKILLS_INDEX_CACHE is not None:
        return _SKILLS_INDEX_CACHE

    try:
        from core.paths import get_hermes_skills_dir
        skills_dir = get_hermes_skills_dir()
        if not skills_dir.exists():
            _SKILLS_INDEX_CACHE = ""
            return ""

        from core.tool_registry import _parse_frontmatter

        skills = []
        for child in skills_dir.iterdir():
            if not child.is_dir() or child.name.startswith(".") or child.name.startswith("_") or child.name == "archive":
                continue
            skill_md = child / "SKILL.md"
            if skill_md.exists():
                try:
                    content = skill_md.read_text(encoding="utf-8")[:1000]
                    frontmatter, _ = _parse_frontmatter(content)
                    name = frontmatter.get("name", child.name)
                    description = frontmatter.get("description", "")
                    skills.append((name, description))
                except Exception:
                    pass

        if not skills:
            _SKILLS_INDEX_CACHE = ""
            return ""

        skills.sort(key=lambda s: s[0])
        lines = [
            "## Skills (mandatory)",
            "Before replying, scan the skills below. If a skill matches or is even partially relevant "
            "to your task, you MUST load it with skill_view(name) and follow its instructions. "
            "Err on the side of loading — it is always better to have context you don't need "
            "than to miss critical steps, pitfalls, or established workflows.",
            "",
            "<available_skills>"
        ]
        for name, desc in skills:
            if desc:
                lines.append(f"  - {name}: {desc}")
            else:
                lines.append(f"  - {name}")
        lines.append("</available_skills>")
        
        _SKILLS_INDEX_CACHE = "\n".join(lines)
    except Exception:
        _SKILLS_INDEX_CACHE = ""

    return _SKILLS_INDEX_CACHE

_CTRL_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)

def _clean_transcript(text: str) -> str:    
    text = _CTRL_RE.sub("", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)
    return text.strip()

# TOOL_DECLARATIONS and execute_tool are now in core/tool_registry.py


class JuninzoLive:

    def __init__(self, ui: JuninzoUI):
        self.ui             = ui
        self.session        = None
        self.audio_in_queue = None
        self.out_queue      = None
        self._loop          = None
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self._phone_active  = False   # True while phone mic is streaming; pauses PC mic
        self._shutdown_flag = asyncio.Event()  # set to trigger graceful shutdown
        self.ui.on_text_command  = self._on_text_command
        self.ui.on_remote_clicked = self._make_remote_key
        self._turn_done_event: asyncio.Event | None = None
        self._dashboard     = None

    def _make_remote_key(self):
        """Called from Qt main thread when user presses Remote Control."""
        if self._dashboard is None:
            self.ui.write_log(
                "SYS: Dashboard unavailable. "
                "Run: pip install fastapi \"uvicorn[standard]\" cryptography"
            )
            return None
        key    = self._dashboard.new_key()
        url    = self._dashboard.get_url()
        manual = self._dashboard.get_manual_url()
        return url, key, f"{url}/auto-login?key={key}", manual

    def _on_text_command(self, text: str):
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
        )

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self.ui.set_state("SPEAKING")
        elif not self.ui.muted:
            self.ui.set_state("LISTENING")

    def speak(self, text: str):
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
        )

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"Sir, {tool_name} encountered an error. {short}")

    def _request_shutdown(self):
        """Signal graceful shutdown from any context (tool call, etc.)."""
        # Stop ambient awareness monitor
        if hasattr(self, "ambient_monitor"):
            self.ambient_monitor.stop()

        self._shutdown_flag.set()

    def _build_config(self) -> types.LiveConnectConfig:
        from datetime import datetime

        # Load stable identity (SOUL)
        soul = _load_soul()

        # Load context memories (USER.md / MEMORY.md)
        mem_str = _load_markdown_memory()

        # Load core volatile system instructions
        sys_prompt = _load_system_prompt()

        now      = datetime.now()
        time_str = now.strftime("%A, %B %d, %Y — %I:%M %p")
        time_ctx = (
            f"[CURRENT DATE & TIME]\n"
            f"Right now it is: {time_str}\n"
            f"Use this to calculate exact times for reminders.\n\n"
        )

        # Load skills index
        skills_index = _build_skills_index()

        parts = [
            soul,
            time_ctx
        ]
        if mem_str:
            parts.append("[MEMORY & CONTEXT]\n" + mem_str)
        if skills_index:
            parts.append(skills_index)
        parts.append("[CORE PROTOCOL]\n" + sys_prompt)

        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n\n".join(parts),
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            session_resumption=types.SessionResumptionConfig(),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Charon"
                    )
                )
            ),
        )

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        """Delegate tool execution to the centralized registry."""
        return await execute_tool(
            fc, self.ui, self.speak,
            on_shutdown=self._request_shutdown,
            on_reconnect=self._request_reconnect,
        )

    def _request_reconnect(self):
        """Thread-safe request to reconnect the session."""
        if self._loop:
            self._loop.call_soon_threadsafe(self._request_reconnect_internal)

    def _request_reconnect_internal(self):
        self.ui.write_log("SYS: Reconnecting session...")
        if hasattr(self, "_session_tasks") and self._session_tasks:
            for task in self._session_tasks:
                if not task.done():
                    task.cancel()
            self._session_tasks.clear()

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(media=msg)

    async def _listen_audio(self):
        print("[JUNINZO] 🎤 Mic started")
        loop = asyncio.get_running_loop()

        def callback(indata, _frames, _time_info, status):
                    with self._speaking_lock:
                        juninzo_speaking = self._is_speaking
                    if not juninzo_speaking and not self.ui.muted and not self._phone_active:
                        data = indata.tobytes()
                        loop.call_soon_threadsafe(
                            self.out_queue.put_nowait,
                            {"data": data, "mime_type": "audio/pcm"}
                        )

        try:
            with sd.InputStream(
                samplerate=SEND_SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=CHUNK_SIZE,
                callback=callback,
            ):
                print("[JUNINZO] 🎤 Mic stream open")
                while True:
                    await asyncio.sleep(0.1)
        except Exception as e:
            print(f"[JUNINZO] ❌ Mic: {e}")
            raise

    async def _receive_audio(self):
        print("[JUNINZO] 👂 Recv started")
        out_buf, in_buf = [], []

        try:
            while True:
                async for response in self.session.receive():

                    if response.data:
                        if self._turn_done_event and self._turn_done_event.is_set():
                            self._turn_done_event.clear()
                        self.audio_in_queue.put_nowait(response.data)

                    if response.server_content:
                        sc = response.server_content

                        if sc.output_transcription and sc.output_transcription.text:
                            txt = _clean_transcript(sc.output_transcription.text)
                            if txt:
                                out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = _clean_transcript(sc.input_transcription.text)
                            if txt:
                                in_buf.append(txt)

                        if sc.turn_complete:
                            if self._turn_done_event:
                                self._turn_done_event.set()

                            full_in = " ".join(in_buf).strip()
                            if full_in:
                                self.ui.write_log(f"You: {full_in}")
                                if self._dashboard:
                                    asyncio.create_task(self._dashboard.broadcast({
                                        "type": "log", "speaker": "user",
                                        "text": full_in,
                                        "ts": datetime.now().isoformat(),
                                    }))
                            in_buf = []

                            full_out = " ".join(out_buf).strip()
                            if full_out:
                                self.ui.write_log(f"Juninzo: {full_out}")
                                if self._dashboard:
                                    asyncio.create_task(self._dashboard.broadcast({
                                        "type": "log", "speaker": "juninzo",
                                        "text": full_out,
                                        "ts": datetime.now().isoformat(),
                                    }))
                            out_buf = []

                    if response.tool_call:
                        fn_responses = []
                        for fc in response.tool_call.function_calls:
                            print(f"[JUNINZO] 📞 {fc.name}")
                            fr = await self._execute_tool(fc)
                            fn_responses.append(fr)
                        await self.session.send_tool_response(
                            function_responses=fn_responses
                        )
        except Exception as e:
            print(f"[JUNINZO] ❌ Recv: {e}")
            traceback.print_exc()
            raise

    async def _play_audio(self):
        print("[JUNINZO] 🔊 Play started")

        stream = sd.RawOutputStream(
            samplerate=RECEIVE_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_SIZE,
        )
        stream.start()

        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        self.audio_in_queue.get(),
                        timeout=0.1
                    )
                except asyncio.TimeoutError:
                    if (
                        self._turn_done_event
                        and self._turn_done_event.is_set()
                        and self.audio_in_queue.empty()
                    ):
                        self.set_speaking(False)
                        self._turn_done_event.clear()
                    continue
                self.set_speaking(True)
                await asyncio.to_thread(stream.write, chunk)
        except Exception as e:
            print(f"[JUNINZO] ❌ Play: {e}")
            raise
        finally:
            self.set_speaking(False)
            stream.stop()
            stream.close()

    async def _relay_phone_audio(self) -> None:
        """Forward phone mic PCM chunks from dashboard queue into the Gemini Live session."""
        q = self._dashboard._phone_audio_queue
        while True:
            try:
                chunk = await asyncio.wait_for(q.get(), timeout=1.0)
            except asyncio.TimeoutError:
                # No audio for 1 s → phone mic inactive, give PC mic back
                self._phone_active = False
                continue
            self._phone_active = True   # phone is streaming — silence PC mic
            with self._speaking_lock:
                speaking = self._is_speaking
            if not speaking and not self.ui.muted:
                try:
                    self.out_queue.put_nowait(chunk)
                except asyncio.QueueFull:
                    pass

    def _on_phone_connected(self) -> None:
        self.ui.write_log("SYS: Phone connected via Remote Dashboard.")
        self.ui.notify_phone_connected()

    # ── dashboard command relay ─────────────────────────────────────────────

    async def _process_dashboard_commands(self) -> None:
        while True:
            try:
                text = await asyncio.wait_for(
                    self._dashboard._command_queue.get(), timeout=0.5
                )
                if not text:
                    continue
                # Wait up to 8s for session to become ready after a wake
                for _ in range(80):
                    if self.session:
                        break
                    await asyncio.sleep(0.1)
                if self.session:
                    await self.session.send_client_content(
                        turns={"parts": [{"text": text}]},
                        turn_complete=True,
                    )
                    self.ui.write_log(f"[Web]: {text}")
                else:
                    print(f"[Dashboard] Dropped command (no session): {text}")
            except asyncio.TimeoutError:
                pass
            except Exception as e:
                print(f"[Dashboard] Command error: {e}")
                await asyncio.sleep(0.5)

    # ── main loop ───────────────────────────────────────────────────────────

    async def run(self):
        self._loop = asyncio.get_running_loop()

        # Initialize ambient awareness monitor
        self.ambient_monitor = AmbientAwarenessMonitor(self.ui, self.speak)
        self.ambient_monitor.start()

        client = genai.Client(
            api_key=_get_api_key(),
            http_options={"api_version": "v1beta"}
        )

        # Start dashboard (optional — needs: pip install fastapi "uvicorn[standard]" cryptography)
        try:
            from dashboard.server import DashboardServer
            self._dashboard = DashboardServer()
            self._dashboard.set_connect_callback(self._on_phone_connected)
            asyncio.create_task(self._dashboard.serve())
            # Runs for the whole lifetime, not just inside an active session
            asyncio.create_task(self._process_dashboard_commands())
        except Exception as e:
            print(f"[Dashboard] Disabled: {e}")
            self._dashboard = None

        backoff = 3  # initial reconnect delay in seconds

        while not self._shutdown_flag.is_set():
            try:
                print("[JUNINZO] Connecting...")
                self.ui.set_state("THINKING")
                config = self._build_config()

                async with (
                    client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session          = session
                    self.audio_in_queue   = asyncio.Queue()
                    self.out_queue        = asyncio.Queue(maxsize=200)
                    self._turn_done_event = asyncio.Event()

                    backoff = 3  # reset on successful connection
                    print("[JUNINZO] Connected.")
                    self.ui.set_state("LISTENING")
                    self.ui.write_log("SYS: JUNINZO online.")

                    if self._dashboard:
                        await self._dashboard.broadcast({"type": "status", "state": "active"})

                    self._session_tasks = []
                    self._session_tasks.append(tg.create_task(self._send_realtime()))
                    self._session_tasks.append(tg.create_task(self._listen_audio()))
                    self._session_tasks.append(tg.create_task(self._receive_audio()))
                    self._session_tasks.append(tg.create_task(self._play_audio()))
                    if self._dashboard:
                        self._session_tasks.append(tg.create_task(self._relay_phone_audio()))

            except Exception as e:
                print(f"[JUNINZO] Error: {e}")
                traceback.print_exc()
                self.ui.write_log(f"ERR: Connection lost — retrying in {backoff}s")
            finally:
                self.session = None

            # Check for graceful shutdown
            if self._shutdown_flag.is_set():
                break

            self.set_speaking(False)
            self.ui.set_state("SLEEPING")

            if self._dashboard:
                await self._dashboard.broadcast({"type": "status", "state": "sleeping"})

            print(f"[JUNINZO] Reconnecting in {backoff}s...")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF)  # exponential backoff

        # Graceful shutdown
        print("[JUNINZO] 🔴 Shutting down gracefully.")
        self.ui.write_log("SYS: JUNINZO offline.")
        import time
        time.sleep(1)
        sys.exit(0)

def main():
    ui = JuninzoUI("face.png")

    def runner():
        ui.wait_for_api_key()
        juninzo = JuninzoLive(ui)
        try:
            asyncio.run(juninzo.run())
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()

if __name__ == "__main__":
    main()