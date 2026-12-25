
from dotenv import load_dotenv

from app.assistant import run_voice_assistant_loop


def main() -> None:
    load_dotenv()

    try:
        run_voice_assistant_loop(duration=5)

    except KeyboardInterrupt:
        print("\nJarvis stopped.")

    except Exception as error:
        print(f"\nJarvis encountered an error: {error}")


if __name__ == "__main__":
    main()
