
def simple_tokenizer(text: str) -> list[str]:
    """
    A very basic educational tokenizer.
    Splits text using whitespace.
    This is NOT a production LLM tokenizer.
    """
    return text.split()


def main():
    sentence = "I am learning AI agent engineering."

    tokens = simple_tokenizer(sentence)

    print("Original text:", sentence)
    print("Tokens:", tokens)
    print("Number of tokens:", len(tokens))

    print("\nToken IDs (illustrative):")

    for token_id, token in enumerate(tokens):
        print(f"{token} -> {token_id}")


if __name__ == "__main__":
    main()
