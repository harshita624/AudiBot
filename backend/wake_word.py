"""
wake_word.py
Listens for the wake phrase "hey shift" using Vosk (fully offline, no API key).
When detected, opens the microphone for a follow-up utterance, sends it to the
/voice endpoint, and speaks the reply with pyttsx3.

Dependencies:
    pip install vosk sounddevice pyttsx3 requests

Vosk model (small English, ~40 MB):
    https://alphacephei.com/vosk/models  →  vosk-model-small-en-us-0.15
    Unzip to: ./vosk-model-small-en-us-0.15/

Usage:
    python wake_word.py --session my-session --server http://localhost:8000 --token <JWT>
"""

import argparse
import json
import logging
import queue
import sys
import threading
import time
from pathlib import Path

import requests
import sounddevice as sd
import pyttsx3
from vosk import Model, KaldiRecognizer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────
# CONFIG
# ──────────────────────────────────────────────────────────────

WAKE_PHRASE       = "hey shift"
SAMPLE_RATE       = 16000
BLOCK_SIZE        = 8000          # frames per audio block
LISTEN_TIMEOUT_S  = 6             # seconds to record after wake word
MODEL_PATH        = "vosk-model-small-en-us-0.15"
DEFAULT_SERVER    = "http://localhost:8000"

# ──────────────────────────────────────────────────────────────
# TTS ENGINE
# ──────────────────────────────────────────────────────────────

_tts_engine = pyttsx3.init()
_tts_engine.setProperty("rate", 165)

def speak(text: str):
    """Speak text synchronously."""
    try:
        _tts_engine.say(text)
        _tts_engine.runAndWait()
    except Exception as e:
        logger.error(f"TTS error: {e}")


# ──────────────────────────────────────────────────────────────
# AUDIO CAPTURE
# ──────────────────────────────────────────────────────────────

_audio_queue: queue.Queue = queue.Queue()

def _audio_callback(indata, frames, time_info, status):
    if status:
        logger.warning(f"Audio stream status: {status}")
    _audio_queue.put(bytes(indata))


# ──────────────────────────────────────────────────────────────
# SERVER CALL
# ──────────────────────────────────────────────────────────────

def send_to_server(
    text: str,
    server: str,
    session_id: str,
    token: str,
    latitude: float = None,
    longitude: float = None
) -> str:
    """POST the transcribed text to /voice and return the reply string."""
    url     = f"{server}/voice"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    payload = {
        "text":       text,
        "session_id": session_id,
        "latitude":   latitude,
        "longitude":  longitude
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        return resp.json().get("reply", "I didn't get a response.")
    except requests.exceptions.ConnectionError:
        return "I can't reach the server right now."
    except Exception as e:
        logger.error(f"Server call failed: {e}")
        return "Something went wrong."


# ──────────────────────────────────────────────────────────────
# LISTEN FOR COMMAND (after wake word)
# ──────────────────────────────────────────────────────────────

def listen_for_command(recognizer: KaldiRecognizer, timeout: float = LISTEN_TIMEOUT_S) -> str:
    """
    Records audio for up to `timeout` seconds and returns the transcription.
    Stops early if silence is detected (no new words for 1.5 s).
    """
    logger.info("Listening for command...")
    deadline      = time.time() + timeout
    last_word_t   = time.time()
    partial_prev  = ""
    result_text   = ""

    while time.time() < deadline:
        try:
            data = _audio_queue.get(timeout=0.5)
        except queue.Empty:
            continue

        if recognizer.AcceptWaveform(data):
            result = json.loads(recognizer.Result())
            text   = result.get("text", "").strip()
            if text:
                result_text  = text
                last_word_t  = time.time()
        else:
            partial = json.loads(recognizer.PartialResult()).get("partial", "").strip()
            if partial and partial != partial_prev:
                last_word_t  = time.time()
                partial_prev = partial

        # Stop early after 1.5 s of silence if we already have something
        if result_text and (time.time() - last_word_t) > 1.5:
            break

    # Flush final result
    final = json.loads(recognizer.FinalResult()).get("text", "").strip()
    return final or result_text


# ──────────────────────────────────────────────────────────────
# MAIN LOOP
# ──────────────────────────────────────────────────────────────

def run(server: str, session_id: str, token: str, latitude: float, longitude: float):
    model_path = Path(MODEL_PATH)
    if not model_path.exists():
        logger.error(
            f"Vosk model not found at '{MODEL_PATH}'.\n"
            "Download from https://alphacephei.com/vosk/models and unzip here."
        )
        sys.exit(1)

    logger.info("Loading Vosk model…")
    model = Model(str(model_path))

    # Two recognisers: one always-on for wake word (small grammar),
    # one full-vocab for the follow-up command.
    wake_recognizer   = KaldiRecognizer(model, SAMPLE_RATE, json.dumps(["hey shift", "[unk]"]))
    command_recognizer = KaldiRecognizer(model, SAMPLE_RATE)

    logger.info(f'Wake word active — say "{WAKE_PHRASE}" to activate Hey Shift.')

    with sd.RawInputStream(
        samplerate=SAMPLE_RATE,
        blocksize=BLOCK_SIZE,
        dtype="int16",
        channels=1,
        callback=_audio_callback
    ):
        while True:
            try:
                data = _audio_queue.get(timeout=1)
            except queue.Empty:
                continue

            if not wake_recognizer.AcceptWaveform(data):
                partial = json.loads(wake_recognizer.PartialResult()).get("partial", "")
                if WAKE_PHRASE in partial.lower():
                    # Drain the queue so stale audio doesn't bleed into the command
                    while not _audio_queue.empty():
                        _audio_queue.get_nowait()

                    logger.info("Wake word detected!")
                    speak("Hey, I'm listening.")

                    command_recognizer.Reset()
                    command = listen_for_command(command_recognizer)

                    if command:
                        logger.info(f"Command: {command!r}")
                        reply = send_to_server(
                            text=command,
                            server=server,
                            session_id=session_id,
                            token=token,
                            latitude=latitude,
                            longitude=longitude
                        )
                        logger.info(f"Reply: {reply!r}")
                        speak(reply)
                    else:
                        speak("I didn't catch that. Try again after saying Hey Shift.")

                    # Reset wake recogniser for next round
                    wake_recognizer.Reset()
                    logger.info(f'Listening for "{WAKE_PHRASE}" again…')

            else:
                # Full result from wake recogniser — reset for next detection
                wake_recognizer.Reset()


# ──────────────────────────────────────────────────────────────
# ENTRY POINT
# ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Hey Shift — wake word listener")
    parser.add_argument("--server",     default=DEFAULT_SERVER, help="AudiBot server URL")
    parser.add_argument("--session",    default="default",      help="Session ID")
    parser.add_argument("--token",      default="",             help="JWT Bearer token")
    parser.add_argument("--lat",        type=float, default=None, help="Latitude")
    parser.add_argument("--lon",        type=float, default=None, help="Longitude")
    args = parser.parse_args()

    run(
        server=args.server,
        session_id=args.session,
        token=args.token,
        latitude=args.lat,
        longitude=args.lon
    )