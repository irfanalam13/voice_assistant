import ast
import operator
from typing import Union


Number = Union[int, float]

# Only explicitly permitted mathematical operations.
BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

UNARY_OPERATORS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _evaluate_node(node: ast.AST) -> Number:
    """Evaluate an expression containing only permitted AST nodes."""

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("Only numeric values are allowed.")

        return node.value

    if isinstance(node, ast.BinOp):
        operation = BINARY_OPERATORS.get(type(node.op))

        if operation is None:
            raise ValueError("This mathematical operator is not supported.")

        left = _evaluate_node(node.left)
        right = _evaluate_node(node.right)

        # Prevent excessively large exponentiation.
        if isinstance(node.op, ast.Pow):
            if abs(right) > 100:
                raise ValueError("Exponent is too large.")

        result = operation(left, right)

        if isinstance(result, (int, float)):
            if abs(result) > 1e100:
                raise ValueError("Result is too large.")

        return result

    if isinstance(node, ast.UnaryOp):
        operation = UNARY_OPERATORS.get(type(node.op))

        if operation is None:
            raise ValueError("This unary operator is not supported.")

        return operation(_evaluate_node(node.operand))

    raise ValueError("Unsupported mathematical expression.")


def calculate(expression: str) -> Number:
    """Safely calculate a basic mathematical expression."""

    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("Expression cannot be empty.")

    if len(expression) > 200:
        raise ValueError("Expression is too long.")

    try:
        syntax_tree = ast.parse(expression, mode="eval")
        result = _evaluate_node(syntax_tree.body)

    except ZeroDivisionError:
        raise ValueError("Cannot divide by zero.") from None

    except (SyntaxError, OverflowError):
        raise ValueError("Invalid mathematical expression.") from None

    return result
