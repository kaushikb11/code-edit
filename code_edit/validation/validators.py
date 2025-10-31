"""Validation checks for edited code"""

import ast
import json
import logging
import os
import subprocess
import tempfile
from typing import Set

from ..constants import MAX_ENTITY_DELETIONS, RUFF_TIMEOUT_SECONDS
from ..types import ValidationError, ValidationResult

logger = logging.getLogger(__name__)


class ComprehensiveValidator:
    """
    Multi-level validation: syntax + structure + lint.

    Validation levels:
    1. Syntax (critical) - ast.parse()
    2. Structure (critical) - Check integrity
    3. Lint (critical errors only) - ruff F-errors
    """

    def __init__(self, enable_lint: bool = True):
        self.enable_lint = enable_lint

    def validate(self, original_code: str, edited_code: str, target_entities: list[str] = None) -> dict:
        """
        Run all validation checks.

        Returns:
            Dict with 'success', 'errors', 'warnings', 'all_checks' fields
        """
        results = {
            'success': True,
            'errors': [],
            'warnings': [],
            'all_checks': {}
        }

        # Check 1: Syntax (critical)
        syntax_result = self._check_syntax(edited_code)
        results['all_checks']['syntax'] = syntax_result
        if not syntax_result['passed']:
            results['success'] = False
            results['errors'].append({
                'check': 'syntax',
                'details': syntax_result
            })
            return results  # Early return - no point checking further

        # Check 2: Structure (critical)
        structure_result = self._check_structure(original_code, edited_code)
        results['all_checks']['structure'] = structure_result
        if not structure_result['passed']:
            results['success'] = False
            results['errors'].append({
                'check': 'structure',
                'details': structure_result
            })

        # Check 2.5: Location validation (critical if target_entities provided)
        if target_entities:
            location_result = self._check_location(original_code, edited_code, target_entities)
            results['all_checks']['location'] = location_result
            if not location_result['passed']:
                results['success'] = False
                results['errors'].append({
                    'check': 'location',
                    'details': location_result
                })

        # Check 3: Linting (critical errors only)
        if self.enable_lint:
            lint_result = self._check_lint(edited_code)
            results['all_checks']['lint'] = lint_result
            if not lint_result['passed'] and lint_result.get('critical_issues'):
                results['success'] = False
                results['errors'].append({
                    'check': 'lint',
                    'details': lint_result
                })
            elif not lint_result['passed']:
                results['warnings'].append({
                    'check': 'lint',
                    'details': lint_result
                })

        return results

    def _check_syntax(self, code: str) -> dict:
        """Validate Python syntax using ast.parse()."""
        try:
            ast.parse(code)
            return {
                'passed': True,
                'message': 'Syntax valid'
            }
        except SyntaxError as e:
            return {
                'passed': False,
                'message': f'Syntax error at line {e.lineno}: {e.msg}',
                'line': e.lineno,
                'error_type': type(e).__name__,
                'error_msg': e.msg,
                'recovery_hint': 'Check indentation, brackets, quotes, colons'
            }

    def _check_structure(self, original: str, edited: str) -> dict:
        """Validate structural integrity - ensure not too many changes."""
        try:
            # Parse both
            orig_tree = ast.parse(original)
            edit_tree = ast.parse(edited)

            # Extract entities (classes and functions)
            orig_entities = self._extract_entities(orig_tree)
            edit_entities = self._extract_entities(edit_tree)

            # Check deletions
            deleted = orig_entities - edit_entities
            added = edit_entities - orig_entities

            # Too many deletions is suspicious
            if len(deleted) > MAX_ENTITY_DELETIONS:
                return {
                    'passed': False,
                    'message': f'Too many entities deleted: {list(deleted)[:5]}',
                    'deleted_count': len(deleted),
                    'deleted_entities': list(deleted)[:10],
                    'recovery_hint': 'Ensure you are not removing unrelated code'
                }

            # Check for empty file
            if not edited.strip():
                return {
                    'passed': False,
                    'message': 'Generated empty file',
                    'recovery_hint': 'Generate complete code'
                }

            # Check something changed
            if edited.strip() == original.strip():
                return {
                    'passed': False,
                    'message': 'No changes made',
                    'recovery_hint': 'Apply the requested changes'
                }

            return {
                'passed': True,
                'message': f'Structure OK (deleted: {len(deleted)}, added: {len(added)})',
                'deleted': list(deleted),
                'added': list(added)
            }

        except SyntaxError:
            # If edit has syntax error, structure check will fail
            # But that's caught by syntax check
            return {'passed': True, 'message': 'Structure check skipped (syntax error)'}
        except Exception as e:
            logger.warning(f"Structure check failed: {e}")
            return {'passed': True, 'message': 'Structure check skipped'}

    def _check_location(self, original: str, edited: str, target_entities: list[str]) -> dict:
        """
        Validate that edits were applied to the correct entities.

        This check catches the common failure mode where:
        - Edit has valid syntax
        - But was applied to the wrong class/function
        - Due to similar code patterns elsewhere in the file

        Args:
            original: Original code
            edited: Edited code
            target_entities: List of entity names that should have been modified

        Returns:
            dict with 'passed', 'message', and optionally error details
        """
        try:
            orig_tree = ast.parse(original)
            edit_tree = ast.parse(edited)

            # Find all entities that were actually modified
            modified_entities = self._find_modified_entities(orig_tree, edit_tree, original, edited)

            # Check if any target entities were modified
            target_modified = []
            for entity_name in target_entities:
                if entity_name in modified_entities:
                    target_modified.append(entity_name)

            # If no target entities were modified, this is a wrong-location error
            if not target_modified and modified_entities:
                return {
                    'passed': False,
                    'message': f'Edits applied to wrong entities',
                    'target_entities': target_entities,
                    'modified_entities': list(modified_entities),
                    'recovery_hint': f'Your SEARCH block matched {", ".join(list(modified_entities)[:3])} instead of {", ".join(target_entities[:3])}. Add more context to make search unique.'
                }

            # If target entities were modified, check if OTHER entities were also modified
            unexpected_modifications = modified_entities - set(target_entities)
            if unexpected_modifications and len(unexpected_modifications) > 2:
                # Allow some collateral modifications (dependencies, helpers)
                # But if many unexpected entities changed, something is wrong
                return {
                    'passed': False,
                    'message': f'Too many unrelated entities modified',
                    'target_entities': target_entities,
                    'unexpected_modifications': list(unexpected_modifications)[:5],
                    'recovery_hint': f'Expected to modify only {", ".join(target_entities)}, but {len(unexpected_modifications)} other entities were changed. Review your edits.'
                }

            # Success: target entities were modified, no unexpected mass changes
            return {
                'passed': True,
                'message': f'Location OK: Modified {", ".join(target_modified) if target_modified else "expected entities"}',
                'modified_entities': list(modified_entities)
            }

        except SyntaxError:
            # Skip location check if syntax error (caught earlier)
            return {'passed': True, 'message': 'Location check skipped (syntax error)'}
        except Exception as e:
            logger.warning(f"Location check failed: {e}")
            return {'passed': True, 'message': f'Location check skipped: {e}'}

    def _find_modified_entities(self, orig_tree, edit_tree, orig_code: str, edit_code: str) -> set:
        """
        Find which entities (classes/functions) were modified.

        Returns set of entity names that have different AST.
        """
        modified = set()

        # Extract all entities from both trees
        orig_entities = {}
        for node in ast.walk(orig_tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                # Store top-level entities only (not nested)
                if isinstance(node, ast.ClassDef) or (hasattr(node, 'parent') and not isinstance(getattr(node, 'parent', None), ast.ClassDef)):
                    orig_entities[node.name] = ast.dump(node)

        edit_entities = {}
        for node in ast.walk(edit_tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                # Store top-level entities only
                if isinstance(node, ast.ClassDef) or (hasattr(node, 'parent') and not isinstance(getattr(node, 'parent', None), ast.ClassDef)):
                    edit_entities[node.name] = ast.dump(node)

        # Find entities with different AST
        for name in orig_entities:
            if name in edit_entities:
                if orig_entities[name] != edit_entities[name]:
                    modified.add(name)
            # If entity was deleted, it's also considered "modified"
            else:
                modified.add(name)

        # Also check for newly added entities
        for name in edit_entities:
            if name not in orig_entities:
                modified.add(name)

        return modified

    def _check_lint(self, code: str) -> dict:
        """
        Run linting with ruff.

        Only flag F-errors (undefined variables, syntax issues, etc)
        as critical. E and W errors are warnings only.
        """
        try:
            # Check if ruff is available
            result = subprocess.run(
                ['ruff', '--version'],
                capture_output=True,
                timeout=2
            )
            if result.returncode != 0:
                return {'passed': True, 'message': 'Linting skipped (ruff not installed)'}
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return {'passed': True, 'message': 'Linting skipped (ruff not available)'}

        try:
            # Write code to temp file
            with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
                f.write(code)
                temp_path = f.name

            # Run ruff (select only critical rules: F = pyflakes)
            result = subprocess.run(
                ['ruff', 'check', temp_path, '--output-format=json', '--select=F'],
                capture_output=True,
                text=True,
                timeout=RUFF_TIMEOUT_SECONDS
            )

            os.unlink(temp_path)

            if result.returncode == 0:
                return {
                    'passed': True,
                    'message': 'No critical linting issues'
                }

            # Parse issues
            try:
                issues = json.loads(result.stdout) if result.stdout else []
            except json.JSONDecodeError:
                return {'passed': True, 'message': 'Lint check skipped (parse error)'}

            # All F-errors are critical
            if issues:
                return {
                    'passed': False,
                    'critical_issues': True,
                    'message': f'{len(issues)} critical lint errors',
                    'issues': self._format_lint_issues(issues[:5]),
                    'recovery_hint': self._generate_lint_hints(issues[:3])
                }

            return {
                'passed': True,
                'message': 'No critical linting issues'
            }

        except subprocess.TimeoutExpired:
            logger.warning("Lint check timed out")
            return {'passed': True, 'message': 'Lint check timed out'}
        except Exception as e:
            logger.warning(f"Lint check error: {e}")
            return {'passed': True, 'message': f'Lint check skipped: {e}'}

    def _extract_entities(self, tree) -> Set[str]:
        """Extract all class and function names from AST."""
        entities = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                entities.add(node.name)
        return entities

    def _format_lint_issues(self, issues: list) -> list:
        """Format lint issues for display."""
        formatted = []
        for issue in issues:
            formatted.append({
                'code': issue.get('code', 'unknown'),
                'message': issue.get('message', ''),
                'line': issue.get('location', {}).get('row', '?'),
                'column': issue.get('location', {}).get('column', '?')
            })
        return formatted

    def _generate_lint_hints(self, issues: list) -> str:
        """Generate actionable hints from lint issues."""
        hints = []
        for issue in issues:
            code = issue.get('code', '')
            msg = issue.get('message', '')
            line = issue.get('location', {}).get('row', '?')

            # Common hints for F-errors
            if code.startswith('F821'):
                hints.append(f"Line {line}: Undefined variable - {msg}")
            elif code.startswith('F401'):
                hints.append(f"Line {line}: Unused import - {msg}")
            else:
                hints.append(f"Line {line}: {msg} ({code})")

        return '\n'.join(hints) if hints else 'Fix linting errors'
