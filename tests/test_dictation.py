"""Voice dictation with a mocked microphone and transcriber: recording and resampling, device choice and
unavailable devices, cancellation, late results after switching chats, and inserting into the draft without
sending anything. No real audio device or speech model is used."""
import threading
import time

import numpy as np
import pytest

from app import dictation
from app.controller import Controller
from app.domain import Feeling


class FakeStream:
    def __init__(self, backend, device, callback):
        self.backend, self.device, self.callback = backend, device, callback
        self.started = self.closed = False

    def start(self):
        self.started = True
        self.backend.open_streams.append(self)

    def stop(self):
        pass

    def close(self):
        self.closed = True
        self.backend.open_streams.remove(self)

    def speak(self, seconds, channels=1):
        frames = int(seconds * self.device["rate"])
        self.callback(np.full((frames, channels), 0.1, dtype="float32"))


class FakeAudio:
    def __init__(self, names=("Microphone (USB microphone)", "Microphone (HyperX QuadCast S)"), default=1,
                 rate=48000):
        self.devices = [{"name": n, "index": i, "rate": rate, "channels": 2} for i, n in enumerate(names)]
        self.default = default
        self.open_streams = []
        self.fail_open = False

    def input_devices(self):
        return list(self.devices)

    def default_name(self):
        return self.devices[self.default]["name"] if self.devices else None

    def open(self, device, callback):
        if self.fail_open:
            raise RuntimeError("device busy")
        self.last = FakeStream(self, device, callback)
        return self.last


class FakeSpeech:
    """Transcriber stand-in. `gate` holds transcription until released (to switch chats meanwhile)."""

    instances = []

    def __init__(self, models_dir):
        self.models_dir, self.device, self.model_name, self.notice = models_dir, "cpu", "small", ""
        self.engine, self.model = True, True
        self.text = "this is what I said"
        self.gate = None
        self.heard = []
        FakeSpeech.instances.append(self)

    def engine_available(self):
        return self.engine

    def installed(self):
        return self.model

    def transcribe(self, audio, token, language=None):
        self.heard.append(len(audio))
        if self.gate is not None:
            while not self.gate.wait(0.01):
                if token.cancelled:
                    from app.ollama_client import Cancelled
                    raise Cancelled()
        return self.text


def settle(ctl, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        ctl.jobs.drain()
        if ctl.jobs.pending == 0:
            ctl.jobs.drain()
            return
        time.sleep(0.01)
    raise AssertionError("background work did not finish")


class NoModel:
    def list_models(self):
        return []

    def chat(self, *a, **kw):
        raise AssertionError("dictation must never ask a model for a reply")


@pytest.fixture
def env(tmp_path):
    audio, events = FakeAudio(), []
    ctl = Controller(str(tmp_path), listener=events.append, client=NoModel(), audio=lambda: audio,
                     transcriber=FakeSpeech)
    ctl.set_settings(feeling=Feeling.READY)
    yield ctl, audio, events
    ctl.shutdown()


def kinds(events):
    return [e.kind for e in events]


# ---------------------------------------------------------------- recording

def test_recorder_mixes_to_mono_resamples_to_16k_and_releases_the_mic():
    audio = FakeAudio(rate=48000)
    rec = dictation.Recorder(audio)
    rec.start()
    audio.last.speak(1.0, channels=2)
    out = rec.stop()
    assert audio.open_streams == [] and out.dtype == np.float32 and len(out) == 16000
    assert np.allclose(out, 0.1)


def test_cancel_releases_the_mic_and_discards_audio():
    audio = FakeAudio()
    rec = dictation.Recorder(audio)
    rec.start()
    audio.last.speak(0.5)
    rec.cancel()
    assert audio.open_streams == [] and rec.chunks == []


def test_recording_stops_growing_at_the_length_limit(monkeypatch):
    monkeypatch.setattr(dictation, "MAX_SECONDS", 1)
    audio = FakeAudio(rate=16000)
    rec = dictation.Recorder(audio)
    rec.start()
    audio.last.speak(0.6)
    audio.last.speak(0.6)
    audio.last.speak(0.6)
    assert rec.full and len(rec.stop()) == int(1.2 * 16000)


def test_system_default_and_named_devices():
    audio = FakeAudio()
    assert dictation.resolve_device(audio, dictation.SYSTEM_DEFAULT)["name"] == "Microphone (HyperX QuadCast S)"
    assert dictation.resolve_device(audio, "Microphone (USB microphone)")["index"] == 0
    with pytest.raises(dictation.DeviceUnavailable) as e:
        dictation.resolve_device(audio, "Microphone (Unplugged)")
    assert "isn't connected" in str(e.value)
    with pytest.raises(dictation.DeviceUnavailable):
        dictation.resolve_device(FakeAudio(names=()), dictation.SYSTEM_DEFAULT)


def test_a_device_that_fails_to_open_is_reported_and_not_held():
    audio = FakeAudio()
    audio.fail_open = True
    with pytest.raises(dictation.DeviceUnavailable):
        dictation.Recorder(audio).start()
    assert audio.open_streams == []


def test_transcriber_without_its_model_asks_for_the_download(tmp_path):
    t = dictation.Transcriber(str(tmp_path))
    assert not t.installed()
    with pytest.raises(dictation.EngineMissing) as e:
        t.transcribe(np.zeros(16000, dtype="float32"), None)
    assert "Download the speech model" in str(e.value)


# ---------------------------------------------------------------- through the controller

def test_dictation_produces_text_and_never_sends(env):
    ctl, audio, events = env
    dictation_id = ctl.start_dictation()
    assert ctl.dictation_state() == "recording" and len(audio.open_streams) == 1
    audio.last.speak(2.0)
    ctl.stop_dictation()
    assert audio.open_streams == []                     # released on stop, before transcribing
    settle(ctl)
    done = [e for e in events if e.kind == "dictation_done"]
    assert done[-1].data == {"id": dictation_id, "text": "this is what I said"}
    assert ctl.turns() == [] and ctl.pending is None    # nothing was sent or answered
    assert ctl.dictation_state() is None


def test_selected_mic_is_saved_and_an_unplugged_one_is_reported(env, tmp_path):
    ctl, audio, _ = env
    assert ctl.mic_choice() == dictation.SYSTEM_DEFAULT
    ctl.set_mic("Microphone (USB microphone)")
    again = Controller(str(tmp_path), client=NoModel(), audio=lambda: audio, transcriber=FakeSpeech)
    assert again.mic_choice() == "Microphone (USB microphone)"            # survives a restart
    again.shutdown()
    audio.devices = audio.devices[1:]                                     # unplugged
    assert "isn't connected" in ctl.mic_problem()
    with pytest.raises(dictation.DeviceUnavailable):
        ctl.start_dictation()
    assert audio.open_streams == [] and ctl.dictation_state() is None
    ctl.set_mic("Microphone (HyperX QuadCast S)")                         # choose another one
    ctl.start_dictation()
    ctl.cancel_dictation()


def test_missing_speech_model_blocks_recording(env):
    ctl, audio, _ = env
    ctl.speech().model = False
    with pytest.raises(dictation.EngineMissing) as e:
        ctl.start_dictation()
    assert "Download speech model" in str(e.value) and audio.open_streams == []


def test_cancel_while_recording_or_transcribing_inserts_nothing(env):
    ctl, audio, events = env
    ctl.start_dictation()
    audio.last.speak(1.0)
    ctl.cancel_dictation()
    assert audio.open_streams == [] and ctl.dictation_state() is None
    speech = ctl.speech()
    speech.gate = threading.Event()
    ctl.start_dictation()
    audio.last.speak(1.0)
    ctl.stop_dictation()
    ctl.cancel_dictation()
    speech.gate.set()
    settle(ctl)
    assert "dictation_done" not in kinds(events)


def test_a_late_result_after_switching_chats_is_dropped(env):
    ctl, audio, events = env
    ctl.write_journal("First chat.")
    speech = ctl.speech()
    speech.gate = threading.Event()
    ctl.start_dictation()
    audio.last.speak(1.0)
    ctl.stop_dictation()
    ctl.new_session()                                   # switch while transcribing
    speech.gate.set()
    settle(ctl)
    assert "dictation_done" not in kinds(events) and ctl.dictation_state() is None


def test_very_short_recordings_skip_transcription(env):
    ctl, audio, events = env
    ctl.start_dictation()
    audio.last.speak(0.1)
    ctl.stop_dictation()
    settle(ctl)
    assert events[-1].kind == "dictation_done" and events[-1].data["text"] == "" and ctl.speech().heard == []


def test_only_one_dictation_at_a_time(env):
    ctl, audio, _ = env
    ctl.start_dictation()
    with pytest.raises(RuntimeError):
        ctl.start_dictation()
    ctl.cancel_dictation()


# ---------------------------------------------------------------- the composer

@pytest.fixture
def conv(env):
    import tkinter as tk
    from app.ui.app_window import AppWindow
    error = None
    for _ in range(3):
        try:
            root = tk.Tk()
            break
        except tk.TclError as e:
            error = e
    else:
        pytest.skip(f"no display for Tk: {error}")
    root.withdraw()
    ctl, audio, _ = env
    app = AppWindow(root, ctl)
    c = app.conversation
    c.audio = audio
    yield c
    root.destroy()


def finish(conv):
    settle(conv.ctl)
    conv.app.root.update()


def test_transcript_goes_in_at_the_cursor_and_keeps_edits_made_meanwhile(conv):
    conv.input.insert("1.0", "I felt  today.")
    conv.input.mark_set("insert", "1.7")                 # between "felt" and "today"
    speech = conv.ctl.speech()
    speech.text = "really calm"
    speech.gate = threading.Event()
    conv.start_dictation()
    conv.audio.last.speak(1.0)
    conv.stop_dictation()
    assert conv.mic_btn.cget("text") == "Transcribing…"
    conv.input.insert("1.0", "Hello. ")                  # edits while transcribing
    conv.input.insert("end-1c", " More later")
    speech.gate.set()
    finish(conv)
    assert conv.input.get("1.0", "end-1c") == "Hello. I felt really calm today. More later"
    assert conv.ctl.turns() == [] and conv.mic_btn.cget("text") == "Dictate"


def test_empty_draft_becomes_the_transcript(conv):
    conv.ctl.speech().text = "Dictated words"
    conv.start_dictation()
    conv.audio.last.speak(1.0)
    conv.stop_dictation()
    finish(conv)
    assert conv.input.get("1.0", "end-1c") == "Dictated words"


def test_cancel_keeps_the_draft_as_it_was(conv):
    conv.input.insert("1.0", "My draft")
    conv.start_dictation()
    assert conv.dictation_bar.winfo_manager() == "pack" and conv.mic_btn.cget("text") == "Stop dictation"
    conv.audio.last.speak(1.0)
    conv.cancel_dictation()
    finish(conv)
    assert conv.input.get("1.0", "end-1c") == "My draft" and conv.dictation_bar.winfo_manager() == ""
    assert conv.audio.open_streams == []


def test_unavailable_mic_is_announced_without_recording(conv):
    conv.ctl.set_mic("Microphone (Unplugged)")
    conv.start_dictation()
    assert "isn't connected" in conv.status_lbl.cget("text") and conv.ctl.dictation_state() is None
