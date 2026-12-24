
from app.audio.text_to_speech import speak


def main():
    print("========== JARVIS TEXT TO SPEECH ==========")

    text = (
        "Hello! I am Jarvis, your personal AI assistant. "
        "My voice system is now working."
    )

    audio_path = speak(text)

    print(f"Audio saved successfully: {audio_path}")


if __name__ == "__main__":
    main()
