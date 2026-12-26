from io import BytesIO
import wave

from app.audio import text_to_speech


def test_piper_voice_model_is_loaded_once_and_reused(tmp_path, monkeypatch):
    model_path = tmp_path / "voice.onnx"
    model_path.touch()
    loads = []
    voice = object()

    class FakePiperVoice:
        @staticmethod
        def load(path):
            loads.append(path)
            return voice

    monkeypatch.setattr(text_to_speech, "VOICE_MODEL", model_path)
    monkeypatch.setattr(text_to_speech, "PiperVoice", FakePiperVoice)
    monkeypatch.setattr(text_to_speech, "_voice", None)

    assert text_to_speech.get_voice() is voice
    assert text_to_speech.get_voice() is voice
    assert loads == [str(model_path)]


def test_speak_decodes_audio_from_memory_and_preserves_saved_wav(
    tmp_path, monkeypatch
):
    output_path = tmp_path / "response.wav"
    decoded_sources = []
    played = []

    class FakeVoice:
        def synthesize_wav(self, text, wav_file):
            wav_file.setframerate(16000)
            wav_file.setsampwidth(2)
            wav_file.setnchannels(1)
            wav_file.writeframes(b"\x00\x00" * 4)

    monkeypatch.setattr(text_to_speech, "OUTPUT_PATH", output_path)
    monkeypatch.setattr(text_to_speech, "_voice", FakeVoice())

    def read_audio(source, dtype):
        decoded_sources.append(source)
        assert dtype == "float32"
        return [0.0, 0.0], 16000

    monkeypatch.setattr(text_to_speech.sf, "read", read_audio)
    monkeypatch.setattr(
        text_to_speech.sd,
        "play",
        lambda audio, sample_rate: played.append((audio, sample_rate)),
    )
    monkeypatch.setattr(text_to_speech.sd, "wait", lambda: None)

    assert text_to_speech.speak("Hello Jarvis") == output_path
    assert output_path.is_file()
    assert isinstance(decoded_sources[0], BytesIO)
    assert played == [([0.0, 0.0], 16000)]

    with wave.open(str(output_path), "rb") as wav_file:
        assert wav_file.getnframes() == 4
