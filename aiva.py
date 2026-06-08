import asyncio
import datetime
import threading
import json
import re
import sys, os
import traceback
from pathlib import Path

import pyaudio
from google import genai
from google.genai import types
import time 
from media.image_viewer import AivaImageViewer
from media.audio_player import AivaAudioPlayer
from media.media_controller import MediaController
from media.video_player import AivaVideoPlayer
from ui import AivaUI, AivaTerminal
import pickle
import numpy as np
import cv2
import insightface
from typing import Optional, Dict, Any, List
from memory.memory_manager import load_memory, update_memory, format_memory_for_prompt
from datetime import datetime
from agent.task_queue import get_queue

from actions.flight_finder import flight_finder
from actions.open_app         import open_app
from actions.weather_report   import weather_action
from actions.send_message     import send_message
from actions.media_control         import media_control
from actions.computer_settings import computer_settings
from actions.screen_processor import screen_process
from actions.youtube_video    import youtube_video
from actions.cmd_control      import cmd_control
from actions.desktop          import desktop_control
from actions.browser_control  import browser_control
from actions.file_controller  import file_controller
from actions.code_helper      import code_helper
from actions.dev_agent        import dev_agent
from actions.web_search       import web_search as web_search_action
from actions.get_user_info import get_user_info
import threading
from pystray import Icon, MenuItem, Menu
from PIL import Image, ImageDraw
from fastapi import WebSocket
import base64

def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent

BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"
LIVE_MODEL          = "models/gemini-2.5-flash-native-audio-preview-12-2025"
FORMAT              = pyaudio.paInt16
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024

pya = pyaudio.PyAudio()

_memory_turn_lock     = threading.Lock()
_MEMORY_EVERY_N_TURNS = 10
_last_user_input = ""
_last_aira_response = ""
_last_memory_input    = ""
_memory_buffer = []


def _get_api_key() -> str:
    with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]
    
    with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]

def _load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "You are AIVA, Tony Stark's AI assistant. "
            "Be concise, direct, and always use the provided tools to complete tasks. "
            "Never simulate or guess results — always call the appropriate tool."
        )



def _update_memory_async(user_text: str, aira_text: str) -> None:
    """
    Multilingual memory updater.
    Model  : gemini-2.5-flash-lite (lowest cost)
    Stage 1: Quick YES/NO check  → ~5 tokens output
    Stage 2: Full extraction     → only if Stage 1 says YES
    Result : ~80% fewer API calls vs original
    """
    global _last_memory_input

    with _memory_turn_lock:
        text = user_text.strip()
        ai_text = aira_text.strip()
        if text == _last_memory_input:
            return
        if len(text) < 5:
            return
        
        _last_memory_input = text
        _memory_buffer.append(f"USER: {text}")
        _memory_buffer.append(f"AI: {ai_text}")

    if len(_memory_buffer) % _MEMORY_EVERY_N_TURNS != 0:
        return
    
    conversation = "\n".join(_memory_buffer)
    try:
        from client.client import AIClient
        #genai.configure(api_key=_get_api_key()) 
        model = AIClient()

        check = model.generate_content(
            f"Does this conversation contain personal facts about the user"
            f"(name, age, city, job, hobby, relationship, birthday, preference, notes, rules)? "
            f"Reply only YES or NO.\n\nConversation:\n{conversation}"
        )
        if "YES" not in check.text.upper():
            print(f"This conversation does not contain any personal facts.")
            return

        raw = model.generate_content(
            f"Extract personal facts from this conversation. Any language.\n"
            f"Return ONLY valid JSON or {{}} if nothing found.\n"
            f"Extract: name, age, birthday, city, notes, rules, hobbies, preferences, relationships, language.\n"
            f"Skip: weather, reminders, search results, commands.\n\n"
            f"Format:\n"
            f'{{"user_personal_details":{{"fullname":{{"value":"..."}}}}}}, '
            f'"preferences":{{"hobby":{{"value":"..."}}}}, '
            f'"notes":{{"job":{{"value":"..."}}}}}}\n'
            f'"rules":{{"name":{{"value":"..."}}}}}}\n'
            f"Be careful while extracting name and relationships\n\n"
            f"Message: {conversation}\n\nJSON:"
        ).text.strip()

        raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
        _memory_buffer.clear()
        if not raw or raw == "{}":
            return

        data = json.loads(raw)
        if data:
            update_memory(data)
            print(f"[Memory] ✅ Updated: {list(data.keys())}")

    except json.JSONDecodeError:
        pass
    except Exception as e:
        if "429" not in str(e):
            print(f"[Memory] ⚠️ {e}")


TOOL_DECLARATIONS = [
    {
        "name": "open_app",
        "description": (
            "Opens any application on the Windows computer. "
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
        "description": "Gets real-time weather information for a city.",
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
        "description": "Sends a text message via Email, WhatsApp, Telegram, or other messaging platform.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "receiver":     {"type": "STRING", "description": "Recipient contact name or email address"},
                "message_text": {"type": "STRING", "description": "The message to send"},
                "platform":     {"type": "STRING", "description": "Platform: WhatsApp, Telegram, etc."},
                "subject":     {"type": "STRING", "description": "The subject of the message only if it is email message."}
            },
            "required": ["receiver", "message_text", "platform", "subject"]
        }
    },
    {
        "name": "reminder",
        "description": "Sets a timed reminder using Windows Task Scheduler.",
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
    # {
    # "name": "youtube_video",
    # "description": (
    #     "Controls YouTube. Use for: playing videos, summarizing a video's content, "
    #     "getting video info, or showing trending videos."
    # ),
    # "parameters": {
    #     "type": "OBJECT",
    #     "properties": {
    #         "action": {
    #             "type": "STRING",
    #             "description": "play | summarize | get_info | trending (default: play)"
    #         },
    #         "query":  {"type": "STRING", "description": "Search query for play action"},
    #         "save":   {"type": "BOOLEAN", "description": "Save summary to Notepad (summarize only)"},
    #         "region": {"type": "STRING", "description": "Country code for trending e.g. TR, US"},
    #         "url":    {"type": "STRING", "description": "Video URL for get_info action"},
    #     },
    #     "required": []
    # }
    # },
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
                "angle": {
                    "type": "STRING",
                    "description": "'screen' to capture display, 'camera' for webcam. Default: 'screen'"
                },
                "text": {
                    "type": "STRING",
                    "description": "The question or instruction about the captured image"
                }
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
            "ALSO use for repeated actions: 'refresh 10 times', 'reload page 5 times' → action: reload_n, value: 10. "
            "Use for ANY single computer control command — even if repeated N times. "
            "NEVER route simple computer commands to agent_task."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "The action to perform (if known). For repeated reload: 'reload_n'"},
                "description": {"type": "STRING", "description": "Natural language description of what to do"},
                "value":       {"type": "STRING", "description": "Optional value: volume level, text to type, number of times, etc."}
            },
            "required": []
        }
    },
    {
        "name": "browser_control",
        "description": (
            "Controls the web browser. Use for: opening websites, searching the web, "
            "clicking elements, filling forms, scrolling, finding cheapest products, "
            "booking flights, any web-based task."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "go_to | search | click | type | scroll | fill_form | smart_click | smart_type | get_text | press | close"},
                "url":         {"type": "STRING", "description": "URL for go_to action"},
                "query":       {"type": "STRING", "description": "Search query for search action"},
                "selector":    {"type": "STRING", "description": "CSS selector for click/type"},
                "text":        {"type": "STRING", "description": "Text to click or type"},
                "description": {"type": "STRING", "description": "Element description for smart_click/smart_type"},
                "direction":   {"type": "STRING", "description": "up or down for scroll"},
                "key":         {"type": "STRING", "description": "Key name for press action"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "media_control",
        "description": (
            "Controls multimedia content including images, audio, and videos. "
            "Use this tool when the user wants to open, view, play, pause, stop, "
            "close, or otherwise interact with media files. "
            "The media source can be either a local file on the device or a remote "
            "resource accessible through a direct HTTP/HTTPS URL."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "type": {
                    "type": "STRING",
                    "description": (
                        "Type of media to control. "
                        "Supported values: image, audio, video."
                    )
                },
                "action": {
                    "type": "STRING",
                    "description": (
                        "Action to perform on the media. "
                        "Supported values: open, play, pause, stop, close."
                    )
                },
                "path": {
                    "type": "STRING",
                    "description": (
                        "Location of the media resource. "
                        "Can be a local file path "
                        "(e.g., 'C:/Users/Ibrahim/Music/song.mp3' or "
                        "'D:/Videos/movie.mp4') "
                        "or a direct online URL "
                        "(e.g., 'https://example.com/song.mp3' or "
                        "'https://example.com/movie.mp4')."
                    )
                }
            },
            "required": ["type", "action", "path"]
        }
    },
    {
        "name": "file_controller",
        "description": (
            "Manages files and folders. Use for: listing files, creating/deleting/moving/copying "
            "files, reading file contents, finding files by name or extension, checking disk usage, "
            "organizing the desktop, getting file info."
        ),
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
        "name": "cmd_control",
        "description": (
            "Runs CMD/terminal commands by understanding natural language. "
            "Use when user wants to: find large files, check disk space, list processes, "
            "get system info, navigate folders, check network, find files by name, "
            "or do ANYTHING in the command line they don't know how to do themselves."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "task":    {"type": "STRING", "description": "Natural language description of what to do. Example: 'find the 10 largest files on C drive'"},
                "visible": {"type": "BOOLEAN", "description": "Open visible CMD window so user can see. Default: true"},
                "command": {"type": "STRING", "description": "Optional: exact command if already known"},
                "cwd": {"type": "STRING", "description": "Working directory for the command, e.g. 'D:/Projects/' or 'C:/Users/Username/Desktop'"},
            },
            "required": ["task"]
        }
    },
    {
        "name": "desktop_control",
        "description": (
            "Controls the desktop. Use for: changing wallpaper, organizing desktop files, "
            "cleaning the desktop, listing desktop contents, or ANY other desktop-related task "
            "the user describes in natural language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "wallpaper | wallpaper_url | organize | clean | list | stats | task"},
                "path":   {"type": "STRING", "description": "Image path for wallpaper"},
                "url":    {"type": "STRING", "description": "Image URL for wallpaper_url"},
                "mode":   {"type": "STRING", "description": "by_type or by_date for organize"},
                "task":   {"type": "STRING", "description": "Natural language description of any desktop task"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "code_helper",
        "description": (
            "Writes, edits, explains, runs, or self-builds code files. "
            "Use for ANY coding request: writing a script, fixing a file, "
            "editing existing code, running a file, or building and testing automatically."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "write | edit | explain | run | build | auto (default: auto)"},
                "description": {"type": "STRING", "description": "What the code should do, or what change to make"},
                "language":    {"type": "STRING", "description": "Programming language (default: python)"},
                "output_path": {"type": "STRING", "description": "Where to save the file (full path or filename)"},
                "file_path":   {"type": "STRING", "description": "Path to existing file for edit / explain / run / build"},
                "code":        {"type": "STRING", "description": "Raw code string for explain"},
                "args":        {"type": "STRING", "description": "CLI arguments for run/build"},
                "timeout":     {"type": "INTEGER", "description": "Execution timeout in seconds (default: 30)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "dev_agent",
        "description": (
            "Builds complete multi-file projects from scratch. "
            "Plans structure, writes all files, installs dependencies, "
            "opens VSCode, runs the project, and fixes errors automatically. "
            "Use for any project larger than a single script."
        ),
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
        "name": "agent_task",
        "description": (
            "Executes complex multi-step tasks that require MULTIPLE DIFFERENT tools. "
            "Always respond to the user in the language they spoke. "
            "Examples: 'research X and save to file', 'find files and organize them', "
            "'fill a form on a website', 'write and test code'. "
            "DO NOT use for simple computer commands like volume, refresh, close, scroll, "
            "minimize, screenshot, restart, shutdown — use computer_settings for those. "
            "DO NOT use if the task can be done with a single tool call."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "goal": {
                    "type": "STRING",
                    "description": "Complete description of what needs to be accomplished"
                },
                "priority": {
                    "type": "STRING",
                    "description": "low | normal | high (default: normal)"
                }
            },
            "required": ["goal"]
        }
    },
    {
        "name": "flight_finder",
        "description": (
            "Searches for flights on Google Flights and speaks the best options. "
            "Use when user asks about flights, plane tickets, uçuş, bilet, etc."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "origin":       {"type": "STRING",  "description": "Departure city or airport code"},
                "destination":  {"type": "STRING",  "description": "Arrival city or airport code"},
                "date":         {"type": "STRING",  "description": "Departure date (any format)"},
                "return_date":  {"type": "STRING",  "description": "Return date for round trips"},
                "passengers":   {"type": "INTEGER", "description": "Number of passengers (default: 1)"},
                "cabin":        {"type": "STRING",  "description": "economy | premium | business | first"},
                "save":         {"type": "BOOLEAN", "description": "Save results to Notepad"},
            },
            "required": ["origin", "destination", "date"]
        }
    },
    {
        "name": "register_new_user",
        "description": "Register new user for recognition in the future.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "id": {"type": "STRING", "description": "User generated id"},
                "name": {"type": "STRING", "description": "User full name"}
            },
            "required": ["id", "name"]
        }
    },
    {
        "name": "get_user_info",
        "description": "Retrieve user information stored using the id or name provide or known.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "type": {"type": "STRING", "description": "all | one"},
                "id": {"type": "STRING", "description": "User id"},
            },
            "required": ["type", "id"]
        }
    },
]

class AivaLive:
    capture_new_face = False
    new_face_id = None
    capture_count = 0
    capture_limit = 10
    list_of_updated_faces = []
    reminders = []
    websocket: WebSocket | None = None
    device = "MOBILE"
    def __init__(self, ui: AivaUI | None):
        self.ui             = ui
        self.terminal       = None
        self.session        = None
        self.start_audio_listener = False
        self.audio_in_queue = None
        self.out_queue      = None
        self._loop          = None
        self.connection_status = "Connecting..."
        self._face_task: Optional[asyncio.Task] = None
        self._restart_frs = False
        self.config_file = "config/config.json"
        self.config = {}
        self._insightface_app = None
        self.device_camera = "PC"
        self.camera_feeds = "PC"
        self.faces: List[str] = []
        self.known_faces: List[Dict[str, str]] = []
        self.recognized_ids = []
        self.new_face_id = None
        self._load_config()
        self.face_dataset_dir = self.config["paths"]["face_dataset"]
        self.embeddings_file = self.config["paths"]["models"]["t_model"]
        self.known_faces_file = self.config["paths"]["user_info"]
        aira_image_viewer = AivaImageViewer(self.ui.root)
        aira_audio_player = AivaAudioPlayer()
        aira_video_player = AivaVideoPlayer()
        self.media = MediaController(aira_image_viewer, aira_audio_player, aira_video_player)

        # self.aira_image_viewer.win.withdraw()
    def _load_config(self):
        try:
            path = f"{self.config_file}"
            if os.path.exists(path):
                print("GETTING FILE")
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    # Basic merge
                    self.config.update(data)
        except Exception as e:
            print("error", f"Failed to load configuration: {e}")
    
    def speak(self, text: str):
        """Thread-safe speak — any thread can call this."""
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
         )
    
    def _build_config(self) -> types.LiveConnectConfig:
        from datetime import datetime 

        memory  = load_memory()
        mem_str = format_memory_for_prompt(memory)

        sys_prompt = _load_system_prompt()

        now      = datetime.now()
        time_str = now.strftime("%A, %B %d, %Y — %I:%M %p")
        time_ctx = (
            f"[CURRENT DATE & TIME]\n"
            f"Right now it is: {time_str}\n"
            f"Use this to calculate exact times for reminders. "
            f"If user says 'in 2 minutes', add 2 minutes to this time.\n\n"
        )

        if mem_str:
            sys_prompt = time_ctx + mem_str + "\n\n" + sys_prompt
        else:
            sys_prompt = time_ctx + sys_prompt

        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction=sys_prompt,
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            session_resumption=types.SessionResumptionConfig(),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Kore" 
                    )
                )
            ),
        )

    def reminder(self, parameters: dict) -> str:
            """
            Sets a timed reminder using Windows Task Scheduler.

            parameters:
                - date    (str) YYYY-MM-DD
                - time    (str) HH:MM
                - message (str)

            Returns a result string — Live API voices it automatically.
            No edge_speak needed.
            """

            date_str = parameters.get("date")
            time_str = parameters.get("time")
            message  = parameters.get("message", "Reminder")

            if not date_str or not time_str:
                return "I need both a date and a time to set a reminder."

            try:
                target_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")

                if target_dt <= datetime.now():
                    return "That time is already in the past."
                
                self.reminders.append({
                    "time": target_dt,
                    "message": message
                })
                return f"Reminder set for {date_str} at {time_str}."
            except:
                return ""

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        name = fc.name
        args = dict(fc.args or {})

        print(f"[AIVA] 🔧 TOOL: {name}  ARGS: {args}")

        loop   = asyncio.get_event_loop()
        result = "Done."

        try:
            if name == "open_app":
                r = await loop.run_in_executor(
                    None, lambda: open_app(parameters=args, response=None, player=self.ui)
                )
                result = r or f"Opened {args.get('app_name')} successfully."

            elif name == "weather_report":
                r = await loop.run_in_executor(
                    None, lambda: weather_action(parameters=args, player=self.ui)
                )
                result = r or f"Weather report for {args.get('city')} delivered."
            elif name == "media_control":
                r = await loop.run_in_executor(
                    None, lambda: media_control(parameters=args, media=self.media)
                )
                result = r or f"Weather report for {args.get('city')} delivered."
            
            elif name == "register_new_user":
                print("REGISTERING NEW USER")
                self.new_face_id = args.get('id', "")
                name = args.get('name', "")
                _, known = await self._load_face_db()
                userInfo = {
                    "id": self.new_face_id,
                    "name": name,
                    "role": "user" if len(known) > 1 else "admin"
                }
                known[self.new_face_id] = userInfo
                async with aiofiles.open(self.known_faces_file, "w", encoding="utf-8") as f: # type: ignore
                    await f.write(json.dumps(known, indent=4, ensure_ascii=False))
                self.capture_new_face = True
                result = f"REGISTERING NEW USER..."
            
            elif name == "get_user_info":
                r = await loop.run_in_executor(
                    None, lambda: get_user_info(parameters=args)
                )
                result = r or "User info retreived."

            elif name == "browser_control":
                r = await loop.run_in_executor(
                    None, lambda: browser_control(parameters=args, player=self.ui)
                )
                result = r or "Browser action completed."

            elif name == "file_controller":
                r = await loop.run_in_executor(
                    None, lambda: file_controller(parameters=args, player=self.ui)
                )
                result = r or "File operation completed."

            elif name == "send_message":
                r = await loop.run_in_executor(
                    None, lambda: send_message(
                        parameters=args, response=None,
                        player=self.ui, session_memory=None
                    )
                )
                result = r or f"Message sent to {args.get('receiver')}."

            elif name == "reminder":
                r = await loop.run_in_executor(
                    None, lambda: self.reminder(parameters=args)
                )
                result = r or f"Reminder set for {args.get('date')} at {args.get('time')}."

            # elif name == "youtube_video":
            #     r = await loop.run_in_executor(
            #         None, lambda: youtube_video(parameters=args, response=None, player=self.ui)
            #     )
            #     result = r or "Done."

            elif name == "screen_process":
                threading.Thread(
                    target=screen_process,
                    kwargs={"parameters": args, "response": None,
                            "AIVA": self,
                            "player": self.ui, "session_memory": None, "terminal": self.terminal},
                    daemon=True
                ).start()
                result = (
                    "Vision module activated. "
                    "Stay completely silent — vision module will speak directly."
                )

            elif name == "computer_settings":
                r = await loop.run_in_executor(
                    None, lambda: computer_settings(
                        parameters=args, response=None, player=self.ui
                    )
                )
                result = r or "Done."

            elif name == "cmd_control":
                r = await loop.run_in_executor(
                    None, lambda: cmd_control(parameters=args, player=self.ui)
                )
                result = r or "Command executed."

            elif name == "desktop_control":
                r = await loop.run_in_executor(
                    None, lambda: desktop_control(parameters=args, player=self.ui)
                )
                result = r or "Desktop action completed."
            elif name == "code_helper":
                r = await loop.run_in_executor(
                    None, lambda: code_helper(
                        parameters=args,
                        player=self.ui,
                        speak=self.speak 
                    )
                )
                result = r or "Done."

            elif name == "dev_agent":
                r = await loop.run_in_executor(
                    None, lambda: dev_agent(
                        parameters=args,
                        player=self.ui,
                        speak=self.speak
                    )
                )
                result = r or "Done."
            elif name == "agent_task":
                goal         = args.get("goal", "")
                priority_str = args.get("priority", "normal").lower()

                from agent.task_queue import get_queue, TaskPriority
                priority_map = {
                    "low":    TaskPriority.LOW,
                    "normal": TaskPriority.NORMAL,
                    "high":   TaskPriority.HIGH,
                }
                priority = priority_map.get(priority_str, TaskPriority.NORMAL)

                queue   = get_queue()
                task_id = queue.submit(
                    goal=goal,
                    priority=priority,
                    speak=self.speak,
                    media=self.media
                )
                result = f"Task started (ID: {task_id}). I'll update you as I make progress, sir."

            elif name == "web_search":
                r = await loop.run_in_executor(
                    None, lambda: web_search_action(parameters=args, player=self.ui)
                    )
                result = r or "Search completed."
            
            elif name == "flight_finder":
                r = await loop.run_in_executor(
                    None, lambda: flight_finder(parameters=args, player=self.ui)
                )
                result = r or "Done."

            else:
                result = f"Unknown tool: {name}"
            
        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            traceback.print_exc()

        print(f"[AIVA] 📤 {name} → {result[:80]}")
        if self.terminal is not None:
            self.terminal.write(f"AIVA: {result}\n")
        return types.FunctionResponse(
            id=fc.id,
            name=name,
            response={"result": result}
        )

    async def _execute_tool_manager(self, tool_call: types.LiveServerToolCall):
        fn_responses = []
        if tool_call is not None and tool_call.function_calls is not None:
            for fc in tool_call.function_calls:
                print(f"[AIVA] 📞 Tool call: {fc.name}")
                fr = await self._execute_tool(fc)
                fn_responses.append(fr)
            await self.session.send_tool_response(
                function_responses=fn_responses
            )

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            # if msg:
            #     print("++++++ GOT MSG")
            await self.session.send_realtime_input(media=msg)

    async def _listen_audio(self):
        print("[AIVA] 🎤 Mic started")
        self.device = "PC"
        stream = await asyncio.to_thread(
            pya.open,
            format=FORMAT,
            channels=CHANNELS,
            rate=SEND_SAMPLE_RATE,
            input=True,
            frames_per_buffer=CHUNK_SIZE,
        )
        try:
            while True:
                data = await asyncio.to_thread(
                    stream.read, CHUNK_SIZE, exception_on_overflow=False
                )
                await self.out_queue.put({"data": data, "mime_type": "audio/pcm"})
        except Exception as e:
            print(f"[AIVA] ❌ Mic error: {e}")
            raise
        finally:
            stream.close()

    async def _receive_audio(self):
        global _last_user_input
        global _last_aira_response
        print("[AIVA] 👂 Recv started")
        out_buf = []
        in_buf  = []
        full_in  = ""
        full_out = ""
        isRepeating = False
        try:
            while True:
                turn = self.session.receive()
                async for response in turn:
                    # print("##### ## ### TURN OF DATA")
                    if response.data:
                        
                        self.audio_in_queue.put_nowait(response.data) # type: ignore

                    if response.server_content:
                        sc = response.server_content

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = sc.input_transcription.text.strip()
                            if txt:
                                in_buf.append(txt)

                        if sc.output_transcription and sc.output_transcription.text:
                            txt = sc.output_transcription.text.strip()
                            if txt:
                                out_buf.append(txt)

                        if sc.turn_complete:
                            
                            if in_buf:
                                full_in = " ".join(in_buf).strip()
                                if full_in:
                                    self.ui.write_log(f"You: {full_in}")
                                    if self.terminal is not None:
                                        self.terminal.write(f"You: {full_in}")

                            in_buf = []

                            if out_buf:
                                full_out = " ".join(out_buf).strip()
                                if full_out:
                                    self.ui.write_log(f"AIVA: {full_out}")
                                    if self.terminal is not None:
                                        self.terminal.write(f"AIVA: {full_out}")
                                    if self.websocket is not None and self.device == "MOBILE":
                                        print("SENDING TEXT : MOBILE")
                                        await self.websocket.send_json({"type": "text", "text": full_out, "from": "AIVA"})

                            out_buf = []

                            #if full_in:# and len(full_in) > 5:
                            if full_in == "":
                                full_in = _last_user_input
                            threading.Thread(
                                target=_update_memory_async,
                                args=(full_in, full_out),
                                daemon=True
                            ).start()
                    if _last_aira_response != full_out: # type: ignore
                            _last_aira_response = full_out # type: ignore
                    
                    if response.tool_call:
                        asyncio.create_task(self._execute_tool_manager(response.tool_call))
                        # fn_responses = []
                        # for fc in response.tool_call.function_calls:
                        #     print(f"[AIVA] 📞 Tool call: {fc.name}")
                        #     fr = await self._execute_tool(fc)
                        #     fn_responses.append(fr)
                        # await self.session.send_tool_response(
                        #     function_responses=fn_responses
                        # )

        except Exception as e:
            print(f"[AIVA] ❌ Recv error: {e}")
            traceback.print_exc()
            raise

    async def _play_audio(self):
        print("[AIVA] 🔊 Play started")
        stream = await asyncio.to_thread(
            pya.open,
            format=FORMAT,
            channels=CHANNELS,
            rate=RECEIVE_SAMPLE_RATE,
            output=True,
        )
        try:
            while True:
                chunk = await self.audio_in_queue.get()
                # print("SENDING TO CHUNK")
                if self.websocket is not None and self.device == "MOBILE":
                    # self.websocket.send_bytes(chunk)
                    # print("SENDING TO MOBILE")
                    data = base64.b64encode(chunk).decode("utf-8")
                    raw = {
                        "type": "audio",
                        "data": data,
                        "final": self.audio_in_queue.empty()
                    }
                    await self.websocket.send_json(raw)
                    # await asyncio.to_thread(self.websocket.send_json, raw)
                else:
                    await asyncio.to_thread(stream.write, chunk)
        except Exception as e:
            print(f"[AIVA] ❌ Play error: {e}")
            raise
        finally:
            stream.close()

    def _ensure_insightface(self):
        """Create and cache insightface app (synchronous call)."""
        if self._insightface_app is None:
            # create on demand; heavy operation
            # model_path = f"{self.get_root_path()}\\model"

            app = insightface.app.FaceAnalysis(name="buffalo_l")
            # if you want GPU change ctx_id; default 0 might be GPU; adjust as necessary
            app.prepare(ctx_id=0, det_size=(640, 640))
            self._insightface_app = app
        return self._insightface_app

    async def register_faces(self):
        """
        Blocking operations run in a thread. Registers faces from dataset dir and write embeddings.
        """
        # def _sync_register():
        try:
            app = self._ensure_insightface()
            face_db = {}

            if not os.path.isdir(self.face_dataset_dir):
                raise FileNotFoundError(f"Faces dataset directory missing: {self.face_dataset_dir}")

            for person_id in os.listdir(self.face_dataset_dir):
                person_path = os.path.join(self.face_dataset_dir, person_id)
                if not os.path.isdir(person_path):
                    continue
                embeddings = []
                for img_name in os.listdir(person_path):
                    img_path = os.path.join(person_path, img_name)
                    img = cv2.imread(img_path)
                    if img is None:
                        print(f"Skipping invalid image: {img_path}")
                        continue
                    faces = app.get(img)
                    if not faces:
                        print(f"No face detected in {img_path}")
                        continue
                    emb = faces[0].embedding
                    embeddings.append(emb)
                if embeddings:
                    face_db[person_id] = np.mean(embeddings, axis=0)
                    print(f"Registered {person_id}")
            with open(self.embeddings_file, "wb") as f:
                pickle.dump(face_db, f)
            result = "Face registration successful, Face db updated"
            
            asyncio.run(self.send_text(f"{result}")) 
        # await asyncio.to_thread(_sync_register)
        except Exception as e:
            result = f"Failed to add new user face to dataset. Reason: {e}"
            asyncio.run(self.send_text(f"{result}"))

    async def _load_face_db(self):
        def _sync_load():
            path = f"{self.embeddings_file}"
            if not os.path.exists(path):
                print("FILES DOES NOT EXIST!")
                return {}, {}
            with open(path, "rb") as f:
                db = pickle.load(f)
            try:
                path = f"{self.known_faces_file}"
                with open(path, "r", encoding="utf-8") as f:
                    known = json.load(f)
            except Exception:
                known = {}
            return db, known
        db, known = await asyncio.to_thread(_sync_load)
        return db, known

    @staticmethod
    def _recognize(embedding: np.ndarray, db: Dict[str, np.ndarray], threshold: float = 16.50):
        best_score = float("inf")
        best_name = "unknown"
        for name, db_emb in db.items():
            dist = np.linalg.norm(embedding - db_emb)
            if dist < best_score:
                best_score = dist
                best_name = name
        if best_score > threshold:
            return "unknown", best_score
        return best_name, best_score

    async def start_face_recognition(self, run_in_background: bool = True):
        """
        Kick off the face recognition loop. The heavy per-frame processing runs in threads.
        If run_in_background=True, we create a background task.
        """
        await asyncio.sleep(2.0)
        if self._face_task and not self._face_task.done():
            print("FACE RECOGNITION SYSTEM ALREADY RUNNING.")
            # self._face_task.cancel()
            return self._face_task 
        print("FACE RECOGNITION SYSTEM STARTED.")
        
        async def _loop():
            print("1")
            app = await asyncio.to_thread(self._ensure_insightface)
            print("2")
            try:
                db, known = await self._load_face_db()
                cap = cv2.VideoCapture(0)
                frame = None
                while self.face_recognition_running:
                    if self.device_camera == "PC":
                        ret, frame = await asyncio.to_thread(cap.read)
                        # f = await asyncio.to_thread(cv2.imread, "")
                        if not ret:
                            await asyncio.sleep(0.1)
                            continue
                    else:
                        if self.camera_feeds is None:
                            continue
                        nparr = np.frombuffer(self.camera_feeds, np.uint8) # type: ignore

                        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                    # detect faces in thread
                    if frame is None:
                        print("FRAME IS NONE!!!")
                        continue
                    faces = await asyncio.to_thread(app.get, frame)
                    recognized_dict = {}
                    
                    for face in faces:
                        try:
                            # x1, y1, x2, y2 = face.bbox.astype(int)
                            name, score = await asyncio.to_thread(self._recognize, face.embedding, db)
                            recognized_dict[name] = name
                            if self.capture_new_face:
                                self.capture_count += 1
                                await asyncio.to_thread(cv2.imwrite, f"{self.face_dataset_dir}/{self.new_face_id}/{self.capture_count}.jpg", frame)
                                if self.capture_count == self.capture_limit:
                                    self.capture_new_face = False
                                    self.new_face_id = None
                                    self.capture_count = 0
                                    asyncio.create_task(self.register_faces())
                            # draw on frame in the thread to avoid mixing GUI operations
                            # await asyncio.to_thread(cv2.rectangle, frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                            # await asyncio.to_thread(cv2.putText, frame, f"{known.get(name, name)} ({score:.2f})",
                            #                         (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
                        except Exception as e:
                            print(f"face loop element error: {e}")
                    recognized_faces = list(recognized_dict.values())
                    # Every N frames or when changed, update messages
                    if self.faces != recognized_faces:
                        self.faces = recognized_faces
                        self.known_faces = [
                            {
                                "id": fid,
                                "name": known[fid]["name"] if fid in known and isinstance(known[fid], dict) else fid,
                                "role": known[fid].get("role", "unknown") if fid in known and isinstance(known[fid], dict) else "unknown"
                            }
                            for fid in recognized_faces
                        ]
                        # remove previous face update messages
                        # print(f"[{self.device_camera.upper()}]: {recognized_faces}")
                        # await self.forget_last_by_pattern("<face_update>")
                        # await self.add_message("user", f"<face_update>\nRecognized Faces: {self.recognizedNames}\n</face_update>")
                    # show frame (if you want)
                    # await asyncio.to_thread(cv2.imshow, "ArcFace Real-Time Recognition", frame)
                    # break on 'q' pressed - run in thread since waitKey blocks
                    try:
                        k = cv2.waitKey(1)
                        if k & 0xFF == ord('q'):
                            break
                    except Exception:
                        pass
                    await asyncio.sleep(0.01)
                cap.release()
                cv2.destroyAllWindows()
            except asyncio.CancelledError:
                print("Face recognition task cancelled.")
            except Exception as e:
                print("Face recognition failed: %s", e)
        self.face_recognition_running = True
        if run_in_background:
            self._face_task = asyncio.create_task(_loop())
            return self._face_task
        else:
            return await _loop()

    async def _send_realtime_frs_update(self):
        previous_time = datetime.now().strftime('%H:%M:%S')
        while True:
            await asyncio.sleep(0.7)
            if self._restart_frs:
                print("[AIVA] Restarting FRS")
                asyncio.create_task(self.start_face_recognition())
                self._restart_frs = False
                print("[AIVA] FRS now online")
            self.list_of_updated_faces
            set1 = {d['id'] for d in self.list_of_updated_faces}
            set2 = {d['id'] for d in self.known_faces}
            if set1 != set2:
                self.list_of_updated_faces = self.known_faces
                now = datetime.now().strftime('%H:%M:%S')
                frs_update = f"[FRS MODULE]: Face Recognition Update:\n{self.known_faces}\nprev:{previous_time}\nnow:{now}"
                previous_time = now
                print(frs_update)
                
                await self.send_text(frs_update)

    async def send_text(self, text:str):
        global _last_user_input
        _last_user_input = text.strip()
        if self.session is not None:
            await self.session.send_realtime_input(text=text)
    
    async def main_loop(self):
        while True:
            await asyncio.sleep(1)
            for reminder in self.reminders:
                if datetime.now() >= reminder["time"]:
                    self.speak(f"[REMINDER_MODULE] status: time elapsed - {reminder['message']}\nNotify the user about the reminder with the message provided politely. Make it so like you are reminding the user for something import, be well detailed.")
                    self.reminders.remove(reminder)

    async def run(self):
        client = genai.Client(
            api_key=_get_api_key(),
            http_options={"api_version": "v1beta"}
        )

        while True:
            try:
                print("[AIVA] 🔌 Connecting...")
                self.connection_status = "🔴 Connecting..."
                config = self._build_config()

                async with (
                    client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session        = session
                    self._loop          = asyncio.get_event_loop() 
                    self.audio_in_queue = asyncio.Queue()
                    self.out_queue      = asyncio.Queue(maxsize=10)
                    
                    print("[AIVA] ✅ Connected.")
                    self.connection_status = "🟢 Connected"
                    self.ui.write_log("AIVA online.")
                    
                    if self._face_task and not self._face_task.done():
                        self._face_task.cancel()
                    tg.create_task(self.main_loop())
                    tg.create_task(self._send_realtime())
                    # tg.create_task(self._listen_audio())
                    # if self.start_audio_listener:
                    #     tg.create_task(self._listen_audio())
                    # tg.create_task(self.start_face_recognition())
                    # tg.create_task(self._send_realtime_frs_update())
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())


            except Exception as e:
                print(f"[AIVA] ⚠️Connection error")
                self.connection_status = "🔴 Disconnected"
                traceback.print_exc()

            print("[AIVA] 🔄 Reconnecting in 3s...")
            await asyncio.sleep(3)

def create_image():
    image = Image.open("assets/images/aira_logo.png")
    return image

def main():
    ui = AivaUI("assets/images/aira_logo.png")
    AIVA = AivaLive(ui)
    ui.AIVA = AIVA

    # ui.root.withdraw()
    
    def show_window(icon, item):
        ui.root.after(0, ui.root.deiconify)

    def hide_window(icon, item):
        ui.root.after(0, ui.root.withdraw)

    def quit_app(icon, item):
        icon.stop()
        ui.root.quit()
        os._exit(0)
    
    def open_terminal(icon, item):
        if AIVA.terminal is None:
            def create():
                terminal = AivaTerminal(ui.root, ui.AIVA)
                terminal.win.protocol("WM_DELETE_WINDOW", on_terminal_close)
                AIVA.terminal = terminal
            ui.root.after(0, create)

    # 🟢 TRAY ICON
    def run_tray():
        def get_menu():
            return Menu(
                MenuItem(lambda item: f"Status: {AIVA.connection_status}", None, enabled=False),
                Menu.SEPARATOR,
                MenuItem("Open AIVA", show_window),
                MenuItem("Hide AIVA", hide_window),
                MenuItem("Terminal", open_terminal),
                MenuItem("Exit", quit_app),
            )

        icon = Icon(
            "AIVA",
            create_image(),
            menu=get_menu()
        )

        # auto refresh menu periodically
        def refresh():
            while True:
                icon.title = f"AIVA - {AIVA.connection_status}"
                icon.update_menu()
                time.sleep(1)  # update every 1 second

        threading.Thread(target=refresh, daemon=True).start()
        icon.run()
    
    def on_close():
        ui.root.withdraw()
    
    def on_terminal_close():
        print("CLOSING TERMINAL")
        AIVA.terminal.win.destroy()
        AIVA.terminal = None
    
    
    def runner():
        ui.wait_for_api_key()
        
        try:
            asyncio.run(AIVA.run())
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")

    ui.root.protocol("WM_DELETE_WINDOW", on_close)

    threading.Thread(target=runner, daemon=True).start()
    threading.Thread(target=run_tray, daemon=True).start()
    open_terminal(None, None)
    ui.root.mainloop()

# if __name__ == "__main__":
#     main()