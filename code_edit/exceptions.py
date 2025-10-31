"""Custom exceptions for code editing operations."""


class SearchNotFoundError(Exception):
    """Search string not found in code"""

    def __init__(self, search_block: str, message: str = ""):
        self.search_block = search_block
        self.message = message
        super().__init__(message)


class AmbiguousSearchError(Exception):
    """Search string matched multiple locations"""

    def __init__(self, search_block: str, count: int, message: str = ""):
        self.search_block = search_block
        self.count = count
        self.message = message
        super().__init__(message)


class EditSyntaxError(Exception):
    """Edit introduced syntax error"""

    def __init__(self, syntax_error: SyntaxError, edit_number: int, message: str = ""):
        self.syntax_error = syntax_error
        self.edit_number = edit_number
        self.message = message
        super().__init__(message)


class EntityNotFoundError(Exception):
    """Entity specified by Architect not found in file map"""

    def __init__(self, entity_name: str, message: str = ""):
        self.entity_name = entity_name
        self.message = message or f"Entity '{entity_name}' not found in file map"
        super().__init__(self.message)


class FileMapBuildError(Exception):
    """Failed to build file map (likely syntax error in original file)"""

    def __init__(self, file_path: str = "", message: str = ""):
        self.file_path = file_path
        self.message = message or "Failed to build file map"
        super().__init__(self.message)
