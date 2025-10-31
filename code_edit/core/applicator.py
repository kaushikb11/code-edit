import ast
import logging
from difflib import SequenceMatcher
from typing import Optional

from tree_sitter import Language, Node, Parser
from tree_sitter_python import language

from ..constants import FUZZY_MATCH_THRESHOLD
from ..exceptions import AmbiguousSearchError, EditSyntaxError, SearchNotFoundError
from ..types import SearchReplaceEdit

logger = logging.getLogger(__name__)


class EditApplicator:
    """
    SEARCH/REPLACE applicator using tree-sitter fuzzy matching.

    Features:
    - Whitespace-insensitive matching
    - Finds nodes using AST structure
    - Preserves indentation automatically
    - Falls back to exact string matching
    """

    def __init__(self):
        """Initialize parser with Python language."""
        self.parser = Parser()
        self.parser.language = Language(language())

    def apply(self, original_code: str, edits: list[SearchReplaceEdit]) -> str:
        """
        Apply list of search-replace edits sequentially.

        Args:
            original_code: Original file content
            edits: List of SearchReplaceEdit objects

        Returns:
            Modified code

        Raises:
            SearchNotFoundError: Search string not found
            AmbiguousSearchError: Search string matches multiple locations
            EditSyntaxError: Edit introduced syntax error
        """
        modified = original_code

        for i, edit in enumerate(edits):
            search = edit.search
            replace = edit.replace

            if search in modified:
                count = modified.count(search)
                if count == 1:
                    modified = modified.replace(search, replace, 1)
                elif count > 1:
                    raise AmbiguousSearchError(
                        search_block=search,
                        count=count,
                        message=f"Edit {i+1}: Found {count} exact matches (must be unique)"
                    )
            else:
                try:
                    modified = self._apply_fuzzy(modified, search, replace, i+1)
                except SearchNotFoundError:
                    raise SearchNotFoundError(
                        search_block=search,
                        message=(
                            f"Edit {i+1}: Search string not found.\n"
                            f"Searched for ({len(search)} chars):\n{search[:200]}..."
                        )
                    )

            try:
                ast.parse(modified)
            except SyntaxError as e:
                raise EditSyntaxError(
                    syntax_error=e,
                    edit_number=i+1,
                    message=(
                        f"Edit {i+1} introduced syntax error at line {e.lineno}: {e.msg}\n"
                        f"Problematic replacement:\n{replace[:200]}..."
                    )
                )

        return modified

    def _apply_fuzzy(self, code: str, search: str, replace: str, edit_num: int) -> str:
        """
        Apply edit using tree-sitter fuzzy matching.

        Args:
            code: Full file content
            search: Search string (may have whitespace differences)
            replace: Replacement string
            edit_num: Edit number (for error messages)

        Returns:
            Modified code

        Raises:
            SearchNotFoundError: If no fuzzy match found
        """
        tree = self.parser.parse(bytes(code, 'utf8'))
        target_node = self._find_fuzzy_node(tree.root_node, code, search)

        if not target_node:
            raise SearchNotFoundError(search, f"No fuzzy match found for edit {edit_num}")

        node_text = code[target_node.start_byte:target_node.end_byte]

        if not self._fuzzy_contains(node_text, search):
            raise SearchNotFoundError(search, f"Search not in matched node for edit {edit_num}")

        if search in node_text:
            new_node_text = node_text.replace(search, replace, 1)
        else:
            new_node_text = self._fuzzy_replace(node_text, search, replace)

        return code[:target_node.start_byte] + new_node_text + code[target_node.end_byte:]

    def _find_fuzzy_node(self, root: Node, code: str, search: str) -> Optional[Node]:
        """
        Find AST node that contains search text (with fuzzy matching).

        Args:
            root: Root AST node
            code: Full file content
            search: Search string

        Returns:
            Best matching node, or None if no match found
        """
        search_norm = self._normalize(search)
        best_node = None
        best_score = FUZZY_MATCH_THRESHOLD

        def walk(node: Node):
            nonlocal best_node, best_score

            node_text = code[node.start_byte:node.end_byte]
            node_norm = self._normalize(node_text)

            if search_norm in node_norm:
                score = 1.0
            else:
                score = SequenceMatcher(None, search_norm, node_norm).ratio()

            if score > best_score:
                # Prefer smaller nodes (more specific)
                if best_node is None or len(node_text) < len(code[best_node.start_byte:best_node.end_byte]):
                    best_node = node
                    best_score = score
                    logger.debug(f"Found match: {node.type} (score: {score:.2f}, size: {len(node_text)})")

            for child in node.children:
                walk(child)

        walk(root)

        if best_node:
            logger.info(f"Best fuzzy match: {best_node.type} (score: {best_score:.2f})")

        return best_node

    def _fuzzy_contains(self, text: str, search: str) -> bool:
        """Check if text contains search (whitespace-normalized)."""
        text_norm = self._normalize(text)
        search_norm = self._normalize(search)
        return search_norm in text_norm

    def _normalize(self, text: str) -> str:
        """
        Normalize text for comparison (whitespace-insensitive).

        Collapses multiple spaces to single space but preserves line structure.
        """
        lines = text.split('\n')
        normalized = []
        for line in lines:
            collapsed = ' '.join(line.split())
            normalized.append(collapsed)
        return '\n'.join(normalized)

    def _fuzzy_replace(self, text: str, search: str, replace: str) -> str:
        """
        Replace search with replace using fuzzy line-by-line matching.

        Handles cases where indentation differs between search and text.
        """
        text_lines = text.split('\n')
        search_lines = search.split('\n')
        replace_lines = replace.split('\n')

        search_norm = [' '.join(line.split()) for line in search_lines]

        for i in range(len(text_lines) - len(search_lines) + 1):
            match = True
            for j, search_line_norm in enumerate(search_norm):
                text_line_norm = ' '.join(text_lines[i + j].split())
                if search_line_norm != text_line_norm:
                    match = False
                    break

            if match:
                first_text_line = text_lines[i]
                first_search_line = search_lines[0]

                text_indent = len(first_text_line) - len(first_text_line.lstrip())
                search_indent = len(first_search_line) - len(first_search_line.lstrip())
                indent_delta = text_indent - search_indent

                adjusted_replace = []
                for replace_line in replace_lines:
                    if replace_line.strip():  # Non-empty line
                        replace_indent = len(replace_line) - len(replace_line.lstrip())
                        new_indent = max(0, replace_indent + indent_delta)
                        adjusted_replace.append(' ' * new_indent + replace_line.lstrip())
                    else:
                        adjusted_replace.append(replace_line)

                result = (
                    text_lines[:i] +
                    adjusted_replace +
                    text_lines[i + len(search_lines):]
                )
                return '\n'.join(result)

        raise SearchNotFoundError(search, "Fuzzy line-by-line match failed")
