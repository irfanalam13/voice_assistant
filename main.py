from dotenv import load_dotenv

from app.llm import generate_response


def main():
    load_dotenv()

    print("=" * 50)
    print("MY FIRST LLM APPLICATION")
    print("=" * 50)

    prompt = input("\nAsk something: ")

    try:
        response = generate_response(prompt)

        print("\nAI RESPONSE:")
        print(response)

    except Exception as error:
        print(f"\nError: {error}")


if __name__ == "__main__":
    main()

