
import math


def dot_product(vector_a: list[float], vector_b: list[float]) -> float:
    return sum(a * b for a, b in zip(vector_a, vector_b))


def magnitude(vector: list[float]) -> float:
    return math.sqrt(sum(value ** 2 for value in vector))


def cosine_similarity(
    vector_a: list[float],
    vector_b: list[float]
) -> float:
    denominator = magnitude(vector_a) * magnitude(vector_b)

    if denominator == 0:
        raise ValueError("Cosine similarity is undefined for a zero vector.")

    return dot_product(vector_a, vector_b) / denominator


def main():
    # Educational vectors, not real AI embeddings.
    programming = [0.9, 0.8, 0.1]
    coding = [0.85, 0.75, 0.2]
    cooking = [0.1, 0.2, 0.95]

    print("Programming vs Coding:")
    print(cosine_similarity(programming, coding))

    print("\nProgramming vs Cooking:")
    print(cosine_similarity(programming, cooking))


if __name__ == "__main__":
    main()
