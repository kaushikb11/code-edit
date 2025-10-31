import ast
import isort
import black
import logging

logger = logging.getLogger(__name__)


def format_code(code: str) -> str:
    try:
        code = isort.code(code)
        code = black.format_str(code, mode=black.FileMode())
        return code
    except Exception:
        logger.exception("failed to apply formatting")
        return code


def canonicalize_class_methods(node):
    """Recursively canonicalize method order in class definitions"""
    if isinstance(node, ast.ClassDef):
        methods = [n for n in node.body if isinstance(n, ast.FunctionDef)]
        others = [n for n in node.body if not isinstance(n, ast.FunctionDef)]
        methods.sort(key=lambda x: x.name)
        node.body = methods + others
    for child in ast.iter_child_nodes(node):
        canonicalize_class_methods(child)


def canonicalize_ast(tree):
    """Canonicalize the AST by sorting methods in all class definitions"""
    canonicalize_class_methods(tree)
    return tree


def asts_are_equal(ast1, ast2):
    """Check if two ASTs are equal after canonicalization"""
    canonicalize_ast(ast1)
    canonicalize_ast(ast2)
    return ast.dump(ast1) == ast.dump(ast2)


def ast_match(code1: str, code2: str) -> bool:
    try:
        tree1 = ast.parse(code1)
        tree2 = ast.parse(code2)
        return asts_are_equal(tree1, tree2)
    except Exception:
        return False


def string_match(code1: str, code2: str) -> bool:
    return code1.strip() == code2.strip()
