
from dotenv import load_dotenv


def main() -> None:
    load_dotenv()

    try:
        from app.assistant import run_voice_assistant_loop

        run_voice_assistant_loop(duration=5)

    except KeyboardInterrupt:
        print("\nJarvis stopped.")

    except Exception as error:
        print(f"\nJarvis encountered an error: {error}")


if __name__ == "__main__":
    main()
