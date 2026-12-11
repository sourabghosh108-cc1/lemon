
"""
NEEDLE VOICE ASSISTANT
Continuous voice conversation + research + maps + translation.

Keep these files beside this file:
    ss.py
    s2.py
    s22.py

Speech:
    Cactus Whistle for STT
    Piper for TTS

Run:
    py needle_voice_assistant.py
"""

import os
import re
import json
import time
import wave
import queue
import threading
from pathlib import Path
from collections import deque

import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import numpy as np
import sounddevice as sd
import soundfile as sf
import needle

from piper import PiperVoice


# ============================================================
# EXISTING NEEDLE ENGINES
# ============================================================

import ss

try:
    import s2
except Exception as error:
    s2 = None
    print("S2 import error:", error)

try:
    import s22
except Exception as error:
    s22 = None
    print("S22 import error:", error)


# ============================================================
# CONFIGURATION
# ============================================================

APP_NAME = "NEEDLE VOICE"

MIC_DEVICE = 1
SAMPLE_RATE = 16000
CHANNELS = 1

VAD_THRESHOLD = 0.012
SILENCE_SECONDS = 1.2
MIN_AUDIO_SECONDS = 0.4

VOICE_MODEL = "en_US-lessac-medium.onnx"

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "voice_assistant_output"
OUTPUT_DIR.mkdir(exist_ok=True)

LANGUAGES = {
    "Auto Detect": None,
    "English": "en",
    "Hindi": "hi",
    "Bengali": "bn",
    "Spanish": "es",
    "French": "fr",
    "German": "de",
    "Japanese": "ja",
    "Chinese": "zh",
}


# ============================================================
# INITIALIZE MAPS AND TRANSLATION AGENT
# ============================================================

MAP_AGENT = None
MAP_AGENT_ERROR = None

try:
    if s22 is not None and getattr(s22, "NEEDLE_AVAILABLE", False):
        s22.initialize_needle()
        MAP_AGENT = getattr(s22, "needle_agent", None)

    if MAP_AGENT is None and s2 is not None:
        MAP_AGENT = getattr(s2, "agent", None)

except Exception as error:
    MAP_AGENT_ERROR = str(error)


# ============================================================
# VOICE ASSISTANT
# ============================================================

class NeedleVoiceAssistant:

    def __init__(self, root):

        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1050x760")
        self.root.minsize(800, 600)
        self.root.configure(bg="#10141c")

        self.voice_active = threading.Event()
        self.processing_lock = threading.Lock()

        self.voice = None
        self.voice_path = None

        self.language = tk.StringVar(value="Auto Detect")
        self.speak_enabled = tk.BooleanVar(value=True)

        self.status = tk.StringVar(value="INITIALIZING")
        self.last_map_url = None

        self.setup_style()
        self.setup_gui()

        self.load_default_voice()
        self.set_status("READY")

        self.root.protocol("WM_DELETE_WINDOW", self.close_application)

    # ========================================================
    # GUI DESIGN
    # ========================================================

    def setup_style(self):

        style = ttk.Style()

        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "TFrame",
            background="#10141c"
        )

        style.configure(
            "TLabel",
            background="#10141c",
            foreground="#e8edf5",
            font=("Segoe UI", 10)
        )

        style.configure(
            "Header.TLabel",
            font=("Segoe UI", 23, "bold"),
            foreground="#65d6ff"
        )

        style.configure(
            "TButton",
            font=("Segoe UI", 10),
            padding=8
        )

    def setup_gui(self):

        header = ttk.Frame(self.root, padding=18)
        header.pack(fill="x")

        ttk.Label(
            header,
            text="NEEDLE",
            style="Header.TLabel"
        ).pack(side="left")

        ttk.Label(
            header,
            text="VOICE INTELLIGENCE SYSTEM"
        ).pack(side="right")

        controls = tk.Frame(
            self.root,
            bg="#10141c"
        )
        controls.pack(fill="x", padx=20, pady=8)

        self.start_button = tk.Button(
            controls,
            text="🎙 START VOICE",
            command=self.start_voice,
            bg="#087f8c",
            fg="white",
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            padx=18,
            pady=10
        )
        self.start_button.pack(side="left", padx=5)

        self.stop_button = tk.Button(
            controls,
            text="■ STOP LISTENING",
            command=self.stop_voice,
            bg="#a33c4b",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=18,
            pady=10,
            state="disabled"
        )
        self.stop_button.pack(side="left", padx=5)

        ttk.Label(
            controls,
            text="STT Language:"
        ).pack(side="left", padx=(20, 5))

        ttk.Combobox(
            controls,
            textvariable=self.language,
            values=list(LANGUAGES.keys()),
            state="readonly",
            width=15
        ).pack(side="left")

        ttk.Checkbutton(
            controls,
            text="Speak responses",
            variable=self.speak_enabled
        ).pack(side="left", padx=15)

        self.load_voice_button = ttk.Button(
            controls,
            text="Load Piper Voice",
            command=self.choose_voice
        )
        self.load_voice_button.pack(side="right", padx=5)

        self.chat = tk.Text(
            self.root,
            bg="#171e2b",
            fg="#e5edf8",
            font=("Segoe UI", 11),
            wrap="word",
            relief="flat",
            padx=18,
            pady=18,
            state="disabled"
        )
        self.chat.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=12
        )

        self.chat.tag_configure(
            "user",
            foreground="#65d6ff",
            font=("Segoe UI", 10, "bold")
        )

        self.chat.tag_configure(
            "assistant",
            foreground="#42e695",
            font=("Segoe UI", 10, "bold")
        )

        self.chat.tag_configure(
            "body",
            foreground="#e5edf8"
        )

        self.chat.tag_configure(
            "system",
            foreground="#a3afc2",
            font=("Segoe UI", 9, "italic")
        )

        input_frame = tk.Frame(
            self.root,
            bg="#10141c"
        )
        input_frame.pack(fill="x", padx=20, pady=(0, 10))

        self.text_input = tk.Entry(
            input_frame,
            bg="#202a39",
            fg="white",
            insertbackground="white",
            font=("Segoe UI", 11),
            relief="flat"
        )
        self.text_input.pack(
            side="left",
            fill="x",
            expand=True,
            ipady=12,
            padx=(0, 8)
        )

        self.text_input.bind(
            "<Return>",
            lambda event: self.send_text()
        )

        ttk.Button(
            input_frame,
            text="SEND",
            command=self.send_text
        ).pack(side="right")

        footer = tk.Frame(
            self.root,
            bg="#10141c"
        )
        footer.pack(fill="x", padx=20, pady=(0, 12))

        tk.Label(
            footer,
            textvariable=self.status,
            bg="#10141c",
            fg="#65d6ff",
            font=("Segoe UI", 9, "bold")
        ).pack(side="left")

        ttk.Button(
            footer,
            text="Clear conversation",
            command=self.clear_chat
        ).pack(side="right")

        self.add_message(
            "SYSTEM",
            "Needle is ready. Press START VOICE or type a message.",
            "system"
        )

    # ========================================================
    # UI HELPERS
    # ========================================================

    def set_status(self, text):

        self.root.after(
            0,
            lambda: self.status.set(text)
        )

    def add_message(self, speaker, message, tag=None):

        if tag is None:
            tag = "user" if speaker == "YOU" else "assistant"

        self.chat.config(state="normal")

        self.chat.insert(
            tk.END,
            f"\n{speaker}\n",
            tag
        )

        self.chat.insert(
            tk.END,
            str(message).strip() + "\n",
            "body"
        )

        self.chat.see(tk.END)
        self.chat.config(state="disabled")

    def clear_chat(self):

        self.chat.config(state="normal")
        self.chat.delete("1.0", tk.END)
        self.chat.config(state="disabled")

        self.add_message(
            "SYSTEM",
            "Conversation cleared.",
            "system"
        )

    # ========================================================
    # PIPER TEXT TO SPEECH
    # ========================================================

    def find_voice_model(self):

        possible_paths = [
            BASE_DIR / VOICE_MODEL,
            BASE_DIR / "voices" / VOICE_MODEL,
            Path.cwd() / VOICE_MODEL,
            Path.cwd() / "voices" / VOICE_MODEL,
        ]

        for path in possible_paths:
            if path.exists():
                return path

        return None

    def load_default_voice(self):

        path = self.find_voice_model()

        if path:
            try:
                self.voice = PiperVoice.load(str(path))
                self.voice_path = path

                self.add_message(
                    "SYSTEM",
                    f"Piper voice loaded: {path.name}",
                    "system"
                )

            except Exception as error:
                self.add_message(
                    "SYSTEM",
                    f"Piper loading error: {error}",
                    "system"
                )

        else:
            self.add_message(
                "SYSTEM",
                "Piper voice model not found. Use LOAD PIPER VOICE.",
                "system"
            )

    def choose_voice(self):

        path = filedialog.askopenfilename(
            title="Select Piper ONNX voice model",
            filetypes=[
                ("Piper voice model", "*.onnx"),
                ("All files", "*.*")
            ]
        )

        if not path:
            return

        try:
            self.voice = PiperVoice.load(path)
            self.voice_path = Path(path)

            self.add_message(
                "SYSTEM",
                f"Voice loaded: {self.voice_path.name}",
                "system"
            )

            self.set_status("PIPER VOICE READY")

        except Exception as error:
            messagebox.showerror(
                "Piper Error",
                str(error)
            )

    def speak(self, text):

        if not self.voice:
            self.set_status("PIPER VOICE NOT LOADED")
            return

        # Avoid speaking URLs and excessive research formatting.
        speech_text = re.sub(
            r"https?://\S+",
            "",
            str(text)
        )

        speech_text = re.sub(
            r"\[\d+\]",
            "",
            speech_text
        )

        speech_text = re.sub(
            r"[#=*_\[\]]",
            " ",
            speech_text
        )

        speech_text = re.sub(
            r"\s+",
            " ",
            speech_text
        ).strip()

        if not speech_text:
            return

        # Keep spoken output within a practical length.
        if len(speech_text) > 2500:
            speech_text = speech_text[:2500]
            speech_text += ". The remaining details are displayed on screen."

        output_path = OUTPUT_DIR / f"response_{int(time.time() * 1000)}.wav"

        try:

            with wave.open(str(output_path), "wb") as wav_file:
                self.voice.synthesize_wav(
                    speech_text,
                    wav_file
                )

            audio, sample_rate = sf.read(
                str(output_path),
                dtype="float32"
            )

            sd.play(audio, sample_rate)
            sd.wait()

        finally:

            try:
                output_path.unlink(missing_ok=True)
            except Exception:
                pass

    # ========================================================
    # SPEECH TO TEXT
    # ========================================================

    def capture_utterance(self):

        audio_queue = queue.Queue()

        def audio_callback(indata, frames, time_info, status):

            if status:
                self.set_status(f"MIC: {status}")

            audio_queue.put(indata.copy())

        frames = []
        pre_roll = deque(maxlen=8)

        speech_started = False
        last_voice_time = None

        self.set_status("LISTENING...")

        try:

            with sd.InputStream(
                device=MIC_DEVICE,
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="float32",
                blocksize=1024,
                callback=audio_callback
            ):

                while self.voice_active.is_set():

                    try:
                        chunk = audio_queue.get(timeout=0.3)
                    except queue.Empty:
                        continue

                    volume = float(
                        np.sqrt(np.mean(chunk ** 2))
                    )

                    current_time = time.monotonic()

                    if not speech_started:

                        pre_roll.append(chunk)

                        if volume >= VAD_THRESHOLD:

                            speech_started = True
                            last_voice_time = current_time

                            frames.extend(
                                list(pre_roll)
                            )

                            self.set_status("VOICE DETECTED...")

                    else:

                        frames.append(chunk)

                        if volume >= VAD_THRESHOLD:
                            last_voice_time = current_time

                        elif (
                            last_voice_time is not None
                            and current_time - last_voice_time >= SILENCE_SECONDS
                        ):
                            break

        except Exception as error:

            self.set_status("MICROPHONE ERROR")
            self.root.after(
                0,
                lambda: self.add_message(
                    "SYSTEM",
                    f"Microphone error: {error}",
                    "system"
                )
            )

            return None

        if not speech_started or not frames:
            return None

        audio = np.concatenate(frames, axis=0)

        if len(audio) / SAMPLE_RATE < MIN_AUDIO_SECONDS:
            return None

        return audio

    def transcribe_audio(self, audio):

        filename = OUTPUT_DIR / f"input_{int(time.time() * 1000)}.wav"

        sf.write(
            str(filename),
            audio,
            SAMPLE_RATE,
            subtype="PCM_16"
        )

        selected_language = self.language.get()
        language_code = LANGUAGES.get(selected_language)

        try:

            self.set_status("TRANSCRIBING...")

            if language_code:
                result = needle.transcribe(
                    str(filename),
                    language=language_code,
                    word_timestamps=True
                )
            else:
                result = needle.transcribe(
                    str(filename),
                    word_timestamps=True
                )

            if isinstance(result, dict):
                return str(result.get("text", "")).strip()

            return str(result).strip()

        finally:

            try:
                filename.unlink(missing_ok=True)
            except Exception:
                pass

    # ========================================================
    # CONVERSATION ENGINE
    # ========================================================

    def small_talk(self, query):

        lower = query.lower().strip()
        clean = re.sub(r"[.!?,]+$", "", lower)

        greetings = {
            "hi", "hello", "hey", "good morning",
            "good afternoon", "good evening",
            "hi needle", "hello needle", "hey needle"
        }

        if clean in greetings:
            return "Hello! I'm Needle. What would you like to explore today?"

        if clean in {
            "how are you",
            "how are you needle",
            "how are you doing"
        }:
            return "I'm functioning normally and ready to help. What are we working on?"

        if clean in {
            "thank you",
            "thanks",
            "thanks needle"
        }:
            return "You're welcome. What shall we look at next?"

        if clean in {
            "who are you",
            "what are you",
            "who are you needle"
        }:
            return (
                "I'm Needle, your voice assistant. "
                "I can research questions, compare information, "
                "check claims, calculate, convert units, analyse data, "
                "check weather, translate languages and work with maps."
            )

        if clean in {
            "what can you do",
            "what can you do needle",
            "help"
        }:
            return (
                "I can research topics, compare subjects, verify claims, "
                "calculate, convert units, analyse statistics, retrieve weather, "
                "translate text, search places, find nearby services and calculate routes."
            )

        return None

    def is_map_or_translation_query(self, query):

        patterns = [
            r"\btranslate\b",
            r"\btranslation\b",
            r"\binto\s+(hindi|english|bengali|french|spanish|german)\b",
            r"\bnearby\b",
            r"\bnearest\b",
            r"\bnear me\b",
            r"\bwhere is\b",
            r"\blocate\b",
            r"\bsearch for .*place\b",
            r"\bfind .*place\b",
            r"\bdirections?\b",
            r"\broute\b",
            r"\bnavigate\b",
            r"\bhow do i get\b",
        ]

        return any(
            re.search(pattern, query, re.IGNORECASE)
            for pattern in patterns
        )

    def format_tool_result(self, result):

        if isinstance(result, str):
            return result

        if isinstance(result, dict):

            for key in (
                "answer",
                "response",
                "message",
                "output",
                "text"
            ):
                value = result.get(key)

                if isinstance(value, str) and value.strip():
                    return value.strip()

            results = result.get("results")

            if isinstance(results, list):

                readable = []

                for item in results:

                    if isinstance(item, dict):

                        for key in (
                            "result",
                            "output",
                            "response",
                            "content"
                        ):
                            value = item.get(key)

                            if isinstance(value, str):
                                readable.append(value)

                        if not any(
                            isinstance(item.get(key), str)
                            for key in (
                                "result",
                                "output",
                                "response",
                                "content"
                            )
                        ):
                            readable.append(
                                json.dumps(
                                    item,
                                    ensure_ascii=False,
                                    default=str
                                )
                            )

                    else:
                        readable.append(str(item))

                if readable:
                    return "\n".join(readable)

            return json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
                default=str
            )

        return str(result)

    def get_answer(self, query):

        # Local conversation responses.
        local_answer = self.small_talk(query)

        if local_answer:
            return local_answer

        lower = query.lower().strip()

        if lower in {
            "stop listening",
            "stop voice",
            "pause listening"
        }:
            self.voice_active.clear()
            return "Okay. I'll stop listening."

        if lower in {
            "exit",
            "quit",
            "goodbye",
            "bye needle"
        }:
            self.voice_active.clear()
            return "Goodbye. I'll be here when you need me."

        # Map and translation tools.
        if self.is_map_or_translation_query(query):

            if MAP_AGENT is None:
                return (
                    "The maps and translation agent is unavailable. "
                    "Check the S2 and S22 installation."
                )

            self.set_status("USING NEEDLE TOOLS...")

            result = MAP_AGENT.run(
                query,
                max_steps=5,
                max_new_tokens=512,
                strict=True
            )

            answer = self.format_tool_result(result)

            # Retain map URLs when the tools return them.
            if isinstance(result, dict):

                results = result.get("results", [])

                if isinstance(results, list):

                    for item in results:

                        if isinstance(item, dict):
                            if item.get("map_url"):
                                self.last_map_url = item["map_url"]

            return answer

        # Research, weather, calculator, verification,
        # comparison, statistics and general queries.
        self.set_status("NEEDLE RESEARCHING...")

        answer = ss.handle_query(query)

        if answer == "__EXIT__":
            self.voice_active.clear()
            return "Goodbye."

        return str(answer)

    # ========================================================
    # PROCESS USER MESSAGE
    # ========================================================

    def process_message(self, query, from_voice=False):

        if not query.strip():
            return

        if not self.processing_lock.acquire(blocking=False):
            return

        try:

            self.root.after(
                0,
                lambda: self.add_message("YOU", query)
            )

            answer = self.get_answer(query)

            if not answer:
                answer = "I couldn't produce a response."

            # Store conversation history in the research engine.
            try:
                ss.remember(query, answer)
            except Exception:
                pass

            self.root.after(
                0,
                lambda: self.add_message("NEEDLE", answer)
            )

            if self.speak_enabled.get() and self.voice:
                self.set_status("SPEAKING...")
                self.speak(answer)

        except Exception as error:

            message = (
                f"{type(error).__name__}: {error}"
            )

            self.root.after(
                0,
                lambda: self.add_message(
                    "NEEDLE ERROR",
                    message,
                    "system"
                )
            )

        finally:
            self.processing_lock.release()

    # ========================================================
    # CONTINUOUS VOICE LOOP
    # ========================================================

    def start_voice(self):

        if self.voice_active.is_set():
            return

        self.voice_active.set()

        self.start_button.config(state="disabled")
        self.stop_button.config(state="normal")

        self.add_message(
            "SYSTEM",
            "Voice mode activated. Speak after the listening indicator appears.",
            "system"
        )

        threading.Thread(
            target=self.voice_loop,
            daemon=True
        ).start()

    def stop_voice(self):

        self.voice_active.clear()

        self.set_status("STOPPING VOICE MODE...")

        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")

    def voice_loop(self):

        self.set_status("VOICE MODE ACTIVE")

        while self.voice_active.is_set():

            audio = self.capture_utterance()

            if not self.voice_active.is_set():
                break

            if audio is None:
                continue

            try:

                transcript = self.transcribe_audio(audio)

                if not transcript:
                    self.set_status("NO SPEECH RECOGNIZED")
                    continue

                if transcript.lower().strip() in {
                    "stop listening",
                    "stop voice",
                    "pause listening"
                }:
                    self.add_message("YOU", transcript)
                    self.stop_voice()
                    break

                self.process_message(
                    transcript,
                    from_voice=True
                )

            except Exception as error:

                self.root.after(
                    0,
                    lambda e=error: self.add_message(
                        "STT ERROR",
                        str(e),
                        "system"
                    )
                )

        self.root.after(
            0,
            lambda: self.start_button.config(state="normal")
        )

        self.root.after(
            0,
            lambda: self.stop_button.config(state="disabled")
        )

        self.set_status("VOICE MODE STOPPED")

    # ========================================================
    # TEXT CHAT
    # ========================================================

    def send_text(self):

        query = self.text_input.get().strip()

        if not query:
            return

        self.text_input.delete(0, tk.END)

        threading.Thread(
            target=self.process_message,
            args=(query, False),
            daemon=True
        ).start()

    # ========================================================
    # SHUTDOWN
    # ========================================================

    def close_application(self):

        self.voice_active.clear()

        try:
            sd.stop()
        except Exception:
            pass

        self.root.destroy()


# ============================================================
# START
# ============================================================

if __name__ == "__main__":

    root = tk.Tk()

    app = NeedleVoiceAssistant(root)

    root.mainloop()
