from typing import Literal, NamedTuple
from pydantic import BaseModel, Field


# ============================================================================
# Edit Types
# ============================================================================

class SearchReplaceEdit(BaseModel):
    """A single SEARCH/REPLACE edit block."""
    search: str
    replace: str

    model_config = {"frozen": True}


# ============================================================================
# Architect Types
# ============================================================================

class ArchitectPlan(BaseModel):
    """Output from the Architect stage."""
    target_entities: list[str] = Field(default_factory=list, description="Primary entities to modify")
    context_entities: list[str] = Field(default_factory=list, description="Additional context entities")
    analysis: str = Field(description="What needs to change and why")
    reasoning: str = Field(description="Why these entities were selected")
    changes_needed: list[str] = Field(description="Specific changes to make")

    model_config = {"frozen": True}


# ============================================================================
# File Map Types
# ============================================================================

class FileStats(BaseModel):
    """Basic file statistics."""
    total_lines: int
    total_chars: int
    language: str = "python"


class FunctionMetadata(BaseModel):
    """Metadata about a function."""
    name: str
    line_start: int
    line_end: int
    signature: str
    decorators: list[str] = Field(default_factory=list)
    docstring: str | None = None
    calls: list[str] = Field(default_factory=list, description="Functions this function calls")
    called_by: list[str] = Field(default_factory=list, description="Functions that call this function")


class MethodMetadata(BaseModel):
    """Metadata about a class method."""
    name: str
    line_start: int
    line_end: int
    signature: str
    calls: list[str] = Field(default_factory=list)


class ClassMetadata(BaseModel):
    """Metadata about a class."""
    name: str
    line_start: int
    line_end: int
    bases: list[str] = Field(default_factory=list, description="Base classes")
    docstring: str | None = None
    methods: list[MethodMetadata] = Field(default_factory=list)


class FileDependencies(BaseModel):
    """File dependency information."""
    call_graph: dict[str, list[str]] = Field(default_factory=dict, description="What each function calls")


class FileMap(BaseModel):
    """Structured map of a Python file."""
    file_stats: FileStats
    imports: list[str] = Field(default_factory=list)
    functions: list[FunctionMetadata] = Field(default_factory=list)
    classes: list[ClassMetadata] = Field(default_factory=list)
    dependencies: FileDependencies = Field(default_factory=FileDependencies)


# ============================================================================
# Error and Validation Types
# ============================================================================

RetryStage = Literal["editor", "architect", "abort"]


class ErrorFeedback(BaseModel):
    """Feedback from error classification."""
    type: str = Field(description="Error type (e.g., SEARCH_NOT_FOUND)")
    retry_stage: RetryStage = Field(description="Which stage(s) to retry: 'editor', 'architect' (both stages), or 'abort'")
    feedback: str = Field(description="Actionable feedback for LLM")
    strategy: dict = Field(default_factory=dict, description="Retry strategy adjustments")


class ValidationError(BaseModel):
    """A validation error."""
    check: str = Field(description="Type of check (syntax, lint, structure)")
    details: dict = Field(description="Error details")


class ValidationResult(BaseModel):
    """Result from code validation."""
    success: bool
    errors: list[ValidationError] = Field(default_factory=list)


# ============================================================================
# Editor Result
# ============================================================================

class EditorResult(NamedTuple):
    """Result from editor run."""
    raw_output: str
    suggested_edits: str
    final_code: str
