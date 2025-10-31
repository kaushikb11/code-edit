"""Classify errors and generate recovery feedback"""

import logging
from typing import Optional

from ..exceptions import (
    AmbiguousSearchError,
    EditSyntaxError,
    EntityNotFoundError,
    FileMapBuildError,
    SearchNotFoundError,
)
from ..types import ErrorFeedback, RetryStage

logger = logging.getLogger(__name__)


class ErrorClassifier:
    """
    Classify errors and determine recovery strategy.

    Retry stages:
    - 'editor': Retry editor stage only (formatting/syntax errors)
    - 'architect': Retry both architect + editor stages (logic/planning errors)
    - 'abort': Give up (detected error patterns indicate failure)
    """

    def _analyze_error_patterns(self, error_history: list[dict]) -> dict:
        """
        Analyze error history to detect patterns that indicate stuck retries.

        Returns:
            {
                'pattern_detected': bool,
                'pattern_type': str ('same_error_repeated', 'oscillating', 'hopeless'),
                'should_abort': bool,
                'feedback': str (additional guidance)
            }
        """
        if len(error_history) < 2:
            return {'pattern_detected': False}

        error_types = [e['type'] for e in error_history]

        # Pattern 1: Same error 3+ times in a row
        if len(error_types) >= 3:
            last_three = error_types[-3:]
            if len(set(last_three)) == 1:
                error_type = last_three[0]
                return {
                    'pattern_detected': True,
                    'pattern_type': 'same_error_repeated',
                    'should_abort': True,
                    'feedback': f"""ABORT: Same error ({error_type}) occurred 3 times.

This indicates the current approach cannot succeed. Possible reasons:
- The code structure doesn't match expectations
- The target code doesn't exist in the file
- The approach is fundamentally wrong

RECOMMENDATION: This task likely requires human intervention."""
                }

        # Pattern 2: Oscillating errors (A→B→A)
        if len(error_types) >= 3:
            if error_types[-1] == error_types[-3] and error_types[-1] != error_types[-2]:
                return {
                    'pattern_detected': True,
                    'pattern_type': 'oscillating',
                    'should_abort': True,
                    'feedback': f"""ABORT: Errors are oscillating ({error_types[-3]} ↔ {error_types[-2]}).

This indicates the system is stuck in a loop, where fixing one error causes another.

RECOMMENDATION: The task requires a different approach or is beyond current capabilities."""
                }

        # Pattern 3: Multiple SEARCH_NOT_FOUND errors (code likely doesn't exist)
        search_not_found_count = error_types.count('SEARCH_NOT_FOUND')
        if search_not_found_count >= 2:
            return {
                'pattern_detected': True,
                'pattern_type': 'hopeless_search',
                'should_abort': len(error_types) >= 2,
                'feedback': f"""WARNING: SEARCH_NOT_FOUND occurred {search_not_found_count} times.

This suggests the code you're trying to find doesn't exist in the file, or differs significantly from expectations.

RECOMMENDATION: Verify the code structure and consider whether the instructions are achievable."""
            }

        return {'pattern_detected': False}

    def classify(self, exception: Exception, context: dict) -> dict:
        """
        Classify error and return recovery feedback.

        Args:
            exception: The error that occurred
            context: Additional context (code, instructions, etc)

        Returns:
            Dict compatible with ErrorFeedback:
            {
                'type': str,
                'retry_stage': 'editor' | 'architect' | 'abort',
                'feedback': str (actionable feedback for LLM),
                'strategy': dict (retry strategy adjustments)
            }
        """
        # First, get base classification
        base_classification = self._classify_by_type(exception, context)

        # Then analyze error patterns if we have history
        error_history = context.get('error_history', [])
        if error_history:
            pattern_analysis = self._analyze_error_patterns(error_history)

            if pattern_analysis.get('pattern_detected'):
                # Augment feedback with pattern insights
                base_classification['feedback'] += f"\n\n{pattern_analysis['feedback']}"

                # If pattern suggests abort, change retry_stage
                if pattern_analysis.get('should_abort'):
                    base_classification['retry_stage'] = 'abort'
                    base_classification['strategy']['abort'] = True

        return base_classification

    def _classify_by_type(self, exception: Exception, context: dict) -> dict:
        """Classify error by exception type."""
        # Classify by exception type
        if isinstance(exception, SearchNotFoundError):
            return self._classify_search_not_found(exception, context)

        elif isinstance(exception, AmbiguousSearchError):
            return self._classify_ambiguous_search(exception, context)

        elif isinstance(exception, EditSyntaxError):
            return self._classify_syntax_error(exception, context)

        # Check for specific ValueError types
        elif isinstance(exception, ValueError):
            error_msg = str(exception).lower()
            if "no edits" in error_msg:
                return self._classify_no_edits(exception, context)
            elif "empty" in error_msg or "none" in error_msg:
                return self._classify_empty_response(exception, context)
            # Otherwise fall through to unknown error

        # File map specific errors
        elif isinstance(exception, EntityNotFoundError):
            return self._classify_entity_not_found(exception, context)

        elif isinstance(exception, FileMapBuildError):
            return self._classify_file_map_error(exception, context)

        else:
            return self._classify_unknown_error(exception, context)

    def classify_from_validation(self, validation_result: dict, context: dict) -> Optional[dict]:
        """
        Classify error from validation results.

        Returns None if validation passed, otherwise dict compatible with ErrorFeedback.
        """
        if validation_result['success']:
            return None

        # Find first critical error and build base classification
        base_classification = None

        for error in validation_result['errors']:
            check_type = error['check']
            details = error['details']

            if check_type == 'syntax':
                base_classification = {
                    'type': 'SYNTAX_ERROR',
                    'retry_stage': 'editor',
                    'feedback': self._format_syntax_feedback(details),
                    'strategy': {}
                }
                break

            elif check_type == 'lint':
                base_classification = {
                    'type': 'LINT_ERROR',
                    'retry_stage': 'editor',
                    'feedback': self._format_lint_feedback(details),
                    'strategy': {}
                }
                break

            elif check_type == 'structure':
                base_classification = {
                    'type': 'STRUCTURE_ERROR',
                    'retry_stage': 'architect',
                    'feedback': self._format_structure_feedback(details),
                    'strategy': {'expand_context': True}
                }
                break

            elif check_type == 'location':
                base_classification = {
                    'type': 'WRONG_LOCATION',
                    'retry_stage': 'architect',
                    'feedback': self._format_location_feedback(details),
                    'strategy': {'add_more_context': True, 'highlight_target': True}
                }
                break

        if not base_classification:
            return None

        # Analyze error patterns if we have history
        error_history = context.get('error_history', [])
        if error_history:
            pattern_analysis = self._analyze_error_patterns(error_history)

            if pattern_analysis.get('pattern_detected'):
                # Augment feedback with pattern insights
                base_classification['feedback'] += f"\n\n{pattern_analysis['feedback']}"

                # If pattern suggests abort, change retry_stage
                if pattern_analysis.get('should_abort'):
                    base_classification['retry_stage'] = 'abort'
                    base_classification['strategy']['abort'] = True

        return base_classification

    def _classify_search_not_found(self, error: SearchNotFoundError, context: dict) -> dict:
        """Search string not found - retry editor only."""
        search_preview = error.search_block[:150] if len(error.search_block) > 150 else error.search_block

        return {
            'type': 'SEARCH_NOT_FOUND',
            'retry_stage': 'editor',
            'feedback': f"""Your search block was not found in the code.

Search block you provided:
```
{search_preview}...
```

Common issues:
1. Indentation mismatch - count spaces/tabs carefully
2. Missing or extra whitespace
3. Need more context lines to make it unique

FIX: Copy the EXACT code from the provided context, including all whitespace. Add 2-3 surrounding lines if needed.""",
            'strategy': {
                'add_constraint': 'Copy code EXACTLY including whitespace'
            }
        }

    def _classify_ambiguous_search(self, error: AmbiguousSearchError, context: dict) -> dict:
        """Search matches multiple locations."""
        search_preview = error.search_block[:150] if len(error.search_block) > 150 else error.search_block

        return {
            'type': 'AMBIGUOUS_SEARCH',
            'retry_stage': 'editor',
            'feedback': f"""Your search block matched {error.count} locations (must be unique).

Search block:
```
{search_preview}...
```

FIX: Include MORE surrounding lines to make the search unique. Add context above and below the target line.""",
            'strategy': {
                'add_constraint': 'Add more context lines to make search unique'
            }
        }

    def _classify_syntax_error(self, error: EditSyntaxError, context: dict) -> dict:
        """Edit introduced syntax error."""
        return {
            'type': 'EDIT_SYNTAX_ERROR',
            'retry_stage': 'editor',
            'feedback': f"""Your edit introduced a syntax error.

Error: Line {error.syntax_error.lineno}: {error.syntax_error.msg}

Edit #{error.edit_number} was problematic.

FIX: Check:
- Indentation (use exact same as original)
- Brackets/parentheses are balanced
- Quotes are properly closed
- Colons after function/class definitions
- No tabs mixed with spaces""",
            'strategy': {
                'add_constraint': 'CRITICAL: Validate Python syntax carefully'
            }
        }

    def _classify_empty_response(self, error: Exception, context: dict) -> dict:
        """LLM returned empty or None response."""
        return {
            'type': 'EMPTY_RESPONSE',
            'retry_stage': 'editor',
            'feedback': """The LLM returned an empty response.

This is usually a transient API issue or rate limit.

FIX: Retry the same request.""",
            'strategy': {
                'add_constraint': 'Generate complete response with all required edits'
            }
        }

    def _classify_no_edits(self, error: Exception, context: dict) -> dict:
        """Editor generated no edits."""
        return {
            'type': 'NO_EDITS_GENERATED',
            'retry_stage': 'editor',
            'feedback': """No edits were generated by the Editor.

This means the LLM didn't produce any SEARCH/REPLACE blocks.

FIX: Generate at least one SEARCH/REPLACE block to implement the changes.
Use the exact format:

<<<<<<< SEARCH
code to find
=======
new code
>>>>>>> REPLACE""",
            'strategy': {
                'add_constraint': 'CRITICAL: Output SEARCH/REPLACE blocks in the correct format'
            }
        }

    def _classify_unknown_error(self, error: Exception, context: dict) -> dict:
        """Unknown error - provide type-specific guidance."""
        error_type = type(error).__name__
        error_msg = str(error)

        # Provide specific guidance based on common error types
        if isinstance(error, AttributeError):
            guidance = "Check that all object attributes exist and are correctly named."
        elif isinstance(error, KeyError):
            guidance = "Check that all dictionary keys exist in the data structure."
        elif isinstance(error, IndexError):
            guidance = "Check that list/array indices are within bounds."
        elif isinstance(error, TypeError):
            guidance = "Check that function arguments match expected types."
        elif isinstance(error, ValueError):
            guidance = "Check that values are in expected format/range."
        else:
            guidance = "Re-analyze the task and try again with a different approach."

        return {
            'type': 'UNKNOWN_ERROR',
            'retry_stage': 'architect',
            'feedback': f"""An error occurred: {error_type}: {error_msg}

{guidance}""",
            'strategy': {
                'expand_context': True
            }
        }

    def _format_syntax_feedback(self, details: dict) -> str:
        """Format syntax error feedback."""
        return f"""Syntax error in generated code:

Line {details.get('line', '?')}: {details.get('error_msg', 'Unknown error')}

{details.get('recovery_hint', 'Check syntax carefully')}"""

    def _format_lint_feedback(self, details: dict) -> str:
        """Format lint error feedback."""
        issues = details.get('issues', [])
        hint = details.get('recovery_hint', '')

        feedback = f"""Linting errors detected:\n\n"""

        for issue in issues[:3]:
            feedback += f"- Line {issue['line']}: {issue['message']} ({issue['code']})\n"

        if hint:
            feedback += f"\n{hint}"

        return feedback

    def _format_structure_feedback(self, details: dict) -> str:
        """Format structure error feedback."""
        return f"""{details.get('message', 'Structure validation failed')}

{details.get('recovery_hint', 'Review the changes')}"""

    def _format_location_feedback(self, details: dict) -> str:
        """Format location error feedback with specific entity details."""
        target_entities = details.get('target_entities', [])
        modified_entities = details.get('modified_entities', [])
        unexpected = details.get('unexpected_modifications', [])

        if modified_entities and not any(e in target_entities for e in modified_entities):
            # Wrong location entirely
            feedback = f"""CRITICAL: Your edits were applied to the WRONG entities!

EXPECTED targets: {", ".join(target_entities)}
ACTUALLY modified: {", ".join(modified_entities[:5])}

This means your SEARCH blocks matched similar code in different functions/classes.

ROOT CAUSE:
- Large files have many similar patterns
- Your SEARCH block wasn't unique enough
- It matched the first occurrence, not the target

FIX STRATEGY:
1. Include MORE context lines (8-10 instead of 3-5)
2. Add the class/function NAME in the SEARCH block:

   <<<<<<< SEARCH
   class {target_entities[0] if target_entities else "TargetClass"}:
       # ... context ...
       def method_to_change(self):
           old code here
   =======

3. Include UNIQUE nearby code (decorators, comments, adjacent methods)
4. Add line comments showing which entity you're targeting

{details.get('recovery_hint', '')}"""

        elif unexpected:
            # Too many modifications
            unexpected_str = ", ".join(unexpected[:5])
            if len(unexpected) > 5:
                unexpected_str += f" (and {len(unexpected) - 5} more)"
            else:
                unexpected_str = ", ".join(unexpected)

            feedback = f"""WARNING: Your edits modified MORE entities than expected!

EXPECTED targets: {", ".join(target_entities)}
UNEXPECTED modifications: {unexpected_str}

This suggests your SEARCH blocks were too broad or matched multiple locations.

FIX:
- Review each SEARCH/REPLACE block
- Make SEARCH blocks more specific
- Add more context to make them unique

{details.get('recovery_hint', '')}"""

        else:
            feedback = f"""{details.get('message', 'Location validation failed')}

{details.get('recovery_hint', 'Review the target entities')}"""

        return feedback

    def _classify_entity_not_found(self, exception: EntityNotFoundError, context: dict) -> dict:
        """Entity specified by Architect not found in file map."""
        entity_name = exception.entity_name if hasattr(exception, 'entity_name') else 'unknown'

        return {
            'type': 'ENTITY_NOT_FOUND',
            'retry_stage': 'editor',
            'feedback': f"""Entity '{entity_name}' not found in file map.

This means the Architect specified an entity name that doesn't exist in the code.
The system will fall back to sending the full file instead of extracted context.

No action needed - retry will handle this automatically.""",
            'strategy': {
                'use_full_file_fallback': True
            }
        }

    def _classify_file_map_error(self, exception: FileMapBuildError, context: dict) -> dict:
        """File map building failed (likely syntax error in original file)."""
        file_path = exception.file_path if hasattr(exception, 'file_path') else 'unknown'

        return {
            'type': 'FILE_MAP_BUILD_FAILED',
            'retry_stage': 'architect',
            'feedback': f"""Failed to build file map for '{file_path}'.

Error: {str(exception)}

This typically happens when the file has syntax errors.
Falling back to sending full file to Architect instead of file map.

No action needed - retry will use fallback strategy.""",
            'strategy': {
                'use_full_file': True,
                'disable_file_map': True
            }
        }
