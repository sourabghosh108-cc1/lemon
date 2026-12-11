
import os
import re
import sys
import json
import time
import queue
import argparse
import tempfile
import threading
from pathlib import Path
from collections import deque

import numpy as np

# ============================================================
# OPTIONAL DEPENDENCIES
# ============================================================

try:
    import sounddevice as sd
    import soundfile as sf
    AUDIO_AVAILABLE = True
except ImportError:
    AUDIO_AVAILABLE = False

try:
    import needle
    STT_AVAILABLE = True
except ImportError:
    STT_AVAILABLE = False

try:
    from piper import PiperVoice
    PIPER_AVAILABLE = True
except ImportError:
    PIPER_AVAILABLE = False

try:
    import ss
    RESEARCH_AVAILABLE = True
except ImportError:
    RESEARCH_AVAILABLE = False

try:
    import s22
    MAPS_CLI_AVAILABLE = True
except ImportError:
    MAPS_CLI_AVAILABLE = False

try:
    import s2
    MAPS_GUI_AVAILABLE = True
except ImportError:
    MAPS_GUI_AVAILABLE = False


# ============================================================
# CONFIGURATION
# ============================================================

APP_NAME = "NEEDLE VOICE CLI"

BASE_DIR = Path(__file__).resolve().parent

OUTPUT_DIR = BASE_DIR / "voice_assistant_output"
OUTPUT_DIR.mkdir(exist_ok=True)

VOICE_MODEL = "en_US-lessac-medium.onnx"

SAMPLE_RATE = 16000
CHANNELS = 1
MIC_DEVICE = 1

BLOCK_SIZE = 1600

VAD_THRESHOLD = 0.012
SILENCE_DURATION = 1.4
MAX_RECORDING_TIME = 20
RECORDING_TIMEOUT = 12

STT_LANGUAGE = None

SPEAK_RESPONSES = True

PIPER_VOICE = None

MAP_AGENT = None

RUNNING = True


# ============================================================
# DISPLAY
# ============================================================

def heading(title):

    print()
    print("=" * 65)
    print(title)
    print("=" * 65)


def show_status():

    heading("NEEDLE SYSTEM STATUS")

    print(
        "Speech recognition:",
        "Available" if STT_AVAILABLE else "Not installed"
    )

    print(
        "Audio input/output:",
        "Available" if AUDIO_AVAILABLE else "Not installed"
    )

    print(
        "Piper speech:",
        "Available" if PIPER_AVAILABLE else "Not installed"
    )

    print(
        "Research engine:",
        "Available" if RESEARCH_AVAILABLE else "Not imported"
    )

    print(
        "Maps CLI:",
        "Available" if MAPS_CLI_AVAILABLE else "Not imported"
    )

    print(
        "Maps GUI module:",
        "Available" if MAPS_GUI_AVAILABLE else "Not imported"
    )

    print(
        "Map agent:",
        "Ready" if MAP_AGENT is not None else "Unavailable"
    )

    print(
        "Speech output:",
        "ON" if SPEAK_RESPONSES else "OFF"
    )


# ============================================================
# MAP INITIALIZATION
# ============================================================

def initialize_maps():

    global MAP_AGENT

    if MAPS_CLI_AVAILABLE:

        try:

            if s22.needle_agent is None:
                s22.initialize_needle()

            if s22.needle_agent is not None:

                MAP_AGENT = s22.needle_agent

                print("[MAPS] CLI map agent initialized.")

                return True

        except Exception as error:

            print("[MAPS] CLI initialization error:", error)

    if MAPS_GUI_AVAILABLE:

        try:

            if getattr(s2, "agent", None) is not None:

                MAP_AGENT = s2.agent

                print("[MAPS] Existing map agent loaded.")

                return True

        except Exception as error:

            print("[MAPS] GUI module fallback error:", error)

    print("[MAPS] Map agent unavailable.")

    return False


# ============================================================
# PIPER TEXT TO SPEECH
# ============================================================

def find_voice_model():

    locations = [
        BASE_DIR / VOICE_MODEL,
        BASE_DIR / "voices" / VOICE_MODEL,
        Path.cwd() / VOICE_MODEL,
        Path.cwd() / "voices" / VOICE_MODEL
    ]

    for path in locations:

        if path.exists():
            return path

    return None


def initialize_tts():

    global PIPER_VOICE

    if not PIPER_AVAILABLE:

        print("[TTS] Piper is not installed.")

        return False

    model_path = find_voice_model()

    if model_path is None:

        print("[TTS] Voice model not found.")
        print("[TTS] Download it using:")
        print("py -m piper.download_voices en_US-lessac-medium")

        return False

    try:

        PIPER_VOICE = PiperVoice.load(str(model_path))

        print("[TTS] Piper voice loaded.")

        return True

    except Exception as error:

        print("[TTS] Initialization failed:", error)

        return False


def speak(text):

    if not SPEAK_RESPONSES:
        return

    if PIPER_VOICE is None:
        return

    if not AUDIO_AVAILABLE:
        return

    if not text.strip():
        return

    audio_path = OUTPUT_DIR / "needle_response.wav"

    try:

        PIPER_VOICE.synthesize_wav(
            text,
            str(audio_path)
        )

        audio, sample_rate = sf.read(
            str(audio_path),
            dtype="float32"
        )

        sd.play(audio, sample_rate)
        sd.wait()

    except Exception as error:

        print("[TTS ERROR]", error)


# ============================================================
# SPEECH TO TEXT
# ============================================================

def extract_transcription(result):

    if isinstance(result, str):
        return result.strip()

    if isinstance(result, dict):

        if "text" in result:
            return str(result["text"]).strip()

        if "segments" in result:

            return " ".join(
                str(segment.get("text", ""))
                for segment in result["segments"]
            ).strip()

    if hasattr(result, "text"):

        return str(result.text).strip()

    return str(result).strip()


def transcribe_audio(audio_path):

    if not STT_AVAILABLE:

        raise RuntimeError(
            "Needle STT is not installed."
        )

    arguments = {
        "word_timestamps": True
    }

    if STT_LANGUAGE:
        arguments["language"] = STT_LANGUAGE

    result = needle.transcribe(
        str(audio_path),
        **arguments
    )

    return extract_transcription(result)


# ============================================================
# MICROPHONE RECORDING WITH SILENCE DETECTION
# ============================================================

def record_utterance():

    if not AUDIO_AVAILABLE:

        raise RuntimeError(
            "Install sounddevice and soundfile first."
        )

    audio_queue = queue.Queue(maxsize=100)

    pre_roll = deque(maxlen=8)

    recorded_blocks = []

    speech_started = False
    silence_started = None

    started_at = time.monotonic()

    def callback(indata, frames, timing, status):

        if status:
            pass

        try:
            audio_queue.put_nowait(indata.copy())

        except queue.Full:
            pass

    print("\n[MIC] Listening. Speak now...")

    with sd.InputStream(
        device=MIC_DEVICE,
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="float32",
        blocksize=BLOCK_SIZE,
        callback=callback
    ):

        while True:

            elapsed = time.monotonic() - started_at

            if not speech_started and elapsed > RECORDING_TIMEOUT:

                return None

            if speech_started and elapsed > MAX_RECORDING_TIME:
                break

            try:

                block = audio_queue.get(timeout=1)

            except queue.Empty:
                continue

            rms = float(
                np.sqrt(np.mean(block ** 2))
            )

            if not speech_started:

                pre_roll.append(block)

                if rms >= VAD_THRESHOLD:

                    speech_started = True

                    recorded_blocks.extend(
                        list(pre_roll)
                    )

                    print("[MIC] Speech detected.")

            else:

                recorded_blocks.append(block)

                if rms < VAD_THRESHOLD:

                    if silence_started is None:
                        silence_started = time.monotonic()

                    elif (
                        time.monotonic() - silence_started
                        >= SILENCE_DURATION
                    ):

                        break

                else:

                    silence_started = None

    if not recorded_blocks:
        return None

    audio = np.concatenate(
        recorded_blocks,
        axis=0
    )

    output_path = OUTPUT_DIR / "needle_input.wav"

    sf.write(
        str(output_path),
        audio,
        SAMPLE_RATE,
        subtype="PCM_16"
    )

    return output_path


# ============================================================
# REQUEST ROUTING
# ============================================================

def is_map_request(query):

    lower = query.lower()

    keywords = [
        "translate",
        "translation",
        "directions",
        "direction",
        "route from",
        "driving route",
        "navigate",
        "nearby",
        "near me",
        "find hospitals",
        "find restaurants",
        "find pharmacies",
        "find banks",
        "find atm",
        "find petrol",
        "find universities",
        "find railway",
        "search places",
        "search for places",
        "map of",
        "places in"
    ]

    return any(
        keyword in lower
        for keyword in keywords
    )


def is_greeting(query):

    greetings = [
        "hi",
        "hello",
        "hey",
        "good morning",
        "good afternoon",
        "good evening",
        "who are you",
        "what are you"
    ]

    return query.lower().strip(" .!?") in greetings


def format_result(result):

    if isinstance(result, str):
        return result

    if isinstance(result, dict):

        return json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
            default=str
        )

    return str(result)


def ask_map_agent(query):

    if MAP_AGENT is None:

        return (
            "The maps and translation engine is unavailable. "
            "Check the installation of s22.py and its dependencies."
        )

    try:

        result = MAP_AGENT.run(
            query,
            max_steps=5,
            max_new_tokens=512,
            strict=True
        )

        return format_result(result)

    except Exception as error:

        return (
            "Maps or translation error: "
            f"{type(error).__name__}: {error}"
        )


def ask_research_engine(query):

    if not RESEARCH_AVAILABLE:

        return "The research engine ss.py is unavailable."

    try:

        return str(
            ss.handle_query(query)
        )

    except Exception as error:

        return (
            "Research error: "
            f"{type(error).__name__}: {error}"
        )


# ============================================================
# MAIN RESPONSE ENGINE
# ============================================================

def process_query(query):

    query = query.strip()

    if not query:
        return ""

    lower = query.lower()

    if lower in [
        "stop listening",
        "stop voice",
        "return to text"
    ]:

        return "__STOP_VOICE__"

    if lower in [
        "exit",
        "quit",
        "shutdown needle"
    ]:

        return "__EXIT__"

    if is_greeting(query):

        answer = (
            "Hello! I am Needle. "
            "I can help with research, translation, "
            "maps, directions, weather and calculations."
        )

    elif is_map_request(query):

        print("[ROUTER] Maps and translation engine selected.")

        answer = ask_map_agent(query)

    else:

        print("[ROUTER] Research engine selected.")

        answer = ask_research_engine(query)

    if RESEARCH_AVAILABLE:

        try:

            ss.remember(
                query,
                answer
            )

        except Exception:
            pass

    return answer


# ============================================================
# RESPONSE DISPLAY
# ============================================================

def respond(query, use_voice=True):

    print("\nYOU:")
    print(query)

    print("\nNEEDLE:")
    print("Processing...\n")

    answer = process_query(query)

    if answer == "__EXIT__":
        return False

    if answer == "__STOP_VOICE__":
        return True

    print(answer)

    if use_voice:
        speak(answer)

    print("\n" + "-" * 65)

    return True


# ============================================================
# CONTINUOUS VOICE MODE
# ============================================================

def voice_mode():

    if not AUDIO_AVAILABLE or not STT_AVAILABLE:

        print(
            "[VOICE] Install audio and Needle STT dependencies first."
        )

        return

    heading("NEEDLE CONTINUOUS VOICE MODE")

    print("Speak naturally.")
    print("Say 'stop listening' to return to text mode.")
    print("Say 'exit' to close Needle.")
    print("Press Ctrl+C to return to text mode.")

    while RUNNING:

        try:

            audio_path = record_utterance()

            if audio_path is None:
                continue

            print("[STT] Transcribing...")

            query = transcribe_audio(audio_path)

            if not query:
                print("[STT] No speech recognized.")
                continue

            print("[STT] Recognized:", query)

            if query.lower().strip() in [
                "stop listening",
                "stop voice",
                "return to text"
            ]:

                print("[VOICE] Returning to text mode.")

                break

            if query.lower().strip() in [
                "exit",
                "quit",
                "shutdown needle"
            ]:

                return False

            if not respond(query, use_voice=True):
                return False

        except KeyboardInterrupt:

            print("\n[VOICE] Returning to text mode.")

            break

        except Exception as error:

            print(
                "\n[VOICE ERROR]",
                type(error).__name__,
                error
            )

            time.sleep(0.5)

    return True


# ============================================================
# HELP
# ============================================================

def show_help():

    heading("NEEDLE CLI COMMAND GUIDE")

    print("""
GENERAL
    Type any research question directly.

RESEARCH
    research <question>
    verify <claim>
    compare <subject A> vs <subject B>
    calculate <expression>
    convert <value> <unit> to <unit>
    weather in <city>

TRANSLATION
    translate hello into Hindi
    translate good morning into Bengali
    translate namaste into English

MAPS
    find University of North Bengal
    find railway stations in Siliguri
    find hospitals in Kolkata

NEARBY
    find hospitals near me
    find restaurants near me
    find ATMs near me

DIRECTIONS
    directions from Siliguri to Darjeeling
    route from Kolkata to Durgapur

VOICE
    /voice          Start continuous microphone mode
    /listen         Record and process one voice request
    /speak on       Enable spoken responses
    /speak off      Disable spoken responses

SETTINGS
    /language auto  Automatic speech language detection
    /language en    English transcription
    /language hi    Hindi transcription
    /status         Show component status
    /help           Show this guide
    /exit           Close Needle
""")


# ============================================================
# TEXT CLI
# ============================================================

def text_mode():

    global RUNNING
    global SPEAK_RESPONSES
    global STT_LANGUAGE

    heading(APP_NAME)

    print("Needle is ready.")
    print("Type /help for commands.")
    print("Type /voice to start voice mode.")
    print("Type /exit to quit.")

    while RUNNING:

        try:

            query = input("\nYou: ").strip()

        except (KeyboardInterrupt, EOFError):

            print("\nNeedle terminated.")

            break

        if not query:
            continue

        lower = query.lower()

        if lower in ["/exit", "exit", "quit"]:

            break

        if lower in ["/help", "help"]:

            show_help()
            continue

        if lower == "/status":

            show_status()
            continue

        if lower == "/voice":

            result = voice_mode()

            if result is False:
                break

            continue

        if lower == "/listen":

            if not AUDIO_AVAILABLE or not STT_AVAILABLE:

                print("Audio or STT dependencies unavailable.")
                continue

            try:

                audio_path = record_utterance()

                if audio_path is None:
                    print("No speech detected.")
                    continue

                print("[STT] Transcribing...")

                query = transcribe_audio(audio_path)

                if not query:
                    print("No speech recognized.")
                    continue

                respond(query)

            except Exception as error:

                print("[VOICE ERROR]", error)

            continue

        if lower == "/speak on":

            SPEAK_RESPONSES = True

            print("Spoken responses enabled.")

            continue

        if lower == "/speak off":

            SPEAK_RESPONSES = False

            print("Spoken responses disabled.")

            continue

        if lower.startswith("/language "):

            language = lower.replace(
                "/language ",
                "",
                1
            ).strip()

            if language == "auto":
                STT_LANGUAGE = None
            else:
                STT_LANGUAGE = language

            print("STT language:", STT_LANGUAGE or "Automatic")

            continue

        respond(query)


# ============================================================
# STARTUP
# ============================================================

def main():

    global RUNNING

    print()
    print("=" * 65)
    print("              NEEDLE VOICE ASSISTANT")
    print("                     CLI EDITION")
    print("=" * 65)

    print("\nInitializing components...\n")

    initialize_maps()

    initialize_tts()

    show_status()

    try:

        text_mode()

    except KeyboardInterrupt:
        pass

    finally:

        RUNNING = False

        print("\nNeedle Voice CLI terminated.")


if __name__ == "__main__":

    main()
