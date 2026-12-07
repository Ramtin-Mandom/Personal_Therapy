"""Local voice dictation: microphone capture and on-device speech recognition.

Recording uses PortAudio through `sounddevice`, on the Windows WASAPI devices (they carry full device names).
Audio stays in memory: no temporary files, nothing leaves the computer, and the microphone is released as soon
as recording stops or is cancelled. Transcription uses faster-whisper (Whisper on CTranslate2), a dedicated
speech recognizer: the local chat model (qwen3.5:9b) is text and vision only and can't take audio.

The default is the multilingual Whisper "small" model in int8 on the CPU, so dictation works while the chat
model fills the GPU (a 3060 Ti's 8 GB). Its files (about 480 MB) are a one-time download the user starts in
Settings; after that dictation works offline (`local_files_only`). The GPU can be chosen instead when the CUDA
libraries are present; if loading there fails, the CPU is used.

Audio and transcripts are never logged. A selected microphone is remembered by name, because device numbers
change when devices are plugged in or out.
"""
import os
import threading
import time

SAMPLE_RATE = 16000           # what Whisper expects
MAX_SECONDS = 300             # a recording stops itself after five minutes
MIN_SECONDS = 0.3
DEFAULT_MODEL = "small"
MODEL_SIZES_MB = {"base": 145, "small": 485, "medium": 1530}
SYSTEM_DEFAULT = ""           # stored when "System default" is chosen


class DictationError(Exception):
    pass


class DeviceUnavailable(DictationError):
    """The chosen microphone isn't connected, or no microphone is available."""


class EngineMissing(DictationError):
    """The speech recognizer or its model isn't installed."""


# ---------------------------------------------------------------- devices and recording

class SoundDeviceBackend:
    """The real microphone layer. Kept small so tests can replace it."""

    def __init__(self):
        import sounddevice
        self.sd = sounddevice

    def _api(self):
        apis = self.sd.query_hostapis()
        wasapi = next((i for i, a in enumerate(apis) if "WASAPI" in a["name"]), None)
        return wasapi if wasapi is not None else self.sd.default.hostapi

    def input_devices(self):
        """[{"name", "index", "rate", "channels"}] for the host API in use, named as Windows names them."""
        api = self._api()
        out, seen = [], set()
        for i, d in enumerate(self.sd.query_devices()):
            if d["hostapi"] == api and d["max_input_channels"] > 0 and d["name"] not in seen:
                seen.add(d["name"])
                out.append({"name": d["name"], "index": i, "rate": int(d["default_samplerate"]),
                            "channels": int(d["max_input_channels"])})
        return out

    def default_name(self):
        index = self.sd.query_hostapis(self._api())["default_input_device"]
        return self.sd.query_devices(index)["name"] if index is not None and index >= 0 else None

    def open(self, device, callback):
        return self.sd.InputStream(device=device["index"], samplerate=device["rate"], channels=device["channels"],
                                   dtype="float32", callback=lambda data, frames, t, status: callback(data))


def resolve_device(backend, name):
    """The device to record from: the one named `name`, or the system default for SYSTEM_DEFAULT."""
    devices = backend.input_devices()
    if not devices:
        raise DeviceUnavailable("No microphone is connected.")
    if name == SYSTEM_DEFAULT:
        wanted = backend.default_name()
        found = next((d for d in devices if d["name"] == wanted), None)
        return found or devices[0]
    found = next((d for d in devices if d["name"] == name), None)
    if found is None:
        raise DeviceUnavailable(f"“{name}” isn't connected. Choose another microphone in Settings → Dictation.")
    return found


class Recorder:
    """One recording. `start` opens the microphone; `stop` and `cancel` close it at once."""

    def __init__(self, backend, device_name=SYSTEM_DEFAULT):
        self.backend = backend
        self.device_name = device_name
        self.stream = None
        self.chunks = []
        self.frames = 0
        self.rate = SAMPLE_RATE
        self.started = None
        self.full = False
        self._lock = threading.Lock()

    def start(self):
        device = resolve_device(self.backend, self.device_name)
        self.rate = device["rate"]
        try:
            self.stream = self.backend.open(device, self._take)
            self.stream.start()
        except Exception as e:  # noqa: BLE001 - PortAudio raises its own types; the device is unusable either way
            self._close()
            raise DeviceUnavailable(f"“{device['name']}” couldn't be opened. It may be in use or unplugged.") from e
        self.started = time.monotonic()

    def _take(self, data):
        with self._lock:
            if self.full or self.stream is None:
                return
            mono = data.mean(axis=1) if getattr(data, "ndim", 1) > 1 else data
            self.chunks.append(mono.astype("float32", copy=True))
            self.frames += len(mono)
            if self.frames >= MAX_SECONDS * self.rate:
                self.full = True

    def elapsed(self):
        return 0.0 if self.started is None else time.monotonic() - self.started

    def _close(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

    def stop(self):
        """Closes the microphone and returns the audio as 16 kHz mono float32 (a numpy array)."""
        self._close()
        with self._lock:
            chunks, self.chunks = self.chunks, []
        return to_16k(chunks, self.rate)

    def cancel(self):
        self._close()
        with self._lock:
            self.chunks = []


def to_16k(chunks, rate):
    import numpy as np
    if not chunks:
        return np.zeros(0, dtype="float32")
    audio = np.concatenate(chunks).astype("float32")
    if rate == SAMPLE_RATE or len(audio) == 0:
        return audio
    n = int(round(len(audio) * SAMPLE_RATE / rate))
    return np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype("float32")


# ---------------------------------------------------------------- transcription

class Transcriber:
    def __init__(self, models_dir, model=DEFAULT_MODEL, device="cpu"):
        self.models_dir = models_dir
        self.model_name = model
        self.device = device
        self._model = None
        self._loaded = None
        self.notice = ""

    @property
    def model_path(self):
        return os.path.join(self.models_dir, f"faster-whisper-{self.model_name}")

    def engine_available(self):
        try:
            import faster_whisper  # noqa: F401
            return True
        except Exception:  # noqa: BLE001 - a broken install is as unusable as a missing one
            return False

    def installed(self):
        return os.path.isfile(os.path.join(self.model_path, "model.bin"))

    def install(self):
        """One-time download of the model files from Hugging Face (Systran/faster-whisper-<model>)."""
        if not self.engine_available():
            raise EngineMissing("The speech recognizer (faster-whisper) isn't installed with this copy of the app.")
        from faster_whisper.utils import download_model
        os.makedirs(self.model_path, exist_ok=True)
        download_model(self.model_name, output_dir=self.model_path)
        if not self.installed():
            raise EngineMissing("The speech model download didn't complete. Try again.")

    def _load(self):
        if self._model is not None and self._loaded == self.device:
            return self._model
        from faster_whisper import WhisperModel
        threads = max(2, (os.cpu_count() or 4) // 2)
        if self.device == "cuda":
            try:
                self._model = WhisperModel(self.model_path, device="cuda", compute_type="int8_float16",
                                           local_files_only=True)
                self._loaded, self.notice = "cuda", ""
                return self._model
            except Exception:  # noqa: BLE001 - missing CUDA libraries or no free GPU memory
                self.notice = "The GPU couldn't be used for dictation, so it runs on the CPU."
        self._model = WhisperModel(self.model_path, device="cpu", compute_type="int8", cpu_threads=threads,
                                   local_files_only=True)
        self._loaded = self.device
        return self._model

    def transcribe(self, audio, token, language=None):
        """Text for 16 kHz mono audio. Checks `token` between segments (raises Cancelled)."""
        from app.ollama_client import Cancelled
        if not self.installed():
            raise EngineMissing("Download the speech model in Settings → Dictation first.")
        model = self._load()
        segments, _info = model.transcribe(audio, language=language or None, vad_filter=True, beam_size=5,
                                           condition_on_previous_text=False)
        parts = []
        for seg in segments:
            if token is not None and token.cancelled:
                raise Cancelled()
            parts.append(seg.text.strip())
        return " ".join(p for p in parts if p).strip()
