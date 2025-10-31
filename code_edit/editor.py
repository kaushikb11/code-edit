import logging
import os
import threading
import time
from typing import Optional

from openai import OpenAI, RateLimitError, APIError

from .core.extractor import FileMapExtractor
from .core.parser import SearchReplaceParser
from .core.applicator import EditApplicator
from .validation.classifier import ErrorClassifier
from .exceptions import (
    SearchNotFoundError,
    AmbiguousSearchError,
    EditSyntaxError,
    EntityNotFoundError,
    FileMapBuildError,
)
from .prompts import (
    ARCHITECT_SYSTEM_PROMPT,
    EDITOR_SYSTEM_PROMPT,
    EDITOR_USER_PROMPT,
)
from .validation.validators import ComprehensiveValidator
from .metrics import format_code
from .constants import RETRY_CONTEXT_WINDOW
from .types import (
    ArchitectPlan,
    EditorResult,
    FileMap,
    SearchReplaceEdit,
)

logger = logging.getLogger(__name__)


class Editor:
    """
    Code editor using Architect/Editor pipeline with error recovery.

    Architecture:
    1. Extract context (file map)
    2. Architect stage: Plan what to change (file map + instructions)
    3. Editor stage: Generate search-replace edits (context + architect plan)
    4. Apply edits with validation (edited code + target entities)
    5. Error recovery loop (error history)
    """

    def __init__(
        self,
        architect_model: str = "gpt-5",
        editor_model: str = "gpt-5",
        max_retries: int = 3,
    ):
        """
        Initialize the system.

        Args:
            architect_model: Model for architect stage
            editor_model: Model for editor stage
            max_retries: Maximum retry attempts for error recovery
        """
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY environment variable not set")

        self.client = OpenAI(api_key=api_key)
        self.architect_model = architect_model
        self.editor_model = editor_model
        self.max_retries = max_retries

        self.extractor = FileMapExtractor()
        self.search_replace_parser = SearchReplaceParser()
        self.applicator = EditApplicator()
        self.validator = ComprehensiveValidator(enable_lint=True)
        self.error_classifier = ErrorClassifier()

        self.total_input_tokens_used = 0
        self.total_completion_tokens_used = 0
        self._lock = threading.Lock()

    def run(
        self,
        file_before: str,
        instructions: str,
        max_attempts: Optional[int] = None
    ) -> EditorResult:
        """
        Main entry point: edit code based on instructions.

        Args:
            file_before: Original file content
            instructions: Edit instructions
            max_attempts: Maximum retry attempts (defaults to self.max_retries if not specified)

        Returns:
            EditorResult
        """
        if max_attempts is None:
            max_attempts = self.max_retries

        file_map = self.extractor.build_file_map(file_before)
        logger.info(f"Built file map: {file_map.file_stats.total_lines} lines, "
                   f"{len(file_map.functions)} functions, {len(file_map.classes)} classes")

        architect_plan = None
        error_history = []

        for attempt in range(max_attempts):
            try:
                logger.info(f"Attempt {attempt + 1}/{max_attempts}")

                retry_stage = self._determine_retry_stage(error_history)

                # Model escalation
                architect_model = self.architect_model
                editor_model = self.editor_model
                if attempt >= 2:
                    architect_model = "gpt-5"
                    editor_model = "gpt-5"
                    logger.info(f"Escalating to stronger model: {editor_model}")

                # STAGE 1: ARCHITECT (if needed)
                if retry_stage in ['both', 'architect']:
                    architect_plan = self._architect_stage(
                        file_map,
                        instructions,
                        error_history,
                        model=architect_model
                    )
                    logger.info(f"Architect: {architect_plan.analysis[:100]}...")

                # STAGE 2: EDITOR
                target_entities = architect_plan.target_entities

                # Determine context to send to editor (error-driven decision)
                if self._should_use_extracted_context(error_history, file_map, target_entities):
                    editor_context = self._extract_context_for_editor(file_before, target_entities, file_map)
                    context_lines = editor_context.count('\n')
                    logger.info(f"Using extracted context: {context_lines} lines (from {file_map.file_stats.total_lines} total) - {len(target_entities)} entities")
                else:
                    editor_context = file_before
                    logger.info(f"Using full file: {file_map.file_stats.total_lines} lines - {len(target_entities)} target entities")

                raw_editor_output, edits = self._editor_stage(
                    editor_context,
                    architect_plan,
                    error_history,
                    model=editor_model
                )
                logger.info(f"Editor: Generated {len(edits)} edit(s)")

                # STAGE 3: APPLY
                edited_code = self.applicator.apply(file_before, edits)

                # STAGE 4: VALIDATE
                validation = self.validator.validate(
                    file_before,
                    edited_code,
                    target_entities=architect_plan.target_entities if architect_plan else None
                )
                logger.info(f"Validation: {validation['success']}")

                if validation['success']:
                    formatted = format_code(edited_code)
                    logger.info(f"Success on attempt {attempt + 1}")

                    formatted_edits = self._format_edits(edits)

                    return EditorResult(
                        raw_output=raw_editor_output,
                        suggested_edits=formatted_edits,
                        final_code=formatted
                    )

                error_feedback = self.error_classifier.classify_from_validation(
                    validation,
                    {
                        'file_before': file_before,
                        'instructions': instructions,
                        'file_map': file_map,
                        'architect_plan': architect_plan,
                        'edits': edits,
                        'error_history': error_history
                    }
                )

                if error_feedback:
                    error_history.append(error_feedback)
                    logger.warning(f"{error_feedback['type']}: {error_feedback['feedback'][:100]}...")
                else:
                    raise Exception(f"Validation failed: {validation['errors']}")

            except (
                SearchNotFoundError,
                AmbiguousSearchError,
                EditSyntaxError,
                EntityNotFoundError,
                FileMapBuildError,
                RateLimitError,
                APIError,
                ValueError,
            ) as e:
                logger.exception(f"Retryable error in attempt {attempt + 1}")

                error_feedback = self.error_classifier.classify(
                    e,
                    {
                        'file_before': file_before,
                        'instructions': instructions,
                        'file_map': file_map,
                        'architect_plan': architect_plan,
                        'error_history': error_history
                    }
                )

                error_history.append(error_feedback)
                logger.warning(f"{error_feedback['type']}: retry_stage={error_feedback.get('retry_stage', 'unknown')}")

                if isinstance(e, RateLimitError):
                    wait_time = 2 ** (attempt + 1)
                    logger.warning(f"Rate limit hit, waiting {wait_time}s...")
                    time.sleep(wait_time)

                if attempt == max_attempts - 1:
                    logger.error(f"Failed after {max_attempts} attempts")
                    failure_report = self._generate_failure_report(error_history)
                    return EditorResult(
                        raw_output="N/A",
                        suggested_edits=failure_report,
                        final_code=file_before
                    )

            if error_history and error_history[-1].get('retry_stage') == 'abort':
                logger.error(f"Aborting due to detected error pattern: {error_history[-1]['type']}")
                failure_report = self._generate_failure_report(error_history)
                return EditorResult(
                    raw_output="N/A",
                    suggested_edits=failure_report,
                    final_code=file_before
                )

    def _determine_retry_stage(self, error_history: list[dict]) -> str:
        """
        Determine whether to retry editor only or architect+editor.

        Note: 'abort' is handled at the loop level, not here.
        If last error was 'abort', we never reach this method again.
        """
        if not error_history:
            return 'both'

        last_error = error_history[-1]
        return last_error.get('retry_stage', 'architect')

    def _should_use_extracted_context(
        self,
        error_history: list[dict],
        file_map: FileMap,
        target_entities: list[str]
    ) -> bool:
        """
        Intelligently decide whether to use extracted context based on error patterns.

        Strategy:
        - First attempt with large file: Use full file (baseline)
        - WRONG_LOCATION error: Use extraction (focus on correct area)
        - Multiple SEARCH_NOT_FOUND: Use full file (extraction isn't helping)
        - Large file + retry: Use extraction (reduce noise)
        """
        # First attempt: always use full file as baseline
        if not error_history:
            return False

        last_error = error_history[-1]
        error_types = [e['type'] for e in error_history]

        # If last error was WRONG_LOCATION, extract context to focus
        if last_error['type'] == 'WRONG_LOCATION':
            return file_map.file_stats.total_lines > 500

        # If multiple SEARCH_NOT_FOUND, extraction isn't helping - use full file
        search_not_found_count = error_types.count('SEARCH_NOT_FOUND')
        if search_not_found_count >= 2:
            return False

        # For large files on retry attempts, use extraction to reduce noise
        if file_map.file_stats.total_lines > 1000:
            return True

        return False

    def _generate_corrective_action(self, error: dict) -> str:
        """
        Generate structured corrective feedback for Architect based on error type.

        This provides clearer guidance than just dumping the raw error feedback,
        helping the Architect understand what went wrong and what to fix.
        """
        error_type = error['type']
        feedback = error['feedback']

        if error_type == 'WRONG_LOCATION':
            # Extract entity names from feedback if possible
            # The feedback contains "EXPECTED targets: X" and "ACTUALLY modified: Y"
            expected_match = None
            actual_match = None

            for line in feedback.split('\n'):
                if 'EXPECTED targets:' in line:
                    expected_match = line.split('EXPECTED targets:')[1].strip()
                elif 'ACTUALLY modified:' in line:
                    actual_match = line.split('ACTUALLY modified:')[1].strip()

            msg = f"""PREVIOUS ATTEMPT FAILED: Wrong Location

Your plan targeted: {expected_match or 'unknown entities'}
Editor actually modified: {actual_match or 'unknown entities'}

ROOT CAUSE: The Editor's SEARCH blocks matched similar code in the wrong functions/classes.

CORRECTIVE ACTION FOR YOU (Architect):
1. Be MORE SPECIFIC in your target_entities list
2. Add MORE context_entities from surrounding code
3. In your 'analysis', explicitly describe UNIQUE characteristics of target (decorators, nearby methods, unique comments)
4. The Editor will use this to create more specific SEARCH blocks

CRITICAL: Review the file map carefully and identify entities with unique signatures.
"""
            return msg

        elif error_type == 'STRUCTURE_ERROR':
            msg = f"""PREVIOUS ATTEMPT FAILED: Structure Error

{feedback}

CORRECTIVE ACTION FOR YOU (Architect):
1. Re-examine the file map structure
2. Ensure your changes_needed list is achievable
3. Check that target_entities actually exist in the file
4. Verify your understanding of the code structure

CRITICAL: Your plan may have been based on incorrect assumptions about the code.
"""
            return msg

        elif error_type in ('SEARCH_NOT_FOUND', 'AMBIGUOUS_SEARCH'):
            msg = f"""PREVIOUS ATTEMPT FAILED: {error_type.replace('_', ' ').title()}

{feedback}

NOTE: This is typically an Editor execution issue, but check if:
- Your target_entities are correct
- The code structure matches the file map
- Your analysis correctly describes where changes should be made
"""
            return msg

        else:
            msg = f"""PREVIOUS ATTEMPT FAILED: {error_type.replace('_', ' ').title()}

{feedback}

CORRECTIVE ACTION:
Review your plan and adjust your approach based on the error above.
"""
            return msg

    def _architect_stage(
        self,
        file_map: FileMap,
        instructions: str,
        error_history: list[dict],
        model: str
    ) -> ArchitectPlan:
        """
        Stage 1: Architect - Plan changes using file map.

        Args:
            file_map: Structured overview of file
            instructions: Edit instructions
            error_history: Previous errors
            model: Model to use for this stage

        Returns:
            ArchitectPlan
        """
        file_map_str = file_map.model_dump_json(indent=2)

        messages = [
            {"role": "system", "content": ARCHITECT_SYSTEM_PROMPT},
            {"role": "user", "content": f"FILE MAP:\n```json\n{file_map_str}\n```\n\nINSTRUCTIONS:\n{instructions}"}
        ]

        if error_history:
            architect_errors = [e for e in error_history if e.get('retry_stage') == 'architect']
            if architect_errors:
                feedback_parts = []
                for err in architect_errors[-2:]:
                    feedback_parts.append(self._generate_corrective_action(err))

                feedback_msg = "\n\n---\n\n".join(feedback_parts)
                messages.append({"role": "user", "content": feedback_msg})

        response, prompt_tokens, completion_tokens = self._call_llm(
            messages,
            model=model,
            temperature=1.0,
            response_format={"type": "json_object"}
        )

        self._track_tokens(prompt_tokens, completion_tokens)

        return ArchitectPlan.model_validate_json(response)

    def _editor_stage(
        self,
        context: str,
        architect_plan: ArchitectPlan,
        error_history: list[dict],
        model: str
    ) -> tuple[str, list[SearchReplaceEdit]]:
        """
        Stage 2: Editor - Generate search-replace edits.

        Returns tuple of (raw_response, edits).
        """
        user_prompt = EDITOR_USER_PROMPT.format(
            architect_plan=architect_plan.model_dump_json(indent=2),
            code_context=context
        )

        messages = [
            {"role": "system", "content": EDITOR_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ]

        if error_history:
            editor_errors = [e for e in error_history if e.get('retry_stage') == 'editor']
            if editor_errors:
                last_error = editor_errors[-1]
                feedback_msg = f"PREVIOUS EDIT FAILED:\n\n{last_error['feedback']}\n\nGenerate corrected diff:"
                messages.append({"role": "user", "content": feedback_msg})

                strategy = last_error.get('strategy', {})
                if 'add_constraint' in strategy:
                    messages[0]['content'] += f"\n\nCRITICAL: {strategy['add_constraint']}"

        response, prompt_tokens, completion_tokens = self._call_llm(
            messages,
            model=model,
            temperature=1.0,
            response_format=None
        )

        self._track_tokens(prompt_tokens, completion_tokens)

        edits = self.search_replace_parser.parse(response)

        if not edits:
            raise ValueError("No edits generated by editor")

        return response, edits

    def _call_llm(
        self,
        messages: list[dict],
        model: str,
        temperature: float,
        response_format: Optional[dict] = None,
        max_retries: int = 5
    ) -> tuple[str, int, int]:
        """
        Call OpenAI API with retry logic for rate limits.

        Returns: (response, prompt_tokens, completion_tokens)
        """
        for attempt in range(max_retries):
            try:
                kwargs = {
                    "messages": messages,
                    "model": model,
                    "temperature": temperature
                }

                if response_format:
                    kwargs["response_format"] = response_format

                chat_completion = self.client.chat.completions.create(**kwargs)

                response = chat_completion.choices[0].message.content
                return (
                    response,
                    chat_completion.usage.prompt_tokens,
                    chat_completion.usage.completion_tokens
                )

            except RateLimitError as e:
                if attempt < max_retries - 1:
                    wait_time = 2 ** (attempt + 1)
                    logger.warning(f"Rate limit. Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    raise

            except Exception as e:
                logger.exception(f"LLM error: {e}")
                raise

    def _format_edits(self, edits: list[SearchReplaceEdit]) -> str:
        """Format edits as a readable string."""
        formatted_parts = []
        for i, edit in enumerate(edits, 1):
            formatted_parts.append(f"=== Edit #{i} ===")
            formatted_parts.append("<<<<<<< SEARCH")
            formatted_parts.append(edit.search)
            formatted_parts.append("=======")
            formatted_parts.append(edit.replace)
            formatted_parts.append(">>>>>>> REPLACE")
            formatted_parts.append("")

        return "\n".join(formatted_parts)

    def _generate_failure_report(self, error_history: list[dict]) -> str:
        """Generate diagnostic report for failed edits."""
        report = "EDIT FAILED - Error History:\n\n"
        for i, err in enumerate(error_history):
            retry_stage = err.get('retry_stage', 'unknown')
            report += f"Attempt {i+1}: {err['type']} (retry_stage={retry_stage})\n"
            report += f"  {err['feedback'][:200]}...\n\n"
        return report

    def _track_tokens(self, prompt_tokens: int, completion_tokens: int):
        """Thread-safe token tracking."""
        with self._lock:
            self.total_input_tokens_used += prompt_tokens
            self.total_completion_tokens_used += completion_tokens

    def _find_entity_in_file_map(self, entity_name: str, file_map: FileMap):
        """Find entity in file map by name (function or class)."""
        for func in file_map.functions:
            if func.name == entity_name:
                return func

        for cls in file_map.classes:
            if cls.name == entity_name:
                return cls

        return None

    def _extract_context_for_editor(self, file_content: str, target_entities: list[str], file_map: FileMap) -> str:
        """
        Extract focused context: imports + target entities with surrounding lines.

        Reduces noise in large files by extracting only relevant code sections
        with RETRY_CONTEXT_WINDOW lines of context around each target entity.
        Falls back to full file if entities not found.

        Args:
            file_content: Full file content
            target_entities: Entity names to extract (functions/classes)
            file_map: FileMap with entity metadata

        Returns:
            Extracted context or full file if extraction fails
        """
        lines = file_content.split('\n')
        result_lines = []

        result_lines.append("# === IMPORTS ===")
        if file_map.imports:
            result_lines.append(file_map.imports.strip())
        result_lines.append("")

        extracted_count = 0
        for entity_name in target_entities:
            entity = self._find_entity_in_file_map(entity_name, file_map)

            if entity:
                # Calculate window (0-indexed)
                start_line = max(0, entity.line_start - 1 - RETRY_CONTEXT_WINDOW)
                end_line = min(len(lines), entity.line_end + RETRY_CONTEXT_WINDOW)

                result_lines.append(f"# === TARGET: {entity_name} (lines {entity.line_start}-{entity.line_end}) ===")
                result_lines.extend(lines[start_line:end_line])
                result_lines.append("")
                extracted_count += 1
            else:
                logger.warning(f"Entity '{entity_name}' not found in file map")

        if extracted_count == 0:
            logger.warning(f"No target entities found in file map, using full file")
            return file_content

        logger.info(f"Extracted context: {len(result_lines)} lines from {len(lines)} total ({extracted_count} entities)")
        return '\n'.join(result_lines)
