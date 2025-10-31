import logging
import re

from ..types import SearchReplaceEdit

logger = logging.getLogger(__name__)


class SearchReplaceParser:
    """
    Parse SEARCH/REPLACE blocks (no line numbers).

    Format:
    <<<<<<< SEARCH
        old line
        another line
    =======
        new line
        another line
    >>>>>>> REPLACE
    """

    def parse(self, text: str) -> list[SearchReplaceEdit]:
        """
        Parse SEARCH/REPLACE blocks from text.

        Args:
            text: LLM response containing SEARCH/REPLACE blocks

        Returns:
            List of SearchReplaceEdit objects

        Raises:
            ValueError: If no blocks found or SEARCH block is empty
        """
        # Pattern: <<<<<<< SEARCH\n...\n=======\n...\n>>>>>>> REPLACE
        pattern = r'<<<<<<< SEARCH\s*\n(.*?)\n=======\s*\n(.*?)\n>>>>>>> REPLACE'
        matches = re.findall(pattern, text, re.DOTALL)

        if not matches:
            raise ValueError("No SEARCH/REPLACE blocks found")

        edits = []
        for search_block, replace_block in matches:
            # Clean up blocks: remove trailing newlines but preserve internal structure
            # This is crucial because LLMs sometimes add extra newlines
            search = search_block.rstrip('\n')
            replace = replace_block.rstrip('\n')

            if not search.strip():
                raise ValueError("SEARCH block is empty")

            edits.append(SearchReplaceEdit(search=search, replace=replace))

        return edits
