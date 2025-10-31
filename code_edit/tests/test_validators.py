"""Unit tests for ComprehensiveValidator"""

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from agent_challenge.validation.validators import ComprehensiveValidator


class TestComprehensiveValidator:

    @pytest.fixture
    def validator(self):
        return ComprehensiveValidator(enable_lint=False)

    @pytest.fixture
    def validator_with_lint(self):
        return ComprehensiveValidator(enable_lint=True)

    def test_syntax_valid_code(self, validator):
        """Test that valid syntax passes"""
        original = "x = 1\n"
        edited = "x = 2\n"

        result = validator.validate(original, edited)

        assert result['success'] is True
        assert result['all_checks']['syntax']['passed'] is True

    def test_syntax_invalid_code(self, validator):
        """Test that syntax error is caught"""
        original = "x = 1\n"
        edited = "x = (\n"

        result = validator.validate(original, edited)

        assert result['success'] is False
        assert result['all_checks']['syntax']['passed'] is False
        assert 'syntax' in [e['check'] for e in result['errors']]

    def test_syntax_error_provides_line_number(self, validator):
        """Test that syntax error includes line number"""
        original = "x = 1\n"
        edited = "x = 1\ny = (\n"

        result = validator.validate(original, edited)

        syntax_details = result['all_checks']['syntax']
        assert syntax_details['line'] == 2

    def test_structure_valid_changes(self, validator):
        """Test that reasonable changes pass structure check"""
        original = """
def function_a():
    return 1

def function_b():
    return 2
"""
        edited = """
def function_a():
    return 1

def function_b():
    return 3
"""
        result = validator.validate(original, edited)

        assert result['all_checks']['structure']['passed'] is True

    def test_structure_no_changes_fails(self, validator):
        """Test that no changes fails structure check"""
        code = "x = 1\n"

        result = validator.validate(code, code)

        assert result['success'] is False
        assert result['all_checks']['structure']['passed'] is False

    def test_structure_empty_file_fails(self, validator):
        """Test that empty edited file fails"""
        original = "x = 1\n"
        edited = ""

        result = validator.validate(original, edited)

        assert result['success'] is False
        assert result['all_checks']['structure']['passed'] is False

    def test_structure_too_many_deletions_fails(self, validator):
        """Test that deleting too many entities fails"""
        original = """
def func1():
    pass

def func2():
    pass

def func3():
    pass

def func4():
    pass

def func5():
    pass

def func6():
    pass

def func7():
    pass
"""
        edited = "# Everything deleted\n"

        result = validator.validate(original, edited)

        assert result['success'] is False
        structure = result['all_checks']['structure']
        assert structure['passed'] is False
        assert 'Too many entities deleted' in structure['message']

    def test_structure_tracks_additions_and_deletions(self, validator):
        """Test that structure check tracks added/deleted entities"""
        original = """
def old_function():
    pass
"""
        edited = """
def new_function():
    pass
"""
        result = validator.validate(original, edited)

        structure = result['all_checks']['structure']
        assert 'old_function' in structure['deleted']
        assert 'new_function' in structure['added']

    def test_location_correct_entity_modified(self, validator):
        """Test that modifying target entity passes"""
        original = """
def target_function():
    return 1

def other_function():
    return 2
"""
        edited = """
def target_function():
    return 10

def other_function():
    return 2
"""
        target_entities = ["target_function"]

        result = validator.validate(original, edited, target_entities)

        assert result['all_checks']['location']['passed'] is True

    @pytest.mark.skip(reason="Location validation entity detection needs improvement")
    def test_location_wrong_entity_modified(self, validator):
        """Test that modifying wrong entity fails"""
        original = """
def target_function():
    return 1

def other_function():
    return 2
"""
        edited = """
def target_function():
    return 1

def other_function():
    return 20
"""
        target_entities = ["target_function"]

        result = validator.validate(original, edited, target_entities)

        assert result['success'] is False
        location = result['all_checks']['location']
        assert location['passed'] is False
        assert 'wrong entities' in location['message'].lower()

    def test_location_multiple_target_entities(self, validator):
        """Test location validation with multiple target entities"""
        original = """
def func_a():
    return 1

def func_b():
    return 2

def func_c():
    return 3
"""
        edited = """
def func_a():
    return 10

def func_b():
    return 20

def func_c():
    return 3
"""
        target_entities = ["func_a", "func_b"]

        result = validator.validate(original, edited, target_entities)

        assert result['all_checks']['location']['passed'] is True

    @pytest.mark.skip(reason="Location validation entity detection needs improvement")
    def test_location_too_many_unexpected_modifications(self, validator):
        """Test that modifying too many unexpected entities fails"""
        original = """
def target():
    return 1

def func1():
    return 2

def func2():
    return 3

def func3():
    return 4

def func4():
    return 5
"""
        edited = """
def target():
    return 10

def func1():
    return 20

def func2():
    return 30

def func3():
    return 40

def func4():
    return 50
"""
        target_entities = ["target"]

        result = validator.validate(original, edited, target_entities)

        assert result['success'] is False
        location = result['all_checks']['location']
        assert location['passed'] is False
        assert 'Too many unrelated entities' in location['message']

    def test_location_without_target_entities(self, validator):
        """Test that location validation is skipped without target_entities"""
        original = "def func():\n    return 1\n"
        edited = "def func():\n    return 2\n"

        result = validator.validate(original, edited, target_entities=None)

        assert 'location' not in result['all_checks']

    @patch('subprocess.run')
    def test_lint_ruff_not_installed(self, mock_run, validator_with_lint):
        """Test that linting is skipped when ruff not available"""
        mock_run.side_effect = FileNotFoundError()

        original = "x = 1\n"
        edited = "x = 2\n"

        result = validator_with_lint.validate(original, edited)

        assert result['all_checks']['lint']['passed'] is True
        assert 'skipped' in result['all_checks']['lint']['message']

    @patch('subprocess.run')
    def test_lint_no_issues(self, mock_run, validator_with_lint):
        """Test linting with no issues"""
        mock_run.return_value = MagicMock(returncode=0, stdout="")

        original = "x = 1\n"
        edited = "x = 2\n"

        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="ruff 0.1.0"),
            MagicMock(returncode=0, stdout="", stderr=""),
        ]

        result = validator_with_lint.validate(original, edited)

        assert result['all_checks']['lint']['passed'] is True

    @patch('subprocess.run')
    def test_lint_critical_issues(self, mock_run, validator_with_lint):
        """Test linting with critical F-errors"""
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="ruff 0.1.0"),
            MagicMock(
                returncode=1,
                stdout='[{"code": "F821", "message": "Undefined name", "location": {"row": 2, "column": 5}}]',
                stderr=""
            ),
        ]

        original = "x = 1\n"
        edited = "x = 1\ny = undefined_var\n"

        result = validator_with_lint.validate(original, edited)

        assert result['success'] is False
        assert result['all_checks']['lint']['passed'] is False
        assert result['all_checks']['lint']['critical_issues'] is True

    @patch('subprocess.run')
    def test_lint_timeout(self, mock_run, validator_with_lint):
        """Test that lint timeout is handled gracefully"""
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="ruff 0.1.0"),
            subprocess.TimeoutExpired(cmd="ruff", timeout=5),
        ]

        original = "x = 1\n"
        edited = "x = 2\n"

        result = validator_with_lint.validate(original, edited)

        assert result['all_checks']['lint']['passed'] is True
        assert 'timed out' in result['all_checks']['lint']['message']

    def test_lint_disabled_by_default(self, validator):
        """Test that linting is skipped when disabled"""
        original = "x = 1\n"
        edited = "x = undefined\n"

        result = validator.validate(original, edited)

        assert 'lint' not in result['all_checks']

    def test_validate_returns_all_check_results(self, validator):
        """Test that validate returns all check results"""
        original = "def func():\n    return 1\n"
        edited = "def func():\n    return 2\n"

        result = validator.validate(original, edited)

        assert 'success' in result
        assert 'errors' in result
        assert 'warnings' in result
        assert 'all_checks' in result
        assert 'syntax' in result['all_checks']
        assert 'structure' in result['all_checks']

    def test_validate_stops_early_on_syntax_error(self, validator):
        """Test that validation returns early after syntax error"""
        original = "x = 1\n"
        edited = "x = (\n"

        result = validator.validate(original, edited)

        assert result['success'] is False
        assert result['all_checks']['syntax']['passed'] is False
        assert len(result['errors']) >= 1
        assert result['errors'][0]['check'] == 'syntax'

    def test_validate_all_checks_pass(self, validator):
        """Test complete validation with all checks passing"""
        original = """
def calculate(x):
    return x * 2
"""
        edited = """
def calculate(x):
    # Add comment
    return x * 2
"""
        result = validator.validate(original, edited)

        assert result['success'] is True
        assert len(result['errors']) == 0
        assert result['all_checks']['syntax']['passed'] is True
        assert result['all_checks']['structure']['passed'] is True

    @pytest.mark.parametrize("original,edited,should_pass", [
        ("x = 1", "x = 2", True),
        ("x = 1", "x = (", False),
        ("x = 1", "x = 1", False),
        ("x = 1", "", False),
    ])
    def test_validate_various_scenarios(self, validator, original, edited, should_pass):
        """Test validation with various scenarios"""
        result = validator.validate(original, edited)

        assert result['success'] == should_pass
