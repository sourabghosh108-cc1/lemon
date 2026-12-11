import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import threading
import queue
import sounddevice as sd
import soundfile as sf
import numpy as np
import needle
import os
import time

# ==========================================
# SPEECH TO TEXT STUDIO
# Standalone GUI using Cactus Whistle
# ==========================================

APP_NAME = "Speech to Text Studio"

SAMPLE_RATE = 16000
CHANNELS = 1
MIC_DEVICE = 1

OUTPUT_DIR = "speech_to_text_output"
os.makedirs(OUTPUT_DIR, exist_ok=True)


class SpeechToTextStudio:

    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("850x650")
        self.root.minsize(700, 550)
        self.root.configure(bg="#10131c")

        self.recording = False
        self.stream = None
        self.audio_chunks = []
        self.audio_lock = threading.Lock()
        self.events = queue.Queue()
        self.busy = False

        self.build_gui()
        self.process_events()

    # ======================================
    # GUI
    # ======================================

    def build_gui(self):

        title = tk.Label(
            self.root,
            text="SPEECH TO TEXT",
            font=("Segoe UI", 25, "bold"),
            fg="#65d6ff",
            bg="#10131c"
        )
        title.pack(pady=(22, 5))

        subtitle = tk.Label(
            self.root,
            text="CACTUS WHISTLE SPEECH RECOGNITION",
            font=("Segoe UI", 9),
            fg="#8995a8",
            bg="#10131c"
        )
        subtitle.pack(pady=(0, 20))

        settings = tk.Frame(self.root, bg="#10131c")
        settings.pack(fill="x", padx=35)

        tk.Label(
            settings,
            text="LANGUAGE",
            font=("Segoe UI", 10, "bold"),
            fg="#cbd5e1",
            bg="#10131c"
        ).pack(side="left", padx=(0, 12))

        self.language = tk.StringVar(value="English")

        language_box = ttk.Combobox(
            settings,
            textvariable=self.language,
            values=[
                "English",
                "Hindi",
                "Bengali",
                "Spanish",
                "French",
                "German",
                "Japanese",
                "Chinese",
                "Auto Detect"
            ],
            state="readonly",
            width=18
        )
        language_box.pack(side="left")

        self.record_button = tk.Button(
            self.root,
            text="●  START RECORDING",
            command=self.start_recording,
            font=("Segoe UI", 12, "bold"),
            bg="#087f8c",
            fg="white",
            activebackground="#0a9cac",
            activeforeground="white",
            relief="flat",
            padx=25,
            pady=13,
            cursor="hand2"
        )
        self.record_button.pack(pady=(28, 10))

        self.stop_button = tk.Button(
            self.root,
            text="■  STOP & TRANSCRIBE",
            command=self.stop_recording,
            font=("Segoe UI", 11, "bold"),
            bg="#a33c4b",
            fg="white",
            activebackground="#c34b5d",
            activeforeground="white",
            relief="flat",
            padx=25,
            pady=11,
            state="disabled",
            cursor="hand2"
        )
        self.stop_button.pack(pady=5)

        self.status = tk.Label(
            self.root,
            text="READY",
            font=("Segoe UI", 10, "bold"),
            fg="#65d6ff",
            bg="#10131c"
        )
        self.status.pack(pady=15)

        tk.Label(
            self.root,
            text="TRANSCRIPTION",
            font=("Segoe UI", 10, "bold"),
            fg="#cbd5e1",
            bg="#10131c"
        ).pack(anchor="w", padx=35, pady=(8, 7))

        self.output = tk.Text(
            self.root,
            font=("Consolas", 11),
            bg="#191e2b",
            fg="#e2e8f0",
            insertbackground="white",
            selectbackground="#087f8c",
            relief="flat",
            wrap="word",
            padx=15,
            pady=15
        )
        self.output.pack(
            fill="both",
            expand=True,
            padx=35,
            pady=(0, 15)
        )

        bottom = tk.Frame(self.root, bg="#10131c")
        bottom.pack(fill="x", padx=35, pady=(0, 20))

        tk.Button(
            bottom,
            text="COPY TEXT",
            command=self.copy_text,
            bg="#263449",
            fg="white",
            relief="flat",
            padx=15,
            pady=8
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            bottom,
            text="SAVE TEXT",
            command=self.save_text,
            bg="#263449",
            fg="white",
            relief="flat",
            padx=15,
            pady=8
        ).pack(side="left", padx=8)

        tk.Button(
            bottom,
            text="CLEAR",
            command=self.clear_text,
            bg="#263449",
            fg="white",
            relief="flat",
            padx=15,
            pady=8
        ).pack(side="right")

    # ======================================
    # RECORDING
    # ======================================

    def start_recording(self):

        if self.recording or self.busy:
            return

        self.audio_chunks = []
        self.recording = True

        try:

            def audio_callback(indata, frames, time_info, status):

                if status:
                    self.events.put(("status", f"Audio warning: {status}"))

                with self.audio_lock:
                    self.audio_chunks.append(indata.copy())

            self.stream = sd.InputStream(
                device=MIC_DEVICE,
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="float32",
                callback=audio_callback
            )

            self.stream.start()

            self.record_button.config(state="disabled")
            self.stop_button.config(state="normal")

            self.status.config(
                text="● RECORDING... SPEAK NOW",
                fg="#42e695"
            )

        except Exception as error:

            self.recording = False

            self.status.config(
                text="MICROPHONE ERROR",
                fg="#ff657a"
            )

            messagebox.showerror(
                "Recording Error",
                str(error)
            )

    # ======================================
    # STOP RECORDING
    # ======================================

    def stop_recording(self):

        if not self.recording:
            return

        self.recording = False

        self.stop_button.config(state="disabled")

        try:

            if self.stream is not None:
                self.stream.stop()
                self.stream.close()
                self.stream = None

            with self.audio_lock:
                chunks = list(self.audio_chunks)

            if not chunks:
                self.status.config(
                    text="NO AUDIO RECORDED",
                    fg="#ff657a"
                )
                self.reset_buttons()
                return

            audio = np.concatenate(chunks, axis=0)

            if len(audio) < SAMPLE_RATE // 2:
                self.status.config(
                    text="RECORDING TOO SHORT",
                    fg="#ff657a"
                )
                self.reset_buttons()
                return

            filename = os.path.join(
                OUTPUT_DIR,
                f"recording_{int(time.time())}.wav"
            )

            sf.write(
                filename,
                audio,
                SAMPLE_RATE,
                subtype="PCM_16"
            )

            self.status.config(
                text="AUDIO SAVED. TRANSCRIBING...",
                fg="#65d6ff"
            )

            self.busy = True

            threading.Thread(
                target=self.transcribe_worker,
                args=(filename,),
                daemon=True
            ).start()

        except Exception as error:

            self.busy = False
            self.reset_buttons()

            messagebox.showerror(
                "Recording Error",
                str(error)
            )

    # ======================================
    # SPEECH RECOGNITION
    # ======================================

    def transcribe_worker(self, audio_path):

        try:

            selected_language = self.language.get()

            language_codes = {
                "English": "en",
                "Hindi": "hi",
                "Bengali": "bn",
                "Spanish": "es",
                "French": "fr",
                "German": "de",
                "Japanese": "ja",
                "Chinese": "zh"
            }

            language_code = language_codes.get(
                selected_language
            )

            if selected_language == "Auto Detect":
                language_code = None

            if language_code:
                result = needle.transcribe(
                    audio_path,
                    language=language_code,
                    word_timestamps=True
                )
            else:
                result = needle.transcribe(
                    audio_path,
                    word_timestamps=True
                )

            if isinstance(result, dict):

                transcript = result.get("text", "").strip()
                detected_language = result.get(
                    "language",
                    "Unknown"
                )

            else:

                transcript = str(result).strip()
                detected_language = "Unknown"

            self.events.put((
                "success",
                transcript,
                detected_language,
                audio_path
            ))

        except Exception as error:

            self.events.put((
                "error",
                repr(error)
            ))

    # ======================================
    # EVENT HANDLING
    # ======================================

    def process_events(self):

        try:

            while True:

                event = self.events.get_nowait()
                event_type = event[0]

                if event_type == "success":

                    transcript = event[1]
                    detected_language = event[2]

                    self.output.delete("1.0", tk.END)

                    if transcript:
                        self.output.insert(
                            tk.END,
                            transcript
                        )
                    else:
                        self.output.insert(
                            tk.END,
                            "No speech was recognized."
                        )

                    self.status.config(
                        text=f"TRANSCRIPTION COMPLETE | LANGUAGE: {detected_language}",
                        fg="#42e695"
                    )

                    self.busy = False
                    self.reset_buttons()

                elif event_type == "error":

                    error = event[1]

                    self.status.config(
                        text="TRANSCRIPTION FAILED",
                        fg="#ff657a"
                    )

                    self.output.insert(
                        tk.END,
                        "\n\nTRANSCRIPTION ERROR:\n" + error
                    )

                    self.busy = False
                    self.reset_buttons()

                    messagebox.showerror(
                        "Whistle STT Error",
                        error
                    )

                elif event_type == "status":

                    self.status.config(
                        text=event[1],
                        fg="#ffbd69"
                    )

        except queue.Empty:
            pass

        self.root.after(100, self.process_events)

    # ======================================
    # UTILITIES
    # ======================================

    def reset_buttons(self):

        self.record_button.config(state="normal")
        self.stop_button.config(state="disabled")

    def copy_text(self):

        text = self.output.get("1.0", tk.END).strip()

        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.status.config(
                text="TEXT COPIED",
                fg="#42e695"
            )

    def save_text(self):

        text = self.output.get("1.0", tk.END).strip()

        if not text:
            messagebox.showinfo(
                "Save",
                "There is no transcription to save."
            )
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt")]
        )

        if path:

            with open(
                path,
                "w",
                encoding="utf-8"
            ) as file:
                file.write(text)

            self.status.config(
                text="TEXT SAVED",
                fg="#42e695"
            )

    def clear_text(self):

        self.output.delete("1.0", tk.END)

        self.status.config(
            text="READY",
            fg="#65d6ff"
        )


# ==========================================
# START APPLICATION
# ==========================================

if __name__ == "__main__":

    root = tk.Tk()

    app = SpeechToTextStudio(root)

    root.mainloop()
