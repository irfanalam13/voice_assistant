from types import SimpleNamespace

import numpy as np
import pytest

from app.audio import recorder


def pcm_frame(marker: int) -> bytes:
    return np.full(recorder.FRAME_SAMPLES, marker, dtype=np.int16).tobytes()


class FakeStream:
    def __init__(self, frames, clock=None):
        self.frames = list(frames)
        self.closed = False
        self.clock = clock

    def read(self, frames):
        assert frames == recorder.FRAME_SAMPLES
        marker = self.frames.pop(0)
        if self.clock is not None:
            self.clock.advance()
        return (
            np.frombuffer(pcm_frame(marker), dtype=np.int16).reshape(-1, 1),
            False,
        )

    def close(self):
        self.closed = True


class MarkerVad:
    def is_speech(self, frame, sample_rate):
        assert sample_rate == recorder.SAMPLE_RATE
        return int(np.frombuffer(frame, dtype=np.int16)[0]) == 1


class FrameClock:
    def __init__(self, frame_seconds=0.03):
        self.elapsed = 0.0
        self.frame_seconds = frame_seconds

    def now(self):
        return self.elapsed

    def advance(self):
        self.elapsed += self.frame_seconds


def frame_clock():
    return FrameClock()


def settings(**overrides):
    values = {
        "vad_enabled": True,
        "vad_mode": 2,
        "silence_duration_ms": 30,
        "max_recording_seconds": 30,
        "wait_for_speech_seconds": 10,
        "pre_roll_ms": 90,
        "min_speech_ms": 30,
    }
    values.update(overrides)
    return recorder.AudioSettings(**values)


def test_speech_start_is_captured_and_pre_roll_is_preserved(tmp_path):
    clock = frame_clock()
    stream = FakeStream([7, 8, 1, 1, 0], clock)
    output = tmp_path / "capture.wav"

    captured, _ = recorder._capture_until_silence(
        stream,
        MarkerVad(),
        settings(pre_roll_ms=60, silence_duration_ms=30),
        output,
        monotonic=clock.now,
    )

    assert captured == output
    audio, sample_rate = recorder.sf.read(output, dtype="int16")
    assert sample_rate == recorder.SAMPLE_RATE
    frames = [
        int(np.frombuffer(frame.tobytes(), dtype=np.int16)[0])
        for frame in np.split(audio, len(audio) // recorder.FRAME_SAMPLES)
    ]
    assert frames == [7, 8, 1, 1, 0]


def test_silence_before_speech_does_not_create_recording(tmp_path):
    clock = frame_clock()
    stream = FakeStream([0, 0, 1, 0], clock)
    output = tmp_path / "capture.wav"

    with pytest.raises(recorder.NoSpeechError):
        recorder._capture_until_silence(
            stream,
            MarkerVad(),
            settings(wait_for_speech_seconds=0.06),
            output,
            monotonic=clock.now,
        )

    assert not output.exists()


def test_short_pause_does_not_end_sentence(tmp_path):
    clock = frame_clock()
    stream = FakeStream([1, 0, 0, 1, 0, 0, 0], clock)
    output = tmp_path / "pause.wav"

    recorder._capture_until_silence(
        stream,
        MarkerVad(),
        settings(silence_duration_ms=90, min_speech_ms=60),
        output,
        monotonic=clock.now,
    )

    audio, sample_rate = recorder.sf.read(output, dtype="int16")
    assert sample_rate == recorder.SAMPLE_RATE
    frame_markers = [
        int(np.unique(frame)[0])
        for frame in np.split(audio, len(audio) // recorder.FRAME_SAMPLES)
    ]
    assert frame_markers == [1, 0, 0, 1, 0, 0, 0]


def test_trailing_silence_ends_capture(tmp_path):
    clock = frame_clock()
    stream = FakeStream([1, 0], clock)

    recorder._capture_until_silence(
        stream,
        MarkerVad(),
        settings(silence_duration_ms=30),
        tmp_path / "trailing.wav",
        monotonic=clock.now,
    )

    assert stream.frames == []


def test_maximum_duration_is_enforced(tmp_path):
    clock = frame_clock()
    stream = FakeStream([1] * 100, clock)
    settings_under_test = settings(max_recording_seconds=1)

    captured, timings = recorder._capture_until_silence(
        stream,
        MarkerVad(),
        settings_under_test,
        tmp_path / "maximum.wav",
        monotonic=clock.now,
    )

    assert captured.is_file()
    recorded_duration = timings["recorded_frames"] * 0.03
    assert abs(recorded_duration - settings_under_test.max_recording_seconds) <= 0.03


def test_wait_for_speech_timeout_is_enforced(tmp_path):
    clock = frame_clock()
    stream = FakeStream([0] * 100, clock)

    with pytest.raises(recorder.NoSpeechError, match="wait timeout"):
        recorder._capture_until_silence(
            stream,
            MarkerVad(),
            settings(wait_for_speech_seconds=1),
            tmp_path / "waiting.wav",
            monotonic=clock.now,
        )


def test_too_short_speech_is_rejected(tmp_path):
    clock = frame_clock()
    stream = FakeStream([1, 0], clock)

    with pytest.raises(recorder.NoSpeechError, match="too short"):
        recorder._capture_until_silence(
            stream,
            MarkerVad(),
            settings(min_speech_ms=60, silence_duration_ms=30),
            tmp_path / "short.wav",
            monotonic=clock.now,
        )


@pytest.mark.parametrize(
    "environment",
    [
        {"AUDIO_VAD_MODE": "4"},
        {"AUDIO_SILENCE_DURATION_MS": "31"},
        {"AUDIO_MAX_RECORDING_SECONDS": "0"},
        {"AUDIO_WAIT_FOR_SPEECH_SECONDS": "0"},
        {"AUDIO_PRE_ROLL_MS": "31"},
        {"AUDIO_MIN_SPEECH_MS": "not-a-number"},
        {"AUDIO_VAD_ENABLED": "sometimes"},
    ],
)
def test_invalid_audio_settings_are_rejected(environment):
    with pytest.raises(ValueError):
        recorder.AudioSettings.from_environment(environment)


def test_microphone_stream_is_closed_when_capture_fails(monkeypatch):
    stream = FakeStream([])

    class EmptyStream:
        def start(self):
            pass

        def read(self, frames):
            raise RuntimeError("microphone failed")

        def close(self):
            stream.closed = True

    fake_stream = EmptyStream()
    monkeypatch.setattr(recorder.sd, "InputStream", lambda **kwargs: fake_stream)

    with pytest.raises(RuntimeError, match="microphone failed"):
        recorder.record_until_silence("/tmp/should-not-write.wav")

    assert stream.closed


def test_record_until_silence_is_interrupted_and_closed(monkeypatch):
    fake_stream = SimpleNamespace(
        start=lambda: None,
        read=lambda *args: (_ for _ in ()).throw(
            KeyboardInterrupt()
        ),
        close=lambda: setattr(fake_stream, "closed", True),
    )

    monkeypatch.setattr(
        recorder.sd,
        "InputStream",
        lambda **kwargs: fake_stream,
    )

    with pytest.raises(KeyboardInterrupt):
        recorder.record_until_silence("/tmp/interrupted.wav")

    assert fake_stream.closed


def test_fixed_duration_recording_remains_compatible(monkeypatch, tmp_path):
    monkeypatch.setattr(
        recorder.sd,
        "rec",
        lambda frames, samplerate, channels, dtype: np.zeros(
            (frames, channels), dtype=np.int16
        ),
    )
    monkeypatch.setattr(recorder.sd, "wait", lambda: None)
    output = tmp_path / "fixed.wav"

    assert recorder.record_audio(output, duration=1) == output
    assert output.is_file()
