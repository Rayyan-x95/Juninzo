"""
Tool registry for JUNINZO.

Each tool is registered with its declaration (for Gemini) and a handler
function. New tools only need to be added here — no more editing 3 places
in main.py.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import subprocess
import sys
from datetime import datetime
import threading
import traceback
from typing import Any, Callable

from actions.screen_processor import screen_process

# Prevent UnicodeEncodeError when printing emojis/unicode characters on Windows terminal
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(errors='replace')
        sys.stderr.reconfigure(errors='replace')
    except Exception:
        pass

from google.genai import types
from core.memory_manager import update_memory, forget_memory_fn

# Action and memory imports are loaded lazily inside their respective handlers.


# ── Tool declarations (sent to Gemini) ────────────────────────────────────────

TOOL_DECLARATIONS: list[dict] = [
    {
        "name": "open_app",
        "description": (
            "Opens any application on the computer. "
            "Use this whenever the user asks to open, launch, or start any app, "
            "website, or program. Always call this tool — never just say you opened it."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {
                    "type": "STRING",
                    "description": "Exact name of the application (e.g. 'WhatsApp', 'Chrome', 'Spotify')"
                }
            },
            "required": ["app_name"]
        }
    },
    {
        "name": "web_search",
        "description": "Searches the web for any information.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query":  {"type": "STRING", "description": "Search query"},
                "mode":   {"type": "STRING", "description": "search (default) or compare"},
                "items":  {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Items to compare"},
                "aspect": {"type": "STRING", "description": "price | specs | reviews"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "weather_report",
        "description": "Gives the weather report to user",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name"}
            },
            "required": ["city"]
        }
    },
    {
        "name": "send_message",
        "description": "Sends a text message via WhatsApp, Telegram, or other messaging platform.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "receiver":     {"type": "STRING", "description": "Recipient contact name"},
                "message_text": {"type": "STRING", "description": "The message to send"},
                "platform":     {"type": "STRING", "description": "Platform: WhatsApp, Telegram, etc."}
            },
            "required": ["receiver", "message_text", "platform"]
        }
    },
    {
        "name": "reminder",
        "description": "Sets a timed reminder using Task Scheduler.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "date":    {"type": "STRING", "description": "Date in YYYY-MM-DD format"},
                "time":    {"type": "STRING", "description": "Time in HH:MM format (24h)"},
                "message": {"type": "STRING", "description": "Reminder message text"}
            },
            "required": ["date", "time", "message"]
        }
    },
    {
        "name": "youtube_video",
        "description": (
            "Controls YouTube. Use for: playing videos, summarizing a video's content, "
            "getting video info, or showing trending videos."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "play | summarize | get_info | trending (default: play)"},
                "query":  {"type": "STRING", "description": "Search query for play action"},
                "save":   {"type": "BOOLEAN", "description": "Save summary to Notepad (summarize only)"},
                "region": {"type": "STRING", "description": "Country code for trending e.g. TR, US"},
                "url":    {"type": "STRING", "description": "Video URL for get_info action"},
            },
            "required": []
        }
    },
    {
        "name": "screen_process",
        "description": (
            "Captures and analyzes the screen or webcam image. "
            "MUST be called when user asks what is on screen, what you see, "
            "analyze my screen, look at camera, etc. "
            "You have NO visual ability without this tool. "
            "After calling this tool, stay SILENT — the vision module speaks directly."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "angle": {"type": "STRING", "description": "'screen' to capture display, 'camera' for webcam. Default: 'screen'"},
                "text":  {"type": "STRING", "description": "The question or instruction about the captured image"}
            },
            "required": ["text"]
        }
    },
    {
        "name": "computer_settings",
        "description": (
            "Controls the computer: volume, brightness, window management, keyboard shortcuts, "
            "typing text on screen, closing apps, fullscreen, dark mode, WiFi, restart, shutdown, "
            "scrolling, tab management, zoom, screenshots, lock screen, refresh/reload page. "
            "Use for ANY single computer control command."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "The action to perform"},
                "description": {"type": "STRING", "description": "Natural language description of what to do"},
                "value":       {"type": "STRING", "description": "Optional value: volume level, text to type, etc."}
            },
            "required": []
        }
    },
    {
        "name": "browser_control",
        "description": (
            "Controls any web browser. Use for: opening websites, searching the web, "
            "clicking elements, filling forms, scrolling, screenshots, navigation, any web-based task. "
            "Always pass the 'browser' parameter when the user specifies a browser (e.g. 'open in Edge', "
            "'use Firefox', 'open Chrome'). Multiple browsers can run simultaneously."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "go_to | search | click | type | scroll | fill_form | smart_click | smart_type | get_text | get_url | press | new_tab | close_tab | screenshot | back | forward | reload | switch | list_browsers | close | close_all"},
                "browser":     {"type": "STRING", "description": "Target browser: chrome | edge | firefox | opera | operagx | brave | vivaldi | safari. Omit to use the currently active browser."},
                "url":         {"type": "STRING", "description": "URL for go_to / new_tab action"},
                "query":       {"type": "STRING", "description": "Search query for search action"},
                "engine":      {"type": "STRING", "description": "Search engine: google | bing | duckduckgo | yandex (default: google)"},
                "selector":    {"type": "STRING", "description": "CSS selector for click/type"},
                "text":        {"type": "STRING", "description": "Text to click or type"},
                "description": {"type": "STRING", "description": "Element description for smart_click/smart_type"},
                "direction":   {"type": "STRING", "description": "up | down for scroll"},
                "amount":      {"type": "INTEGER", "description": "Scroll amount in pixels (default: 500)"},
                "key":         {"type": "STRING", "description": "Key name for press action (e.g. Enter, Escape, F5)"},
                "path":        {"type": "STRING", "description": "Save path for screenshot"},
                "incognito":   {"type": "BOOLEAN", "description": "Open in private/incognito mode"},
                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "file_controller",
        "description": "Manages files and folders: list, create, delete, move, copy, rename, read, write, find, disk usage.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "list | create_file | create_folder | delete | move | copy | rename | read | write | find | largest | disk_usage | organize_desktop | info"},
                "path":        {"type": "STRING", "description": "File/folder path or shortcut: desktop, downloads, documents, home"},
                "destination": {"type": "STRING", "description": "Destination path for move/copy"},
                "new_name":    {"type": "STRING", "description": "New name for rename"},
                "content":     {"type": "STRING", "description": "Content for create_file/write"},
                "name":        {"type": "STRING", "description": "File name to search for"},
                "extension":   {"type": "STRING", "description": "File extension to search (e.g. .pdf)"},
                "count":       {"type": "INTEGER", "description": "Number of results for largest"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "desktop_control",
        "description": "Controls the desktop: wallpaper, organize, clean, list, stats.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "wallpaper | wallpaper_url | organize | clean | list | stats | task"},
                "path":   {"type": "STRING", "description": "Image path for wallpaper"},
                "url":    {"type": "STRING", "description": "Image URL for wallpaper_url"},
                "mode":   {"type": "STRING", "description": "by_type or by_date for organize"},
                "task":   {"type": "STRING", "description": "Natural language desktop task"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "code_helper",
        "description": "Writes, edits, explains, runs, or builds code files.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "write | edit | explain | run | build | auto (default: auto)"},
                "description": {"type": "STRING", "description": "What the code should do or what change to make"},
                "language":    {"type": "STRING", "description": "Programming language (default: python)"},
                "output_path": {"type": "STRING", "description": "Where to save the file"},
                "file_path":   {"type": "STRING", "description": "Path to existing file for edit/explain/run/build"},
                "code":        {"type": "STRING", "description": "Raw code string for explain"},
                "args":        {"type": "STRING", "description": "CLI arguments for run/build"},
                "timeout":     {"type": "INTEGER", "description": "Execution timeout in seconds (default: 30)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "dev_agent",
        "description": "Builds complete multi-file projects from scratch: plans, writes files, installs deps, opens VSCode, runs and fixes errors.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "description":  {"type": "STRING", "description": "What the project should do"},
                "language":     {"type": "STRING", "description": "Programming language (default: python)"},
                "project_name": {"type": "STRING", "description": "Optional project folder name"},
                "timeout":      {"type": "INTEGER", "description": "Run timeout in seconds (default: 30)"},
            },
            "required": ["description"]
        }
    },
    {
        "name": "computer_control",
        "description": "Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots, find elements on screen.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "type | smart_type | click | double_click | right_click | hotkey | press | scroll | move | copy | paste | screenshot | wait | clear_field | focus_window | screen_find | screen_click | random_data | user_data"},
                "text":        {"type": "STRING", "description": "Text to type or paste"},
                "x":           {"type": "INTEGER", "description": "X coordinate"},
                "y":           {"type": "INTEGER", "description": "Y coordinate"},
                "keys":        {"type": "STRING", "description": "Key combination e.g. 'ctrl+c'"},
                "key":         {"type": "STRING", "description": "Single key e.g. 'enter'"},
                "direction":   {"type": "STRING", "description": "up | down | left | right"},
                "amount":      {"type": "INTEGER", "description": "Scroll amount (default: 3)"},
                "seconds":     {"type": "NUMBER",  "description": "Seconds to wait"},
                "title":       {"type": "STRING",  "description": "Window title for focus_window"},
                "description": {"type": "STRING",  "description": "Element description for screen_find/screen_click"},
                "type":        {"type": "STRING",  "description": "Data type for random_data"},
                "field":       {"type": "STRING",  "description": "Field for user_data: name|email|city"},
                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},
                "path":        {"type": "STRING",  "description": "Save path for screenshot"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "game_updater",
        "description": (
            "THE ONLY tool for ANY Steam or Epic Games request. "
            "Use for: installing, downloading, updating games, listing installed games, "
            "checking download status, scheduling updates. "
            "ALWAYS call directly for any Steam/Epic/game request. "
            "NEVER use browser_control or web_search for Steam/Epic."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":    {"type": "STRING",  "description": "update | install | list | download_status | schedule | cancel_schedule | schedule_status (default: update)"},
                "platform":  {"type": "STRING",  "description": "steam | epic | both (default: both)"},
                "game_name": {"type": "STRING",  "description": "Game name (partial match supported)"},
                "app_id":    {"type": "STRING",  "description": "Steam AppID for install (optional)"},
                "hour":      {"type": "INTEGER", "description": "Hour for scheduled update 0-23 (default: 3)"},
                "minute":    {"type": "INTEGER", "description": "Minute for scheduled update 0-59 (default: 0)"},
                "shutdown_when_done": {"type": "BOOLEAN", "description": "Shut down PC when download finishes"},
            },
            "required": []
        }
    },
    {
        "name": "flight_finder",
        "description": "Searches Google Flights and speaks the best options.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "origin":      {"type": "STRING",  "description": "Departure city or airport code"},
                "destination": {"type": "STRING",  "description": "Arrival city or airport code"},
                "date":        {"type": "STRING",  "description": "Departure date (any format)"},
                "return_date": {"type": "STRING",  "description": "Return date for round trips"},
                "passengers":  {"type": "INTEGER", "description": "Number of passengers (default: 1)"},
                "cabin":       {"type": "STRING",  "description": "economy | premium | business | first"},
                "save":        {"type": "BOOLEAN", "description": "Save results to Notepad"},
            },
            "required": ["origin", "destination", "date"]
        }
    },
    {
        "name": "shutdown_juninzo",
        "description": (
            "Shuts down the assistant completely. "
            "Call this when the user expresses intent to end the conversation, "
            "close the assistant, say goodbye, or stop Juninzo. "
            "The user can say this in ANY language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        }
    },
    {
        "name": "file_processor",
        "description": (
            "Processes any file that the user has uploaded or dropped onto the interface. "
            "Use this when the user refers to an uploaded file and wants an action on it. "
            "Supports: images (describe/ocr/resize/compress/convert), "
            "PDFs (summarize/extract_text/to_word), "
            "Word docs & text files (summarize/fix/reformat/translate), "
            "CSV/Excel (analyze/stats/filter/sort/convert), "
            "JSON/XML (validate/format/analyze), "
            "code files (explain/review/fix/optimize/run/document/test), "
            "audio (transcribe/trim/convert/info), "
            "video (trim/extract_audio/extract_frame/compress/transcribe/info), "
            "archives (list/extract), "
            "presentations (summarize/extract_text). "
            "ALWAYS call this tool when a file has been uploaded and the user gives a command about it. "
            "If the user's command is ambiguous, pick the most logical action for that file type."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "file_path": {
                    "type": "STRING",
                    "description": "Full path to the uploaded file. Leave empty to use the currently uploaded file."
                },
                "action": {
                    "type": "STRING",
                    "description": (
                        "What to do with the file. Examples by type:\n"
                        "image: describe | ocr | resize | compress | convert | info\n"
                        "pdf: summarize | extract_text | to_word | info\n"
                        "docx/txt: summarize | fix | reformat | translate_hint | word_count | to_bullet\n"
                        "csv/excel: analyze | stats | filter | sort | convert | info\n"
                        "json: validate | format | analyze | to_csv\n"
                        "code: explain | review | fix | optimize | run | document | test\n"
                        "audio: transcribe | trim | convert | info\n"
                        "video: trim | extract_audio | extract_frame | compress | transcribe | info | convert\n"
                        "archive: list | extract\n"
                        "pptx: summarize | extract_text | analyze"
                    )
                },
                "instruction": {
                    "type": "STRING",
                    "description": "Free-form instruction if action doesn't cover it. E.g. 'translate this to Turkish', 'find all email addresses'"
                },
                "format": {
                    "type": "STRING",
                    "description": "Target format for conversion. E.g. 'mp3', 'pdf', 'csv', 'png'"
                },
                "width":     {"type": "INTEGER", "description": "Target width for image resize"},
                "height":    {"type": "INTEGER", "description": "Target height for image resize"},
                "scale":     {"type": "NUMBER",  "description": "Scale factor for image resize (e.g. 0.5)"},
                "quality":   {"type": "INTEGER", "description": "Quality 1-100 for image/video compress"},
                "start":     {"type": "STRING",  "description": "Start time for trim: seconds or HH:MM:SS"},
                "end":       {"type": "STRING",  "description": "End time for trim: seconds or HH:MM:SS"},
                "timestamp": {"type": "STRING",  "description": "Timestamp for video frame extraction HH:MM:SS"},
                "column":    {"type": "STRING",  "description": "Column name for CSV filter/sort"},
                "value":     {"type": "STRING",  "description": "Filter value for CSV filter"},
                "condition": {"type": "STRING",  "description": "Filter condition: equals|contains|gt|lt"},
                "ascending": {"type": "BOOLEAN", "description": "Sort order for CSV sort (default: true)"},
                "save":      {"type": "BOOLEAN", "description": "Save result to file (default: true)"},
                "destination": {"type": "STRING", "description": "Output folder for archive extract"},
            },
            "required": []
        }
    },
    {
        "name": "save_memory",
        "description": (
            "Save an important personal fact about the user to long-term memory. "
            "Call this silently whenever the user reveals something worth remembering: "
            "name, age, city, job, preferences, hobbies, relationships, projects, or future plans. "
            "Do NOT call for: weather, reminders, searches, or one-time commands. "
            "Do NOT announce that you are saving — just call it silently. "
            "Values must be in English regardless of the conversation language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": (
                        "identity — name, age, birthday, city, job, language, nationality | "
                        "preferences — favorite food/color/music/film/game/sport, hobbies | "
                        "projects — active projects, goals, things being built | "
                        "relationships — friends, family, partner, colleagues | "
                        "wishes — future plans, things to buy, travel dreams | "
                        "notes — habits, schedule, anything else worth remembering"
                    )
                },
                "key":   {"type": "STRING", "description": "Short snake_case key (e.g. name, favorite_food, sister_name)"},
                "value": {"type": "STRING", "description": "Concise value in English (e.g. Fatih, pizza, older sister)"},
            },
            "required": ["category", "key", "value"]
        }
    },
    {
        "name": "forget_memory",
        "description": (
            "Remove a specific fact from long-term memory. "
            "Call when the user explicitly asks to forget something, correct outdated info, "
            "or says something like 'that's not true anymore' or 'forget that'. "
            "If the user corrects a fact, call forget_memory first, then save_memory with the new value."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": "identity | preferences | projects | relationships | wishes | notes"
                },
                "key": {"type": "STRING", "description": "The snake_case key to forget (e.g. favorite_food, city)"},
            },
            "required": ["category", "key"]
        }
    },
    {
        "name": "generate_image",
        "description": (
            "Generates an image using AI (Imagen 3) based on a detailed text prompt. "
            "Use this whenever the user asks to generate, draw, paint, create, or design an image, "
            "photo, picture, background, or illustration."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "prompt": {
                    "type": "STRING",
                    "description": "Detailed text description of the image to generate"
                },
                "output_path": {
                    "type": "STRING",
                    "description": "Optional file path or filename to save the image (defaults to Desktop)"
                },
                "aspect_ratio": {
                    "type": "STRING",
                    "description": "Optional aspect ratio: '1:1', '3:4', '4:3', '9:16', or '16:9' (default: '1:1')"
                }
            },
            "required": ["prompt"]
        }
    },
    {
        "name": "manage_profile",
        "description": (
            "Manages user profiles context for Juninzo. "
            "Use to create a profile, switch to a profile, list all available profiles, "
            "or get the active profile. Switching profiles updates the agent's persona (SOUL.md) and memory."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "create | switch | list | get_active | delete"
                },
                "profile_name": {
                    "type": "STRING",
                    "description": "Name of the profile (for create/switch/delete)"
                },
                "clone_from": {
                    "type": "STRING",
                    "description": "Optional profile name to clone from (for create action, defaults to 'default')"
                }
            },
            "required": ["action"]
        }
    },
    {
        "name": "manage_skills",
        "description": (
            "Manages custom executable tools (skills) for the active profile. "
            "Use to create new skills, list skills, or delete a skill. "
            "Skills are compiled and registered as live tools in real-time."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "create | list | delete"
                },
                "skill_name": {
                    "type": "STRING",
                    "description": "Name of the skill in snake_case (e.g. 'calculate_math')"
                },
                "declaration_json": {
                    "type": "STRING",
                    "description": "JSON string of the tool schema declaration (including name, description, parameters)"
                },
                "python_code": {
                    "type": "STRING",
                    "description": "Python code representing the body of handle_tool(args, ui, speak=None). Must return a result string."
                }
            },
            "required": ["action"]
        }
    },
    {
        "name": "skills_list",
        "description": "List available skills (name + description). Use skill_view(name) to load full content.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": "Optional category filter to narrow results"
                }
            },
            "required": []
        }
    },
    {
        "name": "skill_view",
        "description": "Skills allow for loading information about specific tasks and workflows, as well as scripts and templates. Load a skill's full content or access its linked files (references, templates, scripts). First call returns SKILL.md content plus a 'linked_files' dict showing available references/templates/scripts. To access those, call again with file_path parameter.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {
                    "type": "STRING",
                    "description": "The skill name (use skills_list to see available skills)."
                },
                "file_path": {
                    "type": "STRING",
                    "description": "OPTIONAL: Path to a linked file within the skill (e.g., 'references/api.md', 'templates/config.yaml', 'scripts/validate.py'). Omit to get the main SKILL.md content."
                }
            },
            "required": ["name"]
        }
    },
]


# ── Handler registry ──────────────────────────────────────────────────────────
# Each handler receives (args, ui, speak, **context) and returns a result string.
# The 'speak' callable allows tools to inject speech into the session.
# The 'context' dict may contain 'current_file' for file_processor.

def _handle_open_app(args, ui, **_):
    from actions.open_app import open_app
    return open_app(parameters=args, response=None, player=ui)

def _handle_web_search(args, ui, **_):
    from actions.web_search import web_search as web_search_action
    return web_search_action(parameters=args, player=ui)

def _handle_weather(args, ui, **_):
    from actions.weather_report import weather_action
    return weather_action(parameters=args, player=ui)

def _handle_send_message(args, ui, **_):
    from actions.send_message import send_message
    return send_message(parameters=args, response=None, player=ui, session_memory=None)

def _handle_reminder(args, ui, **_):
    from actions.reminder import reminder
    return reminder(parameters=args, response=None, player=ui)

def _handle_youtube(args, ui, **_):
    from actions.youtube_video import youtube_video
    return youtube_video(parameters=args, response=None, player=ui)

def _handle_computer_settings(args, ui, **_):
    from actions.computer_settings import computer_settings
    return computer_settings(parameters=args, response=None, player=ui)

def _handle_browser_control(args, ui, **_):
    from actions.browser_control import browser_control
    return browser_control(parameters=args, player=ui)

def _handle_file_controller(args, ui, **_):
    from actions.file_controller import file_controller
    return file_controller(parameters=args, player=ui)

def _handle_desktop_control(args, ui, **_):
    from actions.desktop import desktop_control
    return desktop_control(parameters=args, player=ui)

def _handle_code_helper(args, ui, speak=None, **_):
    from actions.code_helper import code_helper
    return code_helper(parameters=args, player=ui, speak=speak)

def _handle_dev_agent(args, ui, speak=None, **_):
    from actions.dev_agent import dev_agent
    return dev_agent(parameters=args, player=ui, speak=speak)

def _handle_computer_control(args, ui, **_):
    from actions.computer_control import computer_control
    return computer_control(parameters=args, player=ui)

def _handle_game_updater(args, ui, speak=None, **_):
    from actions.game_updater import game_updater
    return game_updater(parameters=args, player=ui, speak=speak)

def _handle_flight_finder(args, ui, **_):
    from actions.flight_finder import flight_finder
    return flight_finder(parameters=args, player=ui)

def _handle_file_processor(args, ui, speak=None, current_file=None, **_):
    from actions.file_processor import file_processor
    if not args.get("file_path") and current_file:
        args["file_path"] = current_file
    return file_processor(parameters=args, player=ui, speak=speak)

def _handle_image_generator(args, ui, speak=None, **_):
    from actions.image_generator import image_generator
    return image_generator(parameters=args, player=ui, speak=speak)


def _parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter from markdown content."""
    frontmatter = {}
    body = content
    if not content.startswith("---"):
        return frontmatter, body

    parts = content.split("---", 2)
    if len(parts) >= 3:
        yaml_block = parts[1]
        body = parts[2].lstrip()
        for line in yaml_block.strip().split("\n"):
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            val = value.strip().strip("'\"")
            if val.startswith("[") and val.endswith("]"):
                val = [x.strip().strip("'\"") for x in val[1:-1].split(",") if x.strip()]
            frontmatter[key.strip()] = val
    return frontmatter, body


def _handle_skills_list(args, ui, **_):
    import json
    from core.paths import get_hermes_skills_dir

    skills_dir = get_hermes_skills_dir()
    category_filter = args.get("category")

    if not skills_dir.exists():
        return json.dumps({"success": True, "skills": [], "message": "Skills directory not found."})

    skills = []
    for child in skills_dir.iterdir():
        if not child.is_dir() or child.name.startswith(".") or child.name.startswith("_") or child.name == "archive":
            continue
        skill_md = child / "SKILL.md"
        if skill_md.exists():
            try:
                content = skill_md.read_text(encoding="utf-8")[:4000]
                frontmatter, _ = _parse_frontmatter(content)
                name = frontmatter.get("name", child.name)
                description = frontmatter.get("description", "")
                category = "general"

                if category_filter and category_filter.lower() != category.lower():
                    continue

                skills.append({
                    "name": name,
                    "description": description,
                    "category": category
                })
            except Exception as e:
                print(f"[Skills] Error reading skill metadata for {child.name}: {e}")

    skills.sort(key=lambda s: s["name"])
    return json.dumps({
        "success": True,
        "skills": skills,
        "count": len(skills),
        "hint": "Use skill_view(name) to see full content and linked files"
    }, ensure_ascii=False, indent=2)


def _handle_skill_view(args, ui, **_):
    import json
    from core.paths import get_hermes_skills_dir

    skills_dir = get_hermes_skills_dir()
    name = args.get("name")
    file_path = args.get("file_path")

    if not name:
        return json.dumps({"success": False, "error": "Skill name is required."})

    name_clean = "".join(c for c in name if c.isalnum() or c in ("-", "_", "/")).strip()
    if not name_clean or ".." in name or "\\" in name:
        return json.dumps({"success": False, "error": "Invalid skill name."})

    skill_dir = skills_dir / name_clean
    if not skill_dir.exists():
        found = False
        for child in skills_dir.iterdir():
            if child.is_dir() and child.name.lower() == name_clean.lower():
                skill_dir = child
                found = True
                break
        if not found:
            return json.dumps({"success": False, "error": f"Skill '{name}' not found."})

    if file_path:
        if ".." in file_path or file_path.startswith("/") or file_path.startswith("\\") or ":" in file_path:
            return json.dumps({"success": False, "error": "Invalid file path (path traversal not allowed)."})
        target_file = (skill_dir / file_path).resolve()
        try:
            if not str(target_file).startswith(str(skill_dir.resolve())):
                return json.dumps({"success": False, "error": "Invalid file path."})
            if not target_file.exists() or not target_file.is_file():
                return json.dumps({"success": False, "error": f"File '{file_path}' not found."})
            
            try:
                content = target_file.read_text(encoding="utf-8")
                is_binary = False
            except UnicodeDecodeError:
                content = f"[Binary file, size: {target_file.stat().st_size} bytes]"
                is_binary = True
                
            return json.dumps({
                "success": True,
                "name": name,
                "file": file_path,
                "content": content,
                "is_binary": is_binary
            }, ensure_ascii=False, indent=2)
        except Exception as e:
            return json.dumps({"success": False, "error": f"Failed to read file: {e}"})

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return json.dumps({"success": False, "error": f"SKILL.md not found in skill folder '{skill_dir.name}'."})

    try:
        content = skill_md.read_text(encoding="utf-8")
        frontmatter, _ = _parse_frontmatter(content)
        
        linked_files = {}
        for sub in ("references", "templates", "assets", "scripts"):
            sub_dir = skill_dir / sub
            if sub_dir.exists() and sub_dir.is_dir():
                files = []
                for f in sub_dir.rglob("*"):
                    if f.is_file():
                        files.append(str(f.relative_to(skill_dir)).replace("\\", "/"))
                if files:
                    linked_files[sub] = sorted(files)

        return json.dumps({
            "success": True,
            "name": name,
            "description": frontmatter.get("description", ""),
            "content": content,
            "linked_files": linked_files if linked_files else None,
            "usage_hint": "To view linked files, call skill_view(name, file_path) where file_path is e.g. 'references/api.md'" if linked_files else None
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"success": False, "error": f"Failed to read skill: {e}"})




def _handle_design_asset_lookup(args, ui, speak=None, **_):
    """Handle design asset lookup tool calls."""
    from actions.design_assets.lookup import design_asset_lookup
    return design_asset_lookup(parameters=args, response=None, player=ui)


def _handle_project_health_monitor(args, ui, speak=None, **_):
    """Handle project health monitor tool calls."""
    from actions.project_health.monitor import project_health_monitor
    return project_health_monitor(parameters=args, response=None, player=ui)


def _handle_meeting_to_action_pipeline(args, ui, speak=None, **_):
    """Handle meeting-to-action pipeline tool calls."""
    from actions.meeting_pipeline.process import meeting_to_action_pipeline
    return meeting_to_action_pipeline(parameters=args, response=None, player=ui)


def _handle_get_current_time(args, ui, speak=None, **_):
    now = datetime.now().strftime("%H:%M")
    return f"The current time is {now}."

def _handle_get_active_window(args, ui, speak=None, **_):
    try:
        # Use powershell to get active window title
        ps_cmd = '(Get-Process -Id (Get-ForegroundWindow).Id).MainWindowTitle'
        result = subprocess.run(
            ["powershell.exe", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=2
        )
        title = result.stdout.strip()
        if not title:
            title = "Unknown window"
        return f"Active window: {title}"
    except Exception as e:
        return f"Could not get active window: {e}"

def _handle_get_clipboard(args, ui, speak=None, **_):
    try:
        # Use powershell to get clipboard content
        ps_cmd = 'Get-Clipboard'
        result = subprocess.run(
            ["powershell.exe", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=2
        )
        content = result.stdout.strip()
        if not content:
            content = "(empty)"
        # Truncate if too long for speech
        if len(content) > 200:
            content = content[:200] + "..."
        return f"Clipboard content: {content}"
    except Exception as e:
        return f"Could not get clipboard: {e}"

def _handle_set_tts_voice(args, ui, speak=None, **_):
    voice_name = args.get("voice_name", "").strip()
    if not voice_name:
        return "Error: voice_name is required."
    # Save to memory under preferences.tts_voice
    from core.memory_manager import update_memory
    update_memory({"preferences": {"tts_voice": {"value": voice_name}}})
    return f"TTS voice set to {voice_name}."

# ── Dynamic Tool Loader ────────────────────────────────────────────────────────
DYNAMIC_TOOL_NAMES = set()

def load_dynamic_tools():
    global DYNAMIC_TOOL_NAMES
    # Clean up existing dynamic tools
    for name in list(DYNAMIC_TOOL_NAMES):
        if name in TOOL_HANDLERS:
            del TOOL_HANDLERS[name]
        for decl in list(TOOL_DECLARATIONS):
            if decl.get("name") == name:
                TOOL_DECLARATIONS.remove(decl)
    DYNAMIC_TOOL_NAMES.clear()
    
    try:
        from core.paths import get_skills_dir
        skills_dir = get_skills_dir()
        if not skills_dir.exists():
            return
        for p in skills_dir.rglob("*.py"):
            parts = p.relative_to(skills_dir).parts
            if any(part.startswith(".") or part.startswith("_") or part == "archive" for part in parts):
                continue
            mod_name = f"dynamic_skill_{p.stem}"
            try:
                spec = importlib.util.spec_from_file_location(mod_name, p)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    sys.modules[mod_name] = mod
                    spec.loader.exec_module(mod)
                    if hasattr(mod, "declare_tool") and hasattr(mod, "handle_tool"):
                         decl = mod.declare_tool()
                         tool_name = decl.get("name")
                         if tool_name:
                             # Remove if already exists in declarations to allow overwrites
                             for d in list(TOOL_DECLARATIONS):
                                 if d.get("name") == tool_name:
                                     TOOL_DECLARATIONS.remove(d)
                             TOOL_DECLARATIONS.append(decl)
                             TOOL_HANDLERS[tool_name] = mod.handle_tool
                             DYNAMIC_TOOL_NAMES.add(tool_name)
                             print(f"[Skills] Registered dynamic skill: {tool_name}")
            except BaseException as e:
                print(f"[Skills] Error loading dynamic skill {p.name}: {e}")
                traceback.print_exc()
    except BaseException as e:
        print(f"[Skills] Error accessing skills directory: {e}")


def _handle_manage_profile(args, ui, speak=None, on_reconnect=None, **_):
    action = args.get("action")
    profile_name = args.get("profile_name")
    clone_from = args.get("clone_from", "default")
    
    from core.profile_manager import create_profile, set_active_profile, list_profiles, get_active_profile, delete_profile
    
    if action == "create":
        if not profile_name:
            return "Error: Profile name is required to create a profile."
        res = create_profile(profile_name, clone_from)
        return res
    elif action == "switch":
        if not profile_name:
            return "Error: Profile name is required to switch."
        profiles = list_profiles()
        if profile_name not in profiles:
            return f"Error: Profile '{profile_name}' does not exist. Available profiles: {', '.join(profiles)}"
        set_active_profile(profile_name)
        load_dynamic_tools()
        # Invalidate the skills index cache so the new profile's skills appear in system prompt
        try:
            import main as _main
            _main._SKILLS_INDEX_CACHE = None
        except Exception:
            pass
        msg = f"Switched to profile '{profile_name}', sir. Reconnecting to update session..."
        if speak:
            speak(msg)
        if on_reconnect:
            on_reconnect()
        return msg
    elif action == "delete":
        if not profile_name:
            return "Error: Profile name is required to delete."
        if delete_profile(profile_name):
            return f"Profile '{profile_name}' successfully deleted."
        else:
            return f"Error: Could not delete profile '{profile_name}'."
    elif action == "list":
        profiles = list_profiles()
        active = get_active_profile()
        return f"Available profiles: {', '.join(profiles)}. Active: '{active}'."
    elif action == "get_active":
        active = get_active_profile()
        return f"Active profile is '{active}'."
    else:
        return f"Error: Unknown action '{action}'."


def _handle_manage_skills(args, ui, speak=None, on_reconnect=None, **_):
    action = args.get("action")
    skill_name = args.get("skill_name")
    declaration_json = args.get("declaration_json")
    python_code = args.get("python_code")
    
    from core.paths import get_skills_dir
    skills_dir = get_skills_dir()
    skills_dir.mkdir(parents=True, exist_ok=True)
    
    import re as _re
    if action == "create":
        if not skill_name or not declaration_json or not python_code:
            return "Error: skill_name, declaration_json, and python_code are required to create a skill."
        # Sanitize skill_name: allow only alphanumeric and underscores to prevent path traversal
        if not _re.match(r'^[a-zA-Z0-9_]+$', skill_name):
            return "Error: skill_name must contain only letters, digits, and underscores."
        try:
            decl_dict = json.loads(declaration_json)
        except Exception as e:
            return f"Error: Invalid declaration_json: {e}"

        # Serialize declaration as a JSON string embedded in the generated file.
        # Using json.dumps → json.loads avoids repr() producing a Python set `{...}`.
        decl_json_str = json.dumps(decl_dict, ensure_ascii=False)
        # Escape backslashes and single quotes so the string is safe inside triple-quotes
        decl_json_escaped = decl_json_str.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')

        code_content = f'''# Dynamic skill created by Juninzo
import json
import math
import os
import sys

_DECLARATION = json.loads("""{decl_json_escaped}""")

def declare_tool() -> dict:
    return _DECLARATION

def handle_tool(args, ui, speak=None) -> str:
    # --- Custom Skill Logic ---
{chr(10).join("    " + line for line in python_code.splitlines())}
'''
        file_path = skills_dir / f"{skill_name}.py"
        try:
            file_path.write_text(code_content, encoding="utf-8")
            load_dynamic_tools()
            msg = f"Skill '{skill_name}' successfully created and loaded, sir. Reconnecting to update session..."
            if speak:
                speak(msg)
            if on_reconnect:
                on_reconnect()
            return msg
        except Exception as e:
            return f"Error saving skill: {e}"
    elif action == "delete":
        if not skill_name:
            return "Error: skill_name is required to delete."
        file_path = skills_dir / f"{skill_name}.py"
        if file_path.exists():
            try:
                file_path.unlink()
                load_dynamic_tools()
                return f"Skill '{skill_name}' successfully deleted."
            except Exception as e:
                return f"Error deleting skill: {e}"
        return f"Error: Skill '{skill_name}' does not exist."
    elif action == "list":
        skills = [p.stem for p in skills_dir.glob("*.py")]
        return f"Loaded custom skills: {', '.join(skills) if skills else 'none'}."
    else:
        return f"Error: Unknown action '{action}'."


# Tools that need special handling (async, threading, side effects)
# are handled directly in the dispatcher below.

TOOL_HANDLERS: dict[str, Callable] = {
    "open_app":          _handle_open_app,
    "web_search":        _handle_web_search,
    "weather_report":    _handle_weather,
    "send_message":      _handle_send_message,
    "reminder":          _handle_reminder,
    "youtube_video":     _handle_youtube,
    "computer_settings": _handle_computer_settings,
    "browser_control":   _handle_browser_control,
    "file_controller":   _handle_file_controller,
    "desktop_control":   _handle_desktop_control,
    "code_helper":       _handle_code_helper,
    "dev_agent":         _handle_dev_agent,
    "computer_control":  _handle_computer_control,
    "game_updater":      _handle_game_updater,
    "flight_finder":     _handle_flight_finder,
    "file_processor":    _handle_file_processor,
    "generate_image":    _handle_image_generator,
    "manage_profile":    _handle_manage_profile,
    "manage_skills":     _handle_manage_skills,
    "skills_list":       _handle_skills_list,
    "skill_view":        _handle_skill_view,
    "design_asset_lookup": _handle_design_asset_lookup,
    "project_health_monitor": _handle_project_health_monitor,
    "get_current_time": _handle_get_current_time,
    "get_active_window": _handle_get_active_window,
    "get_clipboard": _handle_get_clipboard,
    "set_tts_voice": _handle_set_tts_voice,
    "meeting_to_action_pipeline": _handle_meeting_to_action_pipeline,
}

# Run dynamic tools loader initially on import
load_dynamic_tools()

# Default result messages per tool (used when handler returns None/empty)
_DEFAULT_RESULTS: dict[str, Callable[[dict], str]] = {
    "open_app":       lambda a: f"Opened {a.get('app_name')}.",
    "weather_report": lambda _: "Weather delivered.",
    "send_message":   lambda a: f"Message sent to {a.get('receiver')}.",
    "reminder":       lambda _: "Reminder set.",
}



async def execute_tool(
    fc,
    ui,
    speak: Callable[[str], None],
    *,
    on_shutdown: Callable[[], None] | None = None,
    on_reconnect: Callable[[], None] | None = None,
) -> types.FunctionResponse:
    """
    Execute a tool call from Gemini and return the FunctionResponse.

    Handles:
    - save_memory / forget_memory (instant, no executor)
    - screen_process (runs in a daemon thread, non-blocking)
    - shutdown_juninzo (triggers graceful shutdown)
    - All other tools via TOOL_HANDLERS (run in executor)
    """
    name = fc.name
    args = dict(fc.args or {})

    print(f"[JUNINZO] 🔧 {name}  {args}")
    ui.set_state("THINKING")

    # ── save_memory (silent, instant) ─────────────────────────────────────
    if name == "save_memory":
        category = args.get("category", "notes")
        key      = args.get("key", "")
        value    = args.get("value", "")
        if key and value:
            update_memory({category: {key: {"value": value}}})
            print(f"[Memory] 💾 save_memory: {category}/{key} = {value}")
        if not ui.muted:
            ui.set_state("LISTENING")
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": "ok", "silent": True}
        )

    # ── forget_memory ─────────────────────────────────────────────────────
    if name == "forget_memory":
        category = args.get("category", "notes")
        key      = args.get("key", "")
        if key:
            result = forget_memory_fn(key, category)
            print(f"[Memory] 🗑️ forget_memory: {result}")
        else:
            result = "No key specified."
        if not ui.muted:
            ui.set_state("LISTENING")
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": result}
        )

    # ── screen_process (daemon thread — non-blocking) ─────────────────────
    if name == "screen_process":
        threading.Thread(
            target=screen_process,
            kwargs={"parameters": args, "response": None,
                    "player": ui, "session_memory": None},
            daemon=True
        ).start()
        result = "Vision module activated. Stay completely silent — vision module will speak directly."
        if not ui.muted:
            ui.set_state("LISTENING")
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": result}
        )

    # ── shutdown_juninzo ───────────────────────────────────────────────────
    if name == "shutdown_juninzo":
        ui.write_log("SYS: Shutdown requested.")
        speak("Goodbye, sir.")
        if on_shutdown:
            on_shutdown()
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": "Shutting down."}
        )

    # ── Standard tool dispatch via registry ───────────────────────────────
    loop   = asyncio.get_running_loop()
    result = "Done."

    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        result = f"Unknown tool: {name}"
    else:
        try:
            r = await loop.run_in_executor(
                None,
                lambda: handler(
                    args, ui,
                    speak=speak,
                    on_reconnect=on_reconnect,
                    current_file=getattr(ui, 'current_file', None),
                )
            )
            if r:
                result = r
            elif name in _DEFAULT_RESULTS:
                result = _DEFAULT_RESULTS[name](args)
        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            traceback.print_exc()
            short = str(e)[:120]
            ui.write_log(f"ERR: {name} — {short}")
            speak(f"Sir, {name} encountered an error. {short}")

    if not ui.muted:
        ui.set_state("LISTENING")

    print(f"[JUNINZO] 📤 {name} → {str(result)[:80]}")
    return types.FunctionResponse(
        id=fc.id, name=name,
        response={"result": result}
    )

TOOL_DECLARATIONS.extend([
    {
        "name": "design_asset_lookup",
        "description": (
    "Searches and retrieves design assets (icons, logos, color palettes, etc.) "
    "from the user's design library. Use this for voice-controlled asset lookup. "
    "Always call this tool when the user asks to find, search, or retrieve design assets."
),
"parameters": {
    "type": "OBJECT",
    "properties": {
        "query": {
            "type": "STRING",
            "description": "Search query for design assets (e.g. 'blue logo', 'minimalist icon')"
        },
        "asset_type": {
            "type": "STRING", 
            "description": "Type of asset to search: icons, logos, palettes, templates, components, or all (default: all)"
        },
        "limit": {
            "type": "INTEGER",
            "description": "Maximum number of results to return (default: 5)"
        },
        "action": {
            "type": "STRING",
            "description": "What to do with results: search (default), get_details, apply_to_project"
        }
    },
    "required": ["query"]
}
    },

    {
"name": "project_health_monitor",
"description": (
    "Monitors the health of software projects including build status, test results, "
    "dependencies, code quality, and security. Use this to check on project health "
    "for Kharcha, EduCard, or any development project."
),
"parameters": {
    "type": "OBJECT",
    "properties": {
        "project_path": {
            "type": "STRING",
            "description": "Path to the project directory (defaults to current directory)"
        },
        "project_type": {
            "type": "STRING",
            "description": "Type of project: android, react, node, python, kotlin, flutter, or auto (default: auto)"
        },
        "metrics": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "Which metrics to check: build, tests, deps, coverage, lint, security (default: ['build', 'tests', 'deps'])"
        },
        "action": {
            "type": "STRING",
            "description": "What to do: scan (default), report, fix_suggestions"
        }
    },
    "required": []
}
    },

    {
"name": "meeting_to_action_pipeline",
"description": (
    "Processes meeting notes to extract action items, decisions, and key points. "
    "Can set reminders or save results for follow-up. Use this after meetings "
    "to automatically create actionable items from discussion notes."
),
"parameters": {
    "type": "OBJECT",
    "properties": {
        "text": {
            "type": "STRING",
            "description": "Meeting notes text (optional if file_path provided)"
        },
        "file_path": {
            "type": "STRING",
            "description": "Path to meeting notes file (optional if text provided)"
        },
        "action": {
                    "type": "STRING",
                    "description": "What to do with results: extract (default), remind, save"
                },
                "reminder_time": {
                    "type": "STRING",
                    "description": "How long from now to set reminders (e.g., \"1h\", \"30m\", \"2d\") - default: \"1h\""
                },
                "save_path": {
                    "type": "STRING",
                    "description": "Path to save results (if action is 'save')"
                },
                "include_key_points": {
                    "type": "BOOLEAN",
                    "description": "Whether to extract key points (default: true)"
                }
            },
            "required": []
        }
    },

    {
        "name": "get_current_time",
        "description": "Returns the current local time in HH:MM format (24-hour).",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "get_active_window",
        "description": "Returns the title of the currently active (foreground) window.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "get_clipboard",
        "description": "Returns the current content of the clipboard.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "set_tts_voice",
        "description": "Sets the preferred TTS voice for Juninzo (stored in memory).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "voice_name": {
                    "type": "STRING",
                    "description": "Name of the voice to use (e.g., 'en-US-AriaNeural', 'en-GB-SoniaNeural')"
                }
            },
            "required": ["voice_name"]
        }
    }
])
