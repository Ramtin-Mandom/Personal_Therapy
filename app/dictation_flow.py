"""Controller part: voice dictation (app/dictation.py).

Dictation only ever produces text for the composer: it never sends, never asks a model to reply and never
touches Slack. `start_dictation` opens the microphone; `stop_dictation` closes it at once and transcribes in the
background; the result (`dictation_done`) carries the dictation's ID and is delivered only while the user is
still on the session where it started. `cancel_dictation` closes the microphone or abandons the transcription,
and the draft stays as it was. Audio exists only in memory for one dictation.
"""
import os
import uuid

from app import dictation


class DictationMixin:
    # ------------------------------------------------------------------ microphones
    def mic_devices(self):
        """Names of the connected microphones (without "System default"). Empty when audio is unavailable."""
        try:
            return [d["name"] for d in self.audio().input_devices()]
        except Exception:  # noqa: BLE001 - no audio subsystem or a driver error: offer nothing to pick
            return []

    def mic_choice(self):
        return self.pref("mic_device")

    def set_mic(self, name):
        self.set_pref("mic_device", name or dictation.SYSTEM_DEFAULT)

    def mic_problem(self):
        """Why recording can't start with the chosen microphone, or ""."""
        devices = self.mic_devices()
        if not devices:
            return "No microphone is connected."
        choice = self.mic_choice()
        if choice != dictation.SYSTEM_DEFAULT and choice not in devices:
            return f"“{choice}” isn't connected. Choose another microphone in Settings → Dictation."
        return ""

    # ------------------------------------------------------------------ speech model
    def speech(self):
        """The transcriber for the current settings (created once; device changes apply on next use)."""
        if self._speech is None:
            self._speech = self.transcriber_factory(os.path.join(self.data_dir, "speech-models"))
        self._speech.device = self.pref("dictation_device") or "cpu"
        return self._speech

    def speech_status(self):
        """{"engine": bool, "installed": bool, "model", "size_mb", "device"} for Settings."""
        s = self.speech()
        return {"engine": s.engine_available(), "installed": s.engine_available() and s.installed(),
                "model": s.model_name, "size_mb": dictation.MODEL_SIZES_MB.get(s.model_name),
                "device": s.device, "notice": s.notice}

    def install_speech_model(self):
        """The one-time model download, in the background (events speech_installed / speech_install_failed)."""
        if self.speech_install is not None:
            raise RuntimeError("The speech model is already downloading.")
        s = self.speech()

        def done(_):
            self.speech_install = None
            self.listener(self._event("speech_installed"))

        def failed(exc):
            self.speech_install = None
            message = str(exc) if isinstance(exc, dictation.DictationError) else \
                "The download didn't finish. Check the internet connection and try again."
            self.listener(self._event("speech_install_failed", data={"message": message}))

        self.speech_install = self.jobs.submit(lambda token: s.install(), done, failed)

    # ------------------------------------------------------------------ one dictation
    def dictation_state(self):
        return self.dictation["state"] if self.dictation else None

    def dictation_elapsed(self):
        d = self.dictation
        return d["rec"].elapsed() if d and d.get("rec") else 0.0

    def dictation_full(self):
        """True when the recording reached its length limit (the UI then stops it)."""
        d = self.dictation
        return bool(d and d.get("rec") and d["rec"].full)

    def start_dictation(self):
        """Opens the microphone. Raises EngineMissing or DeviceUnavailable (nothing is recorded then)."""
        if self.dictation is not None:
            raise RuntimeError("Dictation is already running.")
        s = self.speech()
        if not s.engine_available():
            raise dictation.EngineMissing("Dictation isn't available in this copy of the app.")
        if not s.installed():
            raise dictation.EngineMissing("Dictation needs its speech model first: Settings → Dictation → "
                                          "Download speech model (one time, then it works offline).")
        problem = self.mic_problem()
        if problem:
            raise dictation.DeviceUnavailable(problem)
        rec = dictation.Recorder(self.audio(), self.mic_choice())
        rec.start()
        self.dictation = {"id": uuid.uuid4().hex, "key": self.current, "state": "recording", "rec": rec}
        return self.dictation["id"]

    def stop_dictation(self):
        """Closes the microphone and starts transcribing. Returns the dictation ID."""
        d = self.dictation
        if d is None or d["state"] != "recording":
            raise RuntimeError("Dictation isn't recording.")
        audio = d["rec"].stop()
        d["rec"], d["state"] = None, "transcribing"
        if len(audio) < dictation.MIN_SECONDS * dictation.SAMPLE_RATE:
            self.dictation = None
            self.listener(self._event("dictation_done", data={"id": d["id"], "text": ""}))
            return d["id"]
        s, language = self.speech(), self.pref("dictation_language") or None
        box = [audio]

        def work(token):
            try:
                return s.transcribe(box[0], token, language)
            finally:
                box[0] = None                      # the audio is dropped as soon as it has been read

        def done(text):
            if self.dictation is not d:
                return                             # cancelled meanwhile
            self.dictation = None
            if d["key"] is not self.current:
                return                             # the user moved to another session: never insert there
            self.listener(self._event("dictation_done", self.current.id, {"id": d["id"], "text": text or ""}))

        def failed(exc):
            if self.dictation is d:
                self.dictation = None
                message = str(exc) if isinstance(exc, dictation.DictationError) else \
                    "The speech couldn't be transcribed. Your draft wasn't changed."
                self.listener(self._event("dictation_failed", data={"id": d["id"], "message": message}))

        def cancelled():
            if self.dictation is d:
                self.dictation = None

        d["token"] = self.jobs.submit(work, done, failed, cancelled)
        return d["id"]

    def cancel_dictation(self):
        """Stops recording or transcribing and throws the audio away. The draft isn't touched."""
        d, self.dictation = self.dictation, None
        if d is None:
            return
        if d.get("rec") is not None:
            d["rec"].cancel()
        if d.get("token") is not None:
            d["token"].cancel()
