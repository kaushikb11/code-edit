"""Unit tests for EditApplicator"""

import pytest

from agent_challenge.core.applicator import EditApplicator
from agent_challenge.exceptions import (
    AmbiguousSearchError,
    EditSyntaxError,
    SearchNotFoundError,
)
from agent_challenge.types import SearchReplaceEdit


class TestEditApplicator:

    @pytest.fixture
    def applicator(self):
        return EditApplicator()

    def test_exact_match_single_occurrence(self, applicator):
        """Test exact match with single occurrence"""
        original = """
def function():
    x = 1
    return x
"""
        edit = SearchReplaceEdit(
            search="    x = 1",
            replace="    x = 2"
        )

        result = applicator.apply(original, [edit])

        assert "x = 2" in result
        assert "x = 1" not in result

    def test_exact_match_multiple_edits(self, applicator):
        """Test applying multiple edits sequentially"""
        original = """
x = 1
y = 2
z = 3
"""
        edits = [
            SearchReplaceEdit(search="x = 1", replace="x = 10"),
            SearchReplaceEdit(search="y = 2", replace="y = 20"),
        ]

        result = applicator.apply(original, edits)

        assert "x = 10" in result
        assert "y = 20" in result
        assert "z = 3" in result

    def test_ambiguous_search_raises_error(self, applicator):
        """Test that multiple exact matches raises AmbiguousSearchError"""
        original = """
def function_a():
    return 1

def function_b():
    return 1
"""
        edit = SearchReplaceEdit(
            search="    return 1",
            replace="    return 2"
        )

        with pytest.raises(AmbiguousSearchError) as exc_info:
            applicator.apply(original, [edit])

        assert exc_info.value.count == 2

    def test_search_not_found_raises_error(self, applicator):
        """Test that non-existent search raises SearchNotFoundError"""
        original = """
def function():
    x = 1
"""
        edit = SearchReplaceEdit(
            search="y = 2",
            replace="y = 3"
        )

        with pytest.raises(SearchNotFoundError):
            applicator.apply(original, [edit])

    def test_syntax_error_raises_error(self, applicator):
        """Test that edit introducing syntax error raises EditSyntaxError"""
        original = """
def function():
    x = 1
    return x
"""
        edit = SearchReplaceEdit(
            search="def function():",
            replace="def function(:)"
        )

        with pytest.raises(EditSyntaxError) as exc_info:
            applicator.apply(original, [edit])

        assert exc_info.value.edit_number == 1

    def test_fuzzy_match_whitespace_difference(self, applicator):
        """Test fuzzy matching with whitespace differences"""
        original = """
def function():
    x  =  1
    return x
"""
        edit = SearchReplaceEdit(
            search="    x = 1",
            replace="    x = 2"
        )

        result = applicator.apply(original, [edit])

        assert "x = 2" in result or "x  =  2" in result

    def test_deletion(self, applicator):
        """Test deleting code (empty replace)"""
        original = """
def function_a():
    return 1

def function_b():
    return 2
"""
        edit = SearchReplaceEdit(
            search="""def function_a():
    return 1

""",
            replace=""
        )

        result = applicator.apply(original, [edit])

        assert "function_a" not in result
        assert "function_b" in result

    def test_insertion(self, applicator):
        """Test inserting new code"""
        original = """
def function():
    x = 1
    return x
"""
        edit = SearchReplaceEdit(
            search="""def function():
    x = 1
    return x""",
            replace="""def function():
    x = 1
    y = 2
    return x + y"""
        )

        result = applicator.apply(original, [edit])

        assert "y = 2" in result
        assert "return x + y" in result

    def test_indentation_preserved(self, applicator):
        """Test that indentation is preserved correctly"""
        original = """
class MyClass:
    def method(self):
        x = 1
        return x
"""
        edit = SearchReplaceEdit(
            search="""    def method(self):
        x = 1
        return x""",
            replace="""    def method(self):
        x = 2
        return x"""
        )

        result = applicator.apply(original, [edit])

        assert "        x = 2" in result
        assert "class MyClass:" in result

    def test_sequential_edits_dependency(self, applicator):
        """Test that edits are applied sequentially with dependencies"""
        original = """
x = 1
"""
        edits = [
            SearchReplaceEdit(search="x = 1", replace="x = 2"),
            SearchReplaceEdit(search="x = 2", replace="x = 3"),
        ]

        result = applicator.apply(original, edits)

        assert "x = 3" in result
        assert "x = 2" not in result
        assert "x = 1" not in result

    def test_multiline_search_replace(self, applicator):
        """Test searching and replacing multiline code"""
        original = """
def calculate(a, b):
    result = a + b
    return result
"""
        edit = SearchReplaceEdit(
            search="""def calculate(a, b):
    result = a + b
    return result""",
            replace="""def calculate(a, b):
    # Add with logging
    result = a + b
    print(f"Result: {result}")
    return result"""
        )

        result = applicator.apply(original, [edit])

        assert "# Add with logging" in result
        assert "print(f" in result

    def test_empty_original_code(self, applicator):
        """Test applying edit to empty code"""
        original = ""
        edit = SearchReplaceEdit(
            search="x = 1",
            replace="def new_function():\n    pass"
        )

        with pytest.raises(SearchNotFoundError):
            applicator.apply(original, [edit])

    def test_special_characters_in_search(self, applicator):
        """Test searching for code with special regex characters"""
        original = """
pattern = r"\\d+"
"""
        edit = SearchReplaceEdit(
            search='pattern = r"\\d+"',
            replace='pattern = r"\\d{2,4}"'
        )

        result = applicator.apply(original, [edit])

        assert 'r"\\d{2,4}"' in result

    def test_class_method_replacement(self, applicator):
        """Test replacing a method inside a class"""
        original = """
class Calculator:
    def add(self, a, b):
        return a + b

    def subtract(self, a, b):
        return a - b
"""
        edit = SearchReplaceEdit(
            search="""    def add(self, a, b):
        return a + b""",
            replace="""    def add(self, a, b):
        # Enhanced add method
        return a + b"""
        )

        result = applicator.apply(original, [edit])

        assert "# Enhanced add method" in result
        assert "def subtract" in result

    def test_syntax_error_in_second_edit(self, applicator):
        """Test that syntax error in second edit is caught"""
        original = """
x = 1
y = 2
"""
        edits = [
            SearchReplaceEdit(search="x = 1", replace="x = 10"),
            SearchReplaceEdit(search="y = 2", replace="y = ("),
        ]

        with pytest.raises(EditSyntaxError) as exc_info:
            applicator.apply(original, edits)

        assert exc_info.value.edit_number == 2

    @pytest.mark.parametrize("search,replace,expected", [
        ("x = 1", "x = 2", "x = 2"),
        ("  x = 1", "  x = 2", "x = 2"),
    ])
    def test_various_whitespace_formats(self, applicator, search, replace, expected):
        """Test that various whitespace formats work"""
        original = "x = 1\n"
        edit = SearchReplaceEdit(search=search, replace=replace)

        result = applicator.apply(original, [edit])

        assert expected in result
