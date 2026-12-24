import pytest

from app.tools.calculator import calculate


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("10 + 20", 30),
        ("100 - 25", 75),
        ("12 * 8", 96),
        ("100 / 4", 25.0),
        ("2 ** 5", 32),
        ("(10 + 5) * 3", 45),
        ("-10 + 20", 10),
        ("10 // 3", 3),
        ("10 % 3", 1),
    ],
)
def test_calculate_valid_expressions(expression, expected):
    assert calculate(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "",
        " ",
        "__import__('os').system('whoami')",
        "open('/etc/passwd').read()",
        "10 / 0",
        "2 ** 1000",
        "10 + True",
        "10 ** 101",
        "10 & 5",
    ],
)
def test_calculate_rejects_invalid_expressions(expression):
    with pytest.raises(ValueError):
        calculate(expression)


def test_calculate_rejects_non_string_input():
    with pytest.raises(ValueError):
        calculate(123)



def test_calculate_rejects_long_expression():
    with pytest.raises(ValueError):
        calculate("1" * 201)