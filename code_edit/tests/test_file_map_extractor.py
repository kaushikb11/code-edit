"""Unit tests for FileMapExtractor"""

import pytest

from agent_challenge.core.extractor import FileMapExtractor


class TestFileMapExtractor:

    @pytest.fixture
    def extractor(self):
        return FileMapExtractor()

    def test_extract_simple_function(self, extractor):
        """Test extracting a simple function"""
        code = """
def simple_function():
    return 42
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 1
        assert file_map.functions[0].name == "simple_function"
        assert file_map.functions[0].line_start == 2
        assert "def simple_function()" in file_map.functions[0].signature

    def test_extract_function_with_parameters(self, extractor):
        """Test extracting function with parameters"""
        code = """
def calculate(x, y):
    return x + y
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 1
        assert file_map.functions[0].name == "calculate"
        assert "x, y" in file_map.functions[0].signature

    def test_extract_multiple_functions(self, extractor):
        """Test extracting multiple functions"""
        code = """
def func_a():
    return 1

def func_b():
    return 2

def func_c():
    return 3
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 3
        names = [f.name for f in file_map.functions]
        assert "func_a" in names
        assert "func_b" in names
        assert "func_c" in names


    def test_extract_simple_class(self, extractor):
        """Test extracting a simple class"""
        code = """
class MyClass:
    pass
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.classes) == 1
        assert file_map.classes[0].name == "MyClass"
        assert file_map.classes[0].line_start == 2

    def test_extract_class_with_methods(self, extractor):
        """Test extracting class with methods"""
        code = """
class Calculator:
    def add(self, a, b):
        return a + b

    def subtract(self, a, b):
        return a - b
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.classes) == 1
        assert file_map.classes[0].name == "Calculator"
        assert len(file_map.classes[0].methods) == 2

        method_names = [m.name for m in file_map.classes[0].methods]
        assert "add" in method_names
        assert "subtract" in method_names

    def test_extract_class_with_inheritance(self, extractor):
        """Test extracting class with base classes"""
        code = """
class BaseClass:
    pass

class DerivedClass(BaseClass):
    pass
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.classes) == 2
        derived = [c for c in file_map.classes if c.name == "DerivedClass"][0]
        assert "BaseClass" in derived.bases

    def test_extract_class_with_docstring(self, extractor):
        """Test extracting class docstring"""
        code = '''
class MyClass:
    """This is a docstring"""
    pass
'''
        file_map = extractor.build_file_map(code)

        assert len(file_map.classes) == 1
        assert file_map.classes[0].docstring is not None
        assert "This is a docstring" in file_map.classes[0].docstring


    def test_extract_imports(self, extractor):
        """Test extracting import statements"""
        code = """
import os
import sys
from typing import List, Dict
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.imports) == 3
        assert "import os" in file_map.imports
        assert "import sys" in file_map.imports
        assert "from typing import List, Dict" in file_map.imports

    def test_extract_with_no_imports(self, extractor):
        """Test code without imports"""
        code = """
def function():
    return 1
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.imports) == 0


    def test_extract_function_docstring(self, extractor):
        """Test extracting function docstring"""
        code = '''
def my_function():
    """This is a function docstring"""
    return 42
'''
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 1
        assert file_map.functions[0].docstring is not None
        assert "This is a function docstring" in file_map.functions[0].docstring

    def test_extract_function_without_docstring(self, extractor):
        """Test function without docstring"""
        code = """
def my_function():
    return 42
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 1
        assert file_map.functions[0].docstring is None

    def test_docstring_truncated_at_200_chars(self, extractor):
        """Test that long docstrings are truncated"""
        long_docstring = "a" * 300
        code = f'''
def my_function():
    """{long_docstring}"""
    return 42
'''
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions[0].docstring) <= 200


    def test_extract_function_calls(self, extractor):
        """Test extracting function calls"""
        code = """
def helper():
    return 1

def main():
    result = helper()
    return result
"""
        file_map = extractor.build_file_map(code)

        main_func = [f for f in file_map.functions if f.name == "main"][0]
        assert "helper" in main_func.calls

    def test_extract_multiple_calls(self, extractor):
        """Test extracting multiple function calls"""
        code = """
def func_a():
    return 1

def func_b():
    return 2

def main():
    x = func_a()
    y = func_b()
    return x + y
"""
        file_map = extractor.build_file_map(code)

        main_func = [f for f in file_map.functions if f.name == "main"][0]
        assert "func_a" in main_func.calls
        assert "func_b" in main_func.calls

    def test_build_call_graph(self, extractor):
        """Test building complete call graph"""
        code = """
def func_a():
    return func_b()

def func_b():
    return 1
"""
        file_map = extractor.build_file_map(code)

        assert "func_a" in file_map.dependencies.call_graph
        assert "func_b" in file_map.dependencies.call_graph["func_a"]

    def test_reverse_dependencies_called_by(self, extractor):
        """Test that called_by field is populated"""
        code = """
def helper():
    return 1

def main():
    return helper()
"""
        file_map = extractor.build_file_map(code)

        helper_func = [f for f in file_map.functions if f.name == "helper"][0]
        assert "main" in helper_func.called_by


    def test_extract_decorators(self, extractor):
        """Test extracting function decorators"""
        code = """
@property
def my_property(self):
    return self._value
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 1
        assert "@property" in file_map.functions[0].decorators

    def test_extract_multiple_decorators(self, extractor):
        """Test extracting multiple decorators"""
        code = """
@staticmethod
@lru_cache(maxsize=128)
def cached_function():
    return 42
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions[0].decorators) == 2
        assert any("@staticmethod" in d for d in file_map.functions[0].decorators)
        assert any("@lru_cache" in d for d in file_map.functions[0].decorators)


    def test_file_stats_basic(self, extractor):
        """Test basic file stats"""
        code = """
def function():
    return 1
"""
        file_map = extractor.build_file_map(code)

        assert file_map.file_stats.total_lines > 0
        assert file_map.file_stats.total_chars > 0
        assert file_map.file_stats.language == "python"

    def test_file_stats_counts(self, extractor):
        """Test that line and char counts are accurate"""
        code = "x = 1\ny = 2\nz = 3\n"
        file_map = extractor.build_file_map(code)

        assert file_map.file_stats.total_lines == 4
        assert file_map.file_stats.total_chars == len(code)


    def test_empty_file(self, extractor):
        """Test extracting from empty file"""
        code = ""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 0
        assert len(file_map.classes) == 0
        assert len(file_map.imports) == 0

    def test_syntax_error_returns_minimal_map(self, extractor):
        """Test that syntax errors are handled gracefully"""
        code = "def broken_function(:"
        file_map = extractor.build_file_map(code)

        assert file_map is not None
        assert file_map.file_stats.total_lines > 0

    def test_only_functions_not_methods(self, extractor):
        """Test that methods inside classes are not in functions list"""
        code = """
def top_level_function():
    return 1

class MyClass:
    def method(self):
        return 2
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == 1
        assert file_map.functions[0].name == "top_level_function"

        assert len(file_map.classes) == 1
        assert len(file_map.classes[0].methods) == 1

    def test_nested_classes_not_extracted(self, extractor):
        """Test that nested classes are not extracted separately"""
        code = """
class OuterClass:
    class InnerClass:
        pass
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.classes) == 1
        assert file_map.classes[0].name == "OuterClass"

    def test_method_calls_in_class(self, extractor):
        """Test extracting method calls within a class"""
        code = """
class MyClass:
    def helper(self):
        return 1

    def main_method(self):
        return self.helper()
"""
        file_map = extractor.build_file_map(code)

        my_class = file_map.classes[0]
        main_method = [m for m in my_class.methods if m.name == "main_method"][0]
        assert "helper" in main_method.calls

    def test_line_numbers_correct(self, extractor):
        """Test that line numbers are correctly assigned"""
        code = """

def function_on_line_3():
    pass


class ClassOnLine7:
    pass
"""
        file_map = extractor.build_file_map(code)

        func = file_map.functions[0]
        cls = file_map.classes[0]

        assert func.line_start == 3
        assert cls.line_start == 7


    def test_complex_file_structure(self, extractor):
        """Test extracting from file with mixed content"""
        code = """
import os
from typing import List

def helper():
    return 1

class BaseClass:
    '''Base class'''
    pass

class DerivedClass(BaseClass):
    def __init__(self):
        self.value = helper()

    def method(self):
        return self.value

def main():
    obj = DerivedClass()
    return obj.method()
"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.imports) == 2
        assert len(file_map.functions) == 2
        assert len(file_map.classes) == 2

        derived = [c for c in file_map.classes if c.name == "DerivedClass"][0]
        assert "BaseClass" in derived.bases

        assert len(derived.methods) == 2

        main_func = [f for f in file_map.functions if f.name == "main"][0]
        assert "DerivedClass" in main_func.calls

    @pytest.mark.parametrize("code,expected_func_count,expected_class_count", [
        ("def f(): pass", 1, 0),
        ("class C: pass", 0, 1),
        ("", 0, 0),
        ("x = 1\ny = 2", 0, 0),
        ("def f(): pass\nclass C: pass", 1, 1),
    ])
    def test_various_code_structures(self, extractor, code, expected_func_count, expected_class_count):
        """Test extraction with various code structures"""
        file_map = extractor.build_file_map(code)

        assert len(file_map.functions) == expected_func_count
        assert len(file_map.classes) == expected_class_count
