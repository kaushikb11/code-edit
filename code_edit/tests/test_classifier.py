"""Unit tests for ErrorClassifier"""

import pytest

from agent_challenge.exceptions import (
    AmbiguousSearchError,
    EditSyntaxError,
    EntityNotFoundError,
    FileMapBuildError,
    SearchNotFoundError,
)
from agent_challenge.validation.classifier import ErrorClassifier


class TestErrorClassifier:

    @pytest.fixture
    def classifier(self):
        return ErrorClassifier()

    def test_pattern_same_error_repeated_three_times(self, classifier):
        """Test detection of same error 3 times in a row"""
        error_history = [
            {'type': 'SEARCH_NOT_FOUND'},
            {'type': 'SEARCH_NOT_FOUND'},
            {'type': 'SEARCH_NOT_FOUND'},
        ]

        pattern = classifier._analyze_error_patterns(error_history)

        assert pattern['pattern_detected'] is True
        assert pattern['pattern_type'] == 'same_error_repeated'
        assert pattern['should_abort'] is True
        assert 'ABORT' in pattern['feedback']

    def test_pattern_oscillating_errors(self, classifier):
        """Test detection of oscillating errors (A→B→A)"""
        error_history = [
            {'type': 'SEARCH_NOT_FOUND'},
            {'type': 'SYNTAX_ERROR'},
            {'type': 'SEARCH_NOT_FOUND'},
        ]

        pattern = classifier._analyze_error_patterns(error_history)

        assert pattern['pattern_detected'] is True
        assert pattern['pattern_type'] == 'oscillating'
        assert pattern['should_abort'] is True
        assert 'oscillating' in pattern['feedback'].lower()

    def test_pattern_multiple_search_not_found(self, classifier):
        """Test detection of multiple SEARCH_NOT_FOUND errors"""
        error_history = [
            {'type': 'SEARCH_NOT_FOUND'},
            {'type': 'SEARCH_NOT_FOUND'},
        ]

        pattern = classifier._analyze_error_patterns(error_history)

        assert pattern['pattern_detected'] is True
        assert pattern['pattern_type'] == 'hopeless_search'
        assert 'SEARCH_NOT_FOUND occurred 2 times' in pattern['feedback']

    def test_pattern_no_pattern_detected(self, classifier):
        """Test that no pattern is detected with different errors"""
        error_history = [
            {'type': 'SEARCH_NOT_FOUND'},
            {'type': 'SYNTAX_ERROR'},
        ]

        pattern = classifier._analyze_error_patterns(error_history)

        assert pattern['pattern_detected'] is False

    def test_pattern_single_error_no_pattern(self, classifier):
        """Test that single error doesn't trigger pattern detection"""
        error_history = [
            {'type': 'SEARCH_NOT_FOUND'},
        ]

        pattern = classifier._analyze_error_patterns(error_history)

        assert pattern['pattern_detected'] is False

    def test_classify_search_not_found(self, classifier):
        """Test classification of SearchNotFoundError"""
        error = SearchNotFoundError("x = 1", "Not found")
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'SEARCH_NOT_FOUND'
        assert result['retry_stage'] == 'editor'
        assert 'search block was not found' in result['feedback'].lower()
        assert 'indentation mismatch' in result['feedback'].lower()

    def test_classify_ambiguous_search(self, classifier):
        """Test classification of AmbiguousSearchError"""
        error = AmbiguousSearchError("return 1", count=3)
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'AMBIGUOUS_SEARCH'
        assert result['retry_stage'] == 'editor'
        assert '3 locations' in result['feedback']
        assert 'MORE surrounding lines' in result['feedback']

    def test_classify_syntax_error(self, classifier):
        """Test classification of EditSyntaxError"""
        syntax_error = SyntaxError("invalid syntax")
        syntax_error.lineno = 5
        syntax_error.msg = "invalid syntax"
        error = EditSyntaxError(syntax_error, edit_number=2)
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'EDIT_SYNTAX_ERROR'
        assert result['retry_stage'] == 'editor'
        assert 'Line 5' in result['feedback']
        assert 'Edit #2' in result['feedback']

    def test_classify_entity_not_found(self, classifier):
        """Test classification of EntityNotFoundError"""
        error = EntityNotFoundError("MyClass")
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'ENTITY_NOT_FOUND'
        assert result['retry_stage'] == 'editor'
        assert 'MyClass' in result['feedback']

    def test_classify_file_map_build_error(self, classifier):
        """Test classification of FileMapBuildError"""
        error = FileMapBuildError(file_path="test.py", message="Syntax error")
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'FILE_MAP_BUILD_FAILED'
        assert result['retry_stage'] == 'architect'
        assert 'test.py' in result['feedback']

    def test_classify_empty_response_value_error(self, classifier):
        """Test classification of ValueError with 'empty' message"""
        error = ValueError("Response is empty")
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'EMPTY_RESPONSE'
        assert result['retry_stage'] == 'editor'

    def test_classify_no_edits_value_error(self, classifier):
        """Test classification of ValueError with 'no edits' message"""
        error = ValueError("No edits found")
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'NO_EDITS_GENERATED'
        assert result['retry_stage'] == 'editor'
        assert 'SEARCH/REPLACE' in result['feedback']

    def test_classify_unknown_error(self, classifier):
        """Test classification of unknown exception types"""
        error = RuntimeError("Something went wrong")
        context = {}

        result = classifier.classify(error, context)

        assert result['type'] == 'UNKNOWN_ERROR'
        assert result['retry_stage'] == 'architect'
        assert 'RuntimeError' in result['feedback']

    def test_classify_with_pattern_detection_abort(self, classifier):
        """Test that pattern detection changes retry_stage to abort"""
        error = SearchNotFoundError("x = 1", "Not found")
        context = {
            'error_history': [
                {'type': 'SEARCH_NOT_FOUND'},
                {'type': 'SEARCH_NOT_FOUND'},
                {'type': 'SEARCH_NOT_FOUND'},
            ]
        }

        result = classifier.classify(error, context)

        assert result['retry_stage'] == 'abort'
        assert 'ABORT' in result['feedback']

    def test_classify_without_error_history(self, classifier):
        """Test classification without error history"""
        error = SearchNotFoundError("x = 1", "Not found")
        context = {}

        result = classifier.classify(error, context)

        assert result['retry_stage'] == 'editor'
        assert 'ABORT' not in result['feedback']

    def test_classify_from_validation_success(self, classifier):
        """Test that successful validation returns None"""
        validation_result = {
            'success': True,
            'errors': [],
            'all_checks': {}
        }
        context = {}

        result = classifier.classify_from_validation(validation_result, context)

        assert result is None

    def test_classify_from_validation_syntax_error(self, classifier):
        """Test classification of syntax error from validation"""
        validation_result = {
            'success': False,
            'errors': [
                {
                    'check': 'syntax',
                    'details': {
                        'line': 10,
                        'error_msg': 'unexpected EOF',
                        'recovery_hint': 'Check brackets'
                    }
                }
            ],
            'all_checks': {}
        }
        context = {}

        result = classifier.classify_from_validation(validation_result, context)

        assert result is not None
        assert result['type'] == 'SYNTAX_ERROR'
        assert result['retry_stage'] == 'editor'
        assert 'Line 10' in result['feedback']

    def test_classify_from_validation_lint_error(self, classifier):
        """Test classification of lint error from validation"""
        validation_result = {
            'success': False,
            'errors': [
                {
                    'check': 'lint',
                    'details': {
                        'issues': [
                            {'line': 5, 'message': 'Undefined name', 'code': 'F821'}
                        ],
                        'recovery_hint': 'Fix undefined variables'
                    }
                }
            ],
            'all_checks': {}
        }
        context = {}

        result = classifier.classify_from_validation(validation_result, context)

        assert result is not None
        assert result['type'] == 'LINT_ERROR'
        assert result['retry_stage'] == 'editor'
        assert 'Linting errors' in result['feedback']

    def test_classify_from_validation_structure_error(self, classifier):
        """Test classification of structure error from validation"""
        validation_result = {
            'success': False,
            'errors': [
                {
                    'check': 'structure',
                    'details': {
                        'message': 'Too many entities deleted',
                        'recovery_hint': 'Ensure you are not removing unrelated code'
                    }
                }
            ],
            'all_checks': {}
        }
        context = {}

        result = classifier.classify_from_validation(validation_result, context)

        assert result is not None
        assert result['type'] == 'STRUCTURE_ERROR'
        assert result['retry_stage'] == 'architect'
        assert result['strategy']['expand_context'] is True

    def test_classify_from_validation_location_error(self, classifier):
        """Test classification of location error from validation"""
        validation_result = {
            'success': False,
            'errors': [
                {
                    'check': 'location',
                    'details': {
                        'message': 'Edits applied to wrong entities',
                        'target_entities': ['function_a'],
                        'modified_entities': ['function_b'],
                        'recovery_hint': 'Add more context'
                    }
                }
            ],
            'all_checks': {}
        }
        context = {}

        result = classifier.classify_from_validation(validation_result, context)

        assert result is not None
        assert result['type'] == 'WRONG_LOCATION'
        assert result['retry_stage'] == 'architect'
        assert 'WRONG entities' in result['feedback']
        assert 'function_a' in result['feedback']

    def test_classify_from_validation_with_pattern_abort(self, classifier):
        """Test that pattern detection changes retry_stage to abort in validation"""
        validation_result = {
            'success': False,
            'errors': [
                {
                    'check': 'syntax',
                    'details': {
                        'line': 10,
                        'error_msg': 'unexpected EOF',
                        'recovery_hint': 'Check brackets'
                    }
                }
            ],
            'all_checks': {}
        }
        context = {
            'error_history': [
                {'type': 'SYNTAX_ERROR'},
                {'type': 'SYNTAX_ERROR'},
                {'type': 'SYNTAX_ERROR'},
            ]
        }

        result = classifier.classify_from_validation(validation_result, context)

        assert result['retry_stage'] == 'abort'
        assert 'ABORT' in result['feedback']

    def test_format_syntax_feedback(self, classifier):
        """Test syntax feedback formatting"""
        details = {
            'line': 15,
            'error_msg': 'invalid syntax',
            'recovery_hint': 'Check colons'
        }

        feedback = classifier._format_syntax_feedback(details)

        assert 'Line 15' in feedback
        assert 'invalid syntax' in feedback
        assert 'Check colons' in feedback

    def test_format_lint_feedback(self, classifier):
        """Test lint feedback formatting"""
        details = {
            'issues': [
                {'line': 5, 'message': 'Undefined', 'code': 'F821'},
                {'line': 10, 'message': 'Unused import', 'code': 'F401'},
            ],
            'recovery_hint': 'Fix imports'
        }

        feedback = classifier._format_lint_feedback(details)

        assert 'Line 5' in feedback
        assert 'Undefined' in feedback
        assert 'Line 10' in feedback
        assert 'Fix imports' in feedback

    def test_format_structure_feedback(self, classifier):
        """Test structure feedback formatting"""
        details = {
            'message': 'Too many deletions',
            'recovery_hint': 'Review changes'
        }

        feedback = classifier._format_structure_feedback(details)

        assert 'Too many deletions' in feedback
        assert 'Review changes' in feedback

    def test_format_location_feedback_wrong_entity(self, classifier):
        """Test location feedback for wrong entity modification"""
        details = {
            'target_entities': ['MyClass'],
            'modified_entities': ['OtherClass'],
            'recovery_hint': 'Add context'
        }

        feedback = classifier._format_location_feedback(details)

        assert 'WRONG entities' in feedback
        assert 'MyClass' in feedback
        assert 'OtherClass' in feedback
        assert 'SEARCH block' in feedback

    def test_format_location_feedback_too_many_modifications(self, classifier):
        """Test location feedback for too many modifications"""
        details = {
            'target_entities': ['func_a'],
            'modified_entities': ['func_a', 'func_b', 'func_c'],
            'unexpected_modifications': ['func_b', 'func_c'],
            'recovery_hint': 'Be more specific'
        }

        feedback = classifier._format_location_feedback(details)

        assert 'MORE entities than expected' in feedback
        assert 'func_a' in feedback
        assert 'func_b' in feedback

    @pytest.mark.parametrize("exception_type,expected_retry_stage", [
        (SearchNotFoundError("x", "msg"), 'editor'),
        (AmbiguousSearchError("x", 2, "msg"), 'editor'),
        (EntityNotFoundError("MyClass"), 'editor'),
        (FileMapBuildError(), 'architect'),
    ])
    def test_exception_retry_stages(self, classifier, exception_type, expected_retry_stage):
        """Test that different exceptions map to correct retry stages"""
        context = {}

        result = classifier.classify(exception_type, context)

        assert result['retry_stage'] == expected_retry_stage

    def test_classify_with_empty_context(self, classifier):
        """Test classification with empty context"""
        error = SearchNotFoundError("x = 1", "Not found")
        context = {}

        result = classifier.classify(error, context)

        assert result is not None
        assert 'type' in result
        assert 'retry_stage' in result
        assert 'feedback' in result

    def test_pattern_detection_ignores_short_history(self, classifier):
        """Test that pattern detection needs at least 2 errors"""
        error_history = [
            {'type': 'SEARCH_NOT_FOUND'},
        ]

        pattern = classifier._analyze_error_patterns(error_history)

        assert pattern['pattern_detected'] is False
