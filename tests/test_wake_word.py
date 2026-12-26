from types import SimpleNamespace

import numpy as np
import pytest

from app.audio.wake_word import (
    FRAME_SAMPLES,
    WakeWordDetector,
    WakeWordError,
    WakeWordSettings,
)


class FakeStream:
    def __init__(self, batches):
        self.batches = list(batches)
        self.started = False
        self.closed = False

    def start(self):
        self.started = True

    def read(self, frames):
        assert frames == FRAME_SAMPLES
        batch = self.batches.pop(0)
        return np.full((frames, 1), batch, dtype=np.int16), False

    def close(self):
        self.closed = True


class FakeModel:
    def __init__(self, scores):
        self.scores = list(scores)

    def predict(self, audio):
        return {"irru": self.scores.pop(0)}


def test_wake_word_settings_validate_irru(tmp_path):
    model = tmp_path / "irru.onnx"
    model.touch()
    settings = WakeWordSettings.from_environment({
        "IRRU_WAKE_WORD": "irru",
        "IRRU_WAKE_WORD_MODEL_PATH": str(model),
        "IRRU_WAKE_WORD_THRESHOLD": "0.75",
        "IRRU_WAKE_WORD_COOLDOWN_SECONDS": "3",
        "IRRU_WAKE_WORD_DEVICE": "cpu",
    })

    assert settings.wake_word == "irru"
    assert settings.threshold == 0.75
    assert settings.cooldown_seconds == 3.0
    assert settings.model_path == model


@pytest.mark.parametrize(
    "environment",
    [
        {"IRRU_WAKE_WORD": "hey"},
        {"IRRU_WAKE_WORD_DEVICE": "cuda"},
        {"IRRU_WAKE_WORD_THRESHOLD": "1.1"},
        {"IRRU_WAKE_WORD_COOLDOWN_SECONDS": "-1"},
        {"IRRU_WAKE_WORD_ENABLED": "sometimes"},
    ],
)
def test_invalid_wake_word_configuration(environment):
    with pytest.raises(ValueError):
        WakeWordSettings.from_environment(environment)


def test_model_loading_failure(tmp_path):
    detector = WakeWordDetector(
        WakeWordSettings(
            model_path=tmp_path / "missing.onnx",
        ),
    )
    with pytest.raises(WakeWordError, match="not found"):
        detector.load()


def test_model_factory_failure(tmp_path):
    model_path = tmp_path / "irru.onnx"
    model_path.touch()

    def fail(*args, **kwargs):
        raise RuntimeError("bad model")

    detector = WakeWordDetector(
        WakeWordSettings(model_path=model_path),
        model_factory=fail,
    )
    with pytest.raises(WakeWordError, match="Could not load"):
        detector.load()


def test_wake_detection_event_and_resource_cleanup(tmp_path, monkeypatch):
    model_path = tmp_path / "irru.onnx"
    model_path.touch()
    stream = FakeStream([0])
    detector = WakeWordDetector(
        WakeWordSettings(model_path=model_path, threshold=0.5),
        model_factory=lambda **kwargs: FakeModel([0.9]),
        input_stream_factory=lambda **kwargs: stream,
    )
    detector.load()

    assert detector.listen() is True
    assert stream.started
    assert stream.closed


def test_no_wake_detection_and_shutdown_cleanup(tmp_path):
    model_path = tmp_path / "irru.onnx"
    model_path.touch()
    stream = FakeStream([0])
    detector = WakeWordDetector(
        WakeWordSettings(model_path=model_path),
        model_factory=lambda **kwargs: FakeModel([0.1]),
        input_stream_factory=lambda **kwargs: stream,
    )
    detector.load()

    shutdown = SimpleNamespace(is_set=lambda: True)
    assert detector.listen(shutdown) is False
    assert stream.closed


def test_cooldown_prevents_repeated_detection(tmp_path):
    model_path = tmp_path / "irru.onnx"
    model_path.touch()
    detector = WakeWordDetector(
        WakeWordSettings(
            model_path=model_path,
            threshold=0.5,
            cooldown_seconds=2.0,
        )
    )
    detector.last_detection_at = 10.0

    assert detector._cooldown_elapsed(11.0) is False
    assert detector._cooldown_elapsed(12.0) is True
