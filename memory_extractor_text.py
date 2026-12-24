
from app.memory_extractor import extract_facts


test_messages = [
    "My name is Irfan.",
    "I am studying Computer Science with Artificial Intelligence.",
    "My favorite project is Jarvis, Jr.",
    "I am learning Django, React and Python.",
    "What is my favorite project?",
]


for message in test_messages:
    print("\n" + "=" * 65)
    print("USER MESSAGE:", message)

    facts = extract_facts(message)

    print("EXTRACTED FACTS:")

    if not facts:
        print("No facts extracted.")
        continue

    for fact in facts:
        print(f"Category: {fact['category']}")
        print(f"Key: {fact['fact_key']}")
        print(f"Value: {fact['fact_value']}")
