"""Unit tests for SearchReplaceParser"""

import pytest

from agent_challenge.core.parser import SearchReplaceParser


class TestSearchReplaceParser:

    @pytest.fixture
    def parser(self):
        return SearchReplaceParser()

    def test_parse_single_block(self, parser):
        """Test parsing a single SEARCH/REPLACE block"""
        text = """
<<<<<<< SEARCH
def old_function():
    return 1
=======
def new_function():
    return 2
>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert edits[0].search == "def old_function():\n    return 1"
        assert edits[0].replace == "def new_function():\n    return 2"

    def test_parse_multiple_blocks(self, parser):
        """Test parsing multiple SEARCH/REPLACE blocks"""
        text = """
<<<<<<< SEARCH
x = 1
=======
x = 2
>>>>>>> REPLACE

<<<<<<< SEARCH
y = 3
=======
y = 4
>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 2
        assert edits[0].search == "x = 1"
        assert edits[0].replace == "x = 2"
        assert edits[1].search == "y = 3"
        assert edits[1].replace == "y = 4"

    def test_parse_with_empty_replace(self, parser):
        """Test parsing with empty REPLACE block (deletion)"""
        text = """
<<<<<<< SEARCH
def to_delete():
    pass
=======

>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert edits[0].search == "def to_delete():\n    pass"
        assert edits[0].replace == ""

    def test_parse_with_extra_whitespace(self, parser):
        """Test that trailing whitespace is stripped"""
        text = """
<<<<<<< SEARCH
x = 1
=======
x = 2
>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert edits[0].search == "x = 1"
        assert edits[0].replace == "x = 2"

    def test_parse_multiline_blocks(self, parser):
        """Test parsing blocks with multiple lines"""
        text = """
<<<<<<< SEARCH
def calculate(x, y):
    result = x + y
    return result
=======
def calculate(x, y):
    # Add two numbers
    result = x + y
    return result
>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert "def calculate(x, y):" in edits[0].search
        assert "# Add two numbers" in edits[0].replace

    def test_parse_with_surrounding_text(self, parser):
        """Test that parser extracts blocks from text with surrounding content"""
        text = """
Here's the edit you need to make:

<<<<<<< SEARCH
old_code = True
=======
new_code = True
>>>>>>> REPLACE

That should fix it!
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert edits[0].search == "old_code = True"
        assert edits[0].replace == "new_code = True"

    def test_parse_no_blocks_raises_error(self, parser):
        """Test that parsing text without blocks raises ValueError"""
        text = "This is just regular text without any SEARCH/REPLACE blocks"

        with pytest.raises(ValueError, match="No SEARCH/REPLACE blocks found"):
            parser.parse(text)

    def test_parse_empty_search_raises_error(self, parser):
        """Test that empty SEARCH block raises ValueError"""
        text = """
<<<<<<< SEARCH

=======
new_code = True
>>>>>>> REPLACE
"""
        with pytest.raises(ValueError, match="SEARCH block is empty"):
            parser.parse(text)

    def test_parse_malformed_block_no_match(self, parser):
        """Test that malformed blocks are ignored"""
        text = """
<<<<<<< SEARCH
something
"""
        with pytest.raises(ValueError, match="No SEARCH/REPLACE blocks found"):
            parser.parse(text)

    def test_parse_preserves_internal_newlines(self, parser):
        """Test that internal newlines are preserved"""
        text = """
<<<<<<< SEARCH
def function():

    return 1
=======
def function():

    return 2
>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert "\n\n" in edits[0].search
        assert "\n\n" in edits[0].replace

    def test_parse_with_special_characters(self, parser):
        """Test parsing blocks with special characters"""
        text = """
<<<<<<< SEARCH
pattern = r"\\d+"
=======
pattern = r"\\d{2,4}"
>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert edits[0].search == 'pattern = r"\\d+"'
        assert edits[0].replace == 'pattern = r"\\d{2,4}"'

    def test_parse_with_indented_code(self, parser):
        """Test that indentation is preserved"""
        text = """
<<<<<<< SEARCH
    def method(self):
        return self.value
=======
    def method(self):
        # Updated method
        return self.value
>>>>>>> REPLACE
"""
        edits = parser.parse(text)

        assert len(edits) == 1
        assert edits[0].search.startswith("    def method")
        assert edits[0].replace.startswith("    def method")
