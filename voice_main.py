
from dotenv import load_dotenv

from app.assistant import run_voice_assistant


def main():
    load_dotenv()

    try:
        run_voice_assistant(duration=5)

    except KeyboardInterrupt:
        print("\nJarvis stopped.")

    except Exception as error:
        print(f"\nJarvis encountered an error: {error}")


if __name__ == "__main__":
    main()
