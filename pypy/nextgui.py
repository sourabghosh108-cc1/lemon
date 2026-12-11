
import os
import sys
import wave
import queue
import threading
import traceback
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import sounddevice as sd
import soundfile as sf

# ============================================================
# SPEECH STUDIO
# Standalone Speech-to-Text + Text-to-Speech Desktop GUI
# STT: Cactus Whistle
# TTS: Piper
# ============================================================

APP_NAME = "SPEECH STUDIO"
SAMPLE_RATE = 16000
CHANNELS = 1

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "speech_output"
OUTPUT_DIR.mkdir(exist_ok=True)

DEFAULT_VOICE = "en_US-lessac-medium.onnx"

BG = "#080d18"
PANEL = "#101a2b"
PANEL2 = "#142239"
ACCENT = "#00d5ff"
GREEN = "#00e6a0"
RED = "#ff5577"
TEXT = "#e6f1ff"
MUTED = "#8193ad"

# ============================================================
# APPLICATION
# ============================================================

class SpeechStudio:

    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1050x760")
        self.root.minsize(850, 650)
        self.root.configure(bg=BG)

        self.events = queue.Queue()

        self.recording = False
        self.audio_stream = None
        self.audio_chunks = []
        self.audio_lock = threading.Lock()

        self.voice = None
        self.voice_path = None

        self.last_audio_file = None
        self.busy = False

        self.language = tk.StringVar(value="Auto detect")
        self.status = tk.StringVar(value="SYSTEM READY")

        self._build_interface()
        self._find_default_voice()

        self.root.after(100, self._process_events)
        self.root.protocol("WM_DELETE_WINDOW", self.close_app)

    # ========================================================
    # GUI
    # ========================================================

    def _build_interface(self):

        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=25, pady=(20, 10))

        tk.Label(
            header,
            text="SPEECH STUDIO",
            font=("Segoe UI", 25, "bold"),
            fg=ACCENT,
            bg=BG
        ).pack(anchor="w")

        tk.Label(
            header,
            text="LOCAL SPEECH RECOGNITION  /  NEURAL VOICE SYNTHESIS",
            font=("Consolas", 9),
            fg=MUTED,
            bg=BG
        ).pack(anchor="w", pady=(3, 0))

        self._separator()

        # Main layout
        main = tk.Frame(self.root, bg=BG)
        main.pack(fill="both", expand=True, padx=25, pady=12)

        # ---------------- STT PANEL ----------------

        stt_panel = tk.Frame(main, bg=PANEL)
        stt_panel.pack(fill="both", expand=True, pady=(0, 12))

        stt_header = tk.Frame(stt_panel, bg=PANEL)
        stt_header.pack(fill="x", padx=18, pady=14)

        tk.Label(
            stt_header,
            text="01 / SPEECH TO TEXT",
            font=("Consolas", 13, "bold"),
            fg=GREEN,
            bg=PANEL
        ).pack(side="left")

        language_frame = tk.Frame(stt_header, bg=PANEL)
        language_frame.pack(side="right")

        tk.Label(
            language_frame,
            text="LANGUAGE",
            fg=MUTED,
            bg=PANEL,
            font=("Consolas", 9)
        ).pack(side="left", padx=5)

        language_options = [
            "Auto detect",
            "English",
            "German",
            "French",
            "Spanish",
            "Italian",
            "Dutch",
            "Polish"
        ]

        self.language_box = ttk.Combobox(
            language_frame,
            values=language_options,
            textvariable=self.language,
            state="readonly",
            width=15
        )
        self.language_box.pack(side="left")

        self.transcript = tk.Text(
            stt_panel,
            height=9,
            wrap="word",
            bg="#080f1d",
            fg=TEXT,
            insertbackground=ACCENT,
            selectbackground="#17466b",
            font=("Segoe UI", 12),
            relief="flat",
            padx=15,
            pady=12
        )
        self.transcript.pack(
            fill="both",
            expand=True,
            padx=18,
            pady=(0, 12)
        )

        stt_buttons = tk.Frame(stt_panel, bg=PANEL)
        stt_buttons.pack(fill="x", padx=18, pady=(0, 15))

        self.record_button = self._button(
            stt_buttons,
            "START RECORDING",
            self.start_recording,
            GREEN,
            "#071a17"
        )
        self.record_button.pack(side="left", padx=(0, 8))

        self.stop_button = self._button(
            stt_buttons,
            "STOP & TRANSCRIBE",
            self.stop_recording,
            RED,
            "#210b13"
        )
        self.stop_button.pack(side="left", padx=8)
        self.stop_button.config(state="disabled")

        self.clear_stt_button = self._button(
            stt_buttons,
            "CLEAR",
            self.clear_transcript,
            "#263650",
            TEXT
        )
        self.clear_stt_button.pack(side="right")

        # ---------------- TTS PANEL ----------------

        tts_panel = tk.Frame(main, bg=PANEL)
        tts_panel.pack(fill="both", expand=True)

        tts_header = tk.Frame(tts_panel, bg=PANEL)
        tts_header.pack(fill="x", padx=18, pady=14)

        tk.Label(
            tts_header,
            text="02 / TEXT TO SPEECH",
            font=("Consolas", 13, "bold"),
            fg=ACCENT,
            bg=PANEL
        ).pack(side="left")

        self.voice_label = tk.Label(
            tts_header,
            text="VOICE: NOT LOADED",
            font=("Consolas", 9),
            fg=MUTED,
            bg=PANEL
        )
        self.voice_label.pack(side="right")

        self.tts_input = tk.Text(
            tts_panel,
            height=6,
            wrap="word",
            bg="#080f1d",
            fg=TEXT,
            insertbackground=ACCENT,
            selectbackground="#17466b",
            font=("Segoe UI", 12),
            relief="flat",
            padx=15,
            pady=12
        )
        self.tts_input.pack(
            fill="both",
            expand=True,
            padx=18,
            pady=(0, 12)
        )

        self.tts_input.insert(
            "1.0",
            "Welcome to Speech Studio. This is a local text to speech test."
        )

        tts_buttons = tk.Frame(tts_panel, bg=PANEL)
        tts_buttons.pack(fill="x", padx=18, pady=(0, 15))

        self.speak_button = self._button(
            tts_buttons,
            "GENERATE SPEECH",
            self.generate_speech,
            ACCENT,
            "#06141d"
        )
        self.speak_button.pack(side="left", padx=(0, 8))

        self.play_button = self._button(
            tts_buttons,
            "PLAY LAST AUDIO",
            self.play_last_audio,
            "#263650",
            TEXT
        )
        self.play_button.pack(side="left", padx=8)

        self.voice_button = self._button(
            tts_buttons,
            "SELECT VOICE MODEL",
            self.select_voice,
            "#263650",
            TEXT
        )
        self.voice_button.pack(side="right")

        # ---------------- STATUS BAR ----------------

        footer = tk.Frame(self.root, bg=BG)
        footer.pack(fill="x", padx=25, pady=(5, 18))

        self.status_label = tk.Label(
            footer,
            textvariable=self.status,
            font=("Consolas", 10),
            fg=GREEN,
            bg=BG
        )
        self.status_label.pack(side="left")

        tk.Label(
            footer,
            text="OFFLINE-READY  |  LOCAL PROCESSING",
            font=("Consolas", 9),
            fg=MUTED,
            bg=BG
        ).pack(side="right")

    # ========================================================
    # UI HELPERS
    # ========================================================

    def _separator(self):
        tk.Frame(
            self.root,
            height=1,
            bg="#1b3550"
        ).pack(fill="x", padx=25)

    def _button(self, parent, label, command, color, fg):

        return tk.Button(
            parent,
            text=label,
            command=command,
            bg=color,
            fg=fg,
            activebackground=color,
            activeforeground=fg,
            font=("Consolas", 9, "bold"),
            relief="flat",
            padx=13,
            pady=10,
            cursor="hand2",
            borderwidth=0
        )

    def set_status(self, text, color=GREEN):
        self.status.set(text)
        self.status_label.config(fg=color)

    def _process_events(self):

        try:
            while True:
                event = self.events.get_nowait()
                event_type = event[0]

                if event_type == "status":
                    self.set_status(event[1], event[2])

                elif event_type == "transcript":
                    self.transcript.delete("1.0", "end")
                    self.transcript.insert("1.0", event[1])
                    self.busy = False
                    self._set_busy_buttons(False)
                    self.set_status("TRANSCRIPTION COMPLETE", GREEN)

                elif event_type == "tts_done":
                    self.last_audio_file = event[1]
                    self.busy = False
                    self._set_busy_buttons(False)
                    self.set_status("AUDIO GENERATED", GREEN)

                elif event_type == "error":
                    self.busy = False
                    self._set_busy_buttons(False)
                    self.set_status("ERROR", RED)
                    messagebox.showerror("Speech Studio Error", event[1])

                elif event_type == "record_error":
                    self.recording = False
                    self.stop_button.config(state="disabled")
                    self.record_button.config(state="normal")
                    self.set_status("RECORDING ERROR", RED)
                    messagebox.showerror("Microphone Error", event[1])

        except queue.Empty:
            pass

        self.root.after(100, self._process_events)

    def _set_busy_buttons(self, busy):

        state = "disabled" if busy else "normal"

        self.speak_button.config(state=state)
        self.record_button.config(state=state)
        self.voice_button.config(state=state)

        if not busy and not self.recording:
            self.stop_button.config(state="disabled")

    # ========================================================
    # SPEECH TO TEXT
    # ========================================================

    def start_recording(self):

        if self.busy or self.recording:
            return

        self.audio_chunks = []
        self.recording = True

        try:

            def audio_callback(indata, frames, time_info, status):

                if status:
                    self.events.put(
                        ("status", f"MIC: {status}", RED)
                    )

                with self.audio_lock:
                    self.audio_chunks.append(indata.copy())

            self.audio_stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="float32",
                callback=audio_callback
            )

            self.audio_stream.start()

            self.record_button.config(state="disabled")
            self.stop_button.config(state="normal")

            self.set_status("RECORDING... SPEAK NOW", GREEN)

        except Exception as error:

            self.recording = False

            self.events.put(
                ("record_error", str(error))
            )

    def stop_recording(self):

        if not self.recording:
            return

        self.recording = False

        try:

            if self.audio_stream:
                self.audio_stream.stop()
                self.audio_stream.close()
                self.audio_stream = None

            with self.audio_lock:
                chunks = list(self.audio_chunks)
                self.audio_chunks.clear()

            if not chunks:
                raise RuntimeError("No microphone audio was captured.")

            audio = np.concatenate(chunks, axis=0)

            if len(audio) < SAMPLE_RATE // 2:
                raise RuntimeError(
                    "Recording is too short. Please record at least half a second."
                )

            filename = (
                "recording_"
                + datetime.now().strftime("%Y%m%d_%H%M%S")
                + ".wav"
            )

            audio_path = OUTPUT_DIR / filename

            # Save as 16 kHz mono PCM WAV.
            # This is the input format accepted by Whistle.
            pcm = np.clip(audio, -1.0, 1.0)
            pcm = (pcm * 32767).astype(np.int16)

            with wave.open(str(audio_path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(SAMPLE_RATE)
                wav.writeframes(pcm.tobytes())

            self.record_button.config(state="normal")
            self.stop_button.config(state="disabled")

            self.busy = True
            self._set_busy_buttons(True)

            self.set_status("WHISTLE TRANSCRIBING AUDIO...", ACCENT)

            threading.Thread(
                target=self._transcribe_worker,
                args=(audio_path,),
                daemon=True
            ).start()

        except Exception as error:

            self.record_button.config(state="normal")
            self.stop_button.config(state="disabled")

            self.events.put(("error", str(error)))

    def _transcribe_worker(self, audio_path):

        try:

            import needle

            selected_language = self.language.get()

            language_codes = {
                "English": "en",
                "German": "de",
                "French": "fr",
                "Spanish": "es",
                "Italian": "it",
                "Dutch": "nl",
                "Polish": "pl"
            }

            language_code = language_codes.get(
                selected_language
            )

            result = needle.transcribe(
                str(audio_path),
                language=language_code,
                word_timestamps=True
            )

            transcript = result.get("text", "").strip()
            detected_language = result.get("language", "unknown")

            ttft = result.get("ttft_ms", 0)
            speed = result.get("decode_tps", 0)

            if not transcript:
                transcript = "[No speech recognized]"

            transcript += (
                "\n\n"
                f"Detected language: {detected_language}\n"
                f"First token: {ttft} ms\n"
                f"Decode speed: {speed} tokens/sec\n"
                f"Audio file: {audio_path.name}"
            )

            self.events.put(
                ("transcript", transcript)
            )

        except Exception as error:

            self.events.put(
                ("error", traceback.format_exc())
            )

    def clear_transcript(self):

        self.transcript.delete("1.0", "end")
        self.set_status("TRANSCRIPT CLEARED", GREEN)

    # ========================================================
    # TEXT TO SPEECH
    # ========================================================

    def _find_default_voice(self):

        possible_paths = [
            BASE_DIR / DEFAULT_VOICE,
            BASE_DIR / "voices" / DEFAULT_VOICE,
            Path.cwd() / DEFAULT_VOICE,
            Path.cwd() / "voices" / DEFAULT_VOICE
        ]

        for path in possible_paths:

            if path.exists():
                self.voice_path = path
                self.voice_label.config(
                    text=f"VOICE: {path.name}",
                    fg=GREEN
                )
                return

    def select_voice(self):

        path = filedialog.askopenfilename(
            title="Select Piper Voice Model",
            filetypes=[
                ("Piper ONNX model", "*.onnx"),
                ("All files", "*.*")
            ]
        )

        if not path:
            return

        self.voice_path = Path(path)
        self.voice = None

        self.voice_label.config(
            text=f"VOICE: {self.voice_path.name}",
            fg=GREEN
        )

        self.set_status("VOICE MODEL SELECTED", GREEN)

    def generate_speech(self):

        if self.busy or self.recording:
            return

        text = self.tts_input.get("1.0", "end").strip()

        if not text:
            messagebox.showwarning(
                "Missing Text",
                "Enter some text before generating speech."
            )
            return

        if not self.voice_path or not self.voice_path.exists():

            messagebox.showwarning(
                "Voice Model Missing",
                "Select a Piper .onnx voice model first.\n\n"
                "Download one using:\n"
                "py -m piper.download_voices en_US-lessac-medium"
            )
            return

        self.busy = True
        self._set_busy_buttons(True)

        self.set_status("PIPER GENERATING SPEECH...", ACCENT)

        threading.Thread(
            target=self._tts_worker,
            args=(text,),
            daemon=True
        ).start()

    def _tts_worker(self, text):

        try:

            from piper import PiperVoice

            if self.voice is None:
                self.voice = PiperVoice.load(
                    str(self.voice_path)
                )

            filename = (
                "speech_"
                + datetime.now().strftime("%Y%m%d_%H%M%S")
                + ".wav"
            )

            output_path = OUTPUT_DIR / filename

            with wave.open(str(output_path), "wb") as wav_file:

                self.voice.synthesize_wav(
                    text,
                    wav_file
                )

            self.events.put(
                ("tts_done", output_path)
            )

        except Exception:

            self.events.put(
                ("error", traceback.format_exc())
            )

    # ========================================================
    # AUDIO PLAYBACK
    # ========================================================

    def play_last_audio(self):

        if self.busy:
            return

        if not self.last_audio_file:
            messagebox.showinfo(
                "No Audio",
                "Generate speech first."
            )
            return

        if not self.last_audio_file.exists():
            messagebox.showerror(
                "Missing Audio",
                "The generated audio file could not be found."
            )
            return

        self.busy = True
        self._set_busy_buttons(True)

        self.set_status("PLAYING AUDIO...", ACCENT)

        threading.Thread(
            target=self._play_worker,
            daemon=True
        ).start()

    def _play_worker(self):

        try:

            audio, sample_rate = sf.read(
                str(self.last_audio_file),
                dtype="float32"
            )

            sd.play(audio, sample_rate)
            sd.wait()

            self.events.put(
                ("status", "PLAYBACK COMPLETE", GREEN)
            )

        except Exception:

            self.events.put(
                ("error", traceback.format_exc())
            )

        finally:

            self.busy = False
            self.events.put(
                ("status", "SYSTEM READY", GREEN)
            )
            self.events.put(
                ("playback_finished",)
            )

    # ========================================================
    # SHUTDOWN
    # ========================================================

    def close_app(self):

        try:

            if self.audio_stream:
                self.audio_stream.stop()
                self.audio_stream.close()

            sd.stop()

        except Exception:
            pass

        self.root.destroy()


# ============================================================
# START
# ============================================================

if __name__ == "__main__":

    root = tk.Tk()
    app = SpeechStudio(root)
    root.mainloop()
