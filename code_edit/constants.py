"""Constants for code editing system."""

# Fuzzy Matching
FUZZY_MATCH_THRESHOLD = 0.85
"""Minimum similarity score (0-1) for fuzzy matching in tree-sitter applicator."""

# Validation
MAX_ENTITY_DELETIONS = 5
"""Maximum number of functions/classes that can be deleted before validation fails."""

RUFF_TIMEOUT_SECONDS = 5
"""Timeout for ruff linting check."""

# Retry Logic
RETRY_CONTEXT_WINDOW = 75
"""Lines before/after target entity to include when using extracted context on retry."""
