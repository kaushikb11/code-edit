import logging

from tree_sitter import Language, Node, Parser
from tree_sitter_python import language

from ..types import (
    ClassMetadata,
    FileDependencies,
    FileMap,
    FileStats,
    FunctionMetadata,
    MethodMetadata,
)

logger = logging.getLogger(__name__)


class FileMapExtractor:
    """
    Extract structured file maps using tree-sitter AST parsing.

    This class builds a comprehensive JSON representation of Python files,
    including functions, classes, methods, imports, and call dependencies.
    """

    def __init__(self):
        """Initialize parser with Python language."""
        self.parser = Parser()
        self.parser.language = Language(language())

    def build_file_map(self, file_content: str) -> FileMap:
        """
        Build a structured map of the file for Architect analysis.

        Args:
            file_content: Full file content

        Returns:
            FileMap
        """
        try:
            tree = self.parser.parse(bytes(file_content, "utf8"))
            lines = file_content.split("\n")

            imports = self._extract_imports_text(tree.root_node, file_content)
            functions = self._extract_functions_metadata(tree.root_node, file_content)
            classes = self._extract_classes_metadata(tree.root_node, file_content)
            call_graph = self._build_call_graph(tree.root_node, file_content)

            self._add_reverse_dependencies(functions, call_graph)

            file_map = FileMap(
                file_stats=FileStats(
                    total_lines=len(lines),
                    total_chars=len(file_content),
                    language="python"
                ),
                imports=imports,
                functions=functions,
                classes=classes,
                dependencies=FileDependencies(call_graph=call_graph)
            )

            return file_map

        except Exception as e:
            logger.warning(f"Failed to build file map: {e}")
            # Return minimal map on failure
            return FileMap(
                file_stats=FileStats(
                    total_lines=len(file_content.split("\n")),
                    total_chars=len(file_content),
                    language="python"
                ),
                imports=[],
                functions=[],
                classes=[],
                dependencies=FileDependencies(call_graph={})
            )

    def _extract_imports_text(self, root: Node, file_content: str) -> list[str]:
        """Extract import statements as text."""
        imports = []

        def walk(node: Node):
            if node.type in ("import_statement", "import_from_statement"):
                import_text = file_content[node.start_byte:node.end_byte].strip()
                imports.append(import_text)
            for child in node.children:
                walk(child)

        walk(root)
        return imports

    def _extract_functions_metadata(self, root: Node, file_content: str) -> list[FunctionMetadata]:
        """Extract function metadata (name, line range, signature, docstring, calls).

        Only extracts top-level functions, not methods inside classes.
        """
        functions = []

        def walk(node: Node, inside_class: bool = False):
            if node.type == "class_definition":
                # Don't extract methods from classes here
                # They'll be handled by _extract_classes_metadata
                for child in node.children:
                    walk(child, inside_class=True)
            elif node.type == "function_definition" and not inside_class:
                name_node = None
                for child in node.children:
                    if child.type == "identifier":
                        name_node = child
                        break

                if name_node:
                    func_name = name_node.text.decode("utf8")

                    # Get signature (first line of function)
                    signature_end = file_content.find("\n", node.start_byte)
                    if signature_end == -1:
                        signature_end = node.end_byte
                    signature = file_content[node.start_byte:signature_end].strip()

                    decorators = self._extract_decorators(node, file_content)
                    docstring = self._extract_docstring(node, file_content)
                    calls = self._extract_function_calls(node, file_content)

                    functions.append(FunctionMetadata(
                        name=func_name,
                        line_start=node.start_point[0] + 1,  # 1-indexed
                        line_end=node.end_point[0] + 1,
                        signature=signature,
                        decorators=decorators,
                        docstring=docstring,
                        calls=calls,
                        called_by=[]  # Will be populated later
                    ))
            else:
                for child in node.children:
                    walk(child, inside_class)

        walk(root)
        return functions

    def _extract_classes_metadata(self, root: Node, file_content: str) -> list[ClassMetadata]:
        """Extract class metadata (name, line range, docstring, methods)."""
        classes = []

        def walk(node: Node):
            if node.type == "class_definition":
                name_node = None
                for child in node.children:
                    if child.type == "identifier":
                        name_node = child
                        break

                if name_node:
                    class_name = name_node.text.decode("utf8")

                    bases = self._extract_base_classes(node, file_content)
                    docstring = self._extract_docstring(node, file_content)

                    methods = []
                    for child in node.children:
                        if child.type == "block":
                            for item in child.children:
                                if item.type == "function_definition":
                                    method_name_node = None
                                    for c in item.children:
                                        if c.type == "identifier":
                                            method_name_node = c
                                            break

                                    if method_name_node:
                                        method_name = method_name_node.text.decode("utf8")

                                        sig_end = file_content.find("\n", item.start_byte)
                                        if sig_end == -1:
                                            sig_end = item.end_byte
                                        method_sig = file_content[item.start_byte:sig_end].strip()

                                        calls = self._extract_function_calls(item, file_content)

                                        methods.append(MethodMetadata(
                                            name=method_name,
                                            line_start=item.start_point[0] + 1,
                                            line_end=item.end_point[0] + 1,
                                            signature=method_sig,
                                            calls=calls
                                        ))

                    classes.append(ClassMetadata(
                        name=class_name,
                        line_start=node.start_point[0] + 1,
                        line_end=node.end_point[0] + 1,
                        bases=bases,
                        docstring=docstring,
                        methods=methods
                    ))
                # Don't recurse into class_definition nodes (prevents nested class extraction)
                return

            for child in node.children:
                walk(child)

        walk(root)
        return classes

    def _extract_docstring(self, node: Node, file_content: str) -> str | None:
        """Extract docstring from function or class node."""
        # Look for string literal as first statement in body
        for child in node.children:
            if child.type == "block":
                for item in child.children:
                    if item.type == "expression_statement":
                        for expr in item.children:
                            if expr.type == "string":
                                docstring = expr.text.decode("utf8")
                                docstring = docstring.strip('"""').strip("'''").strip('"').strip("'")
                                return docstring.strip()[:200]  # Limit to 200 chars
                        break
                break
        return None

    def _extract_function_calls(self, node: Node, file_content: str) -> list[str]:
        """Extract names of functions called within a node."""
        calls = set()

        def walk(n: Node):
            if n.type == "call":
                for child in n.children:
                    if child.type == "identifier":
                        func_name = child.text.decode("utf8")
                        calls.add(func_name)
                        break
                    elif child.type == "attribute":
                        # For method calls like obj.method(), get just the method name
                        for attr_child in child.children:
                            if attr_child.type == "identifier" and attr_child != child.children[0]:
                                method_name = attr_child.text.decode("utf8")
                                calls.add(method_name)

            for child in n.children:
                walk(child)

        walk(node)
        return sorted(list(calls))

    def _build_call_graph(self, root: Node, file_content: str) -> dict[str, list[str]]:
        """Build a call graph showing what each function calls."""
        graph = {}

        def walk(node: Node):
            if node.type == "function_definition":
                func_name = None
                for child in node.children:
                    if child.type == "identifier":
                        func_name = child.text.decode("utf8")
                        break

                if func_name:
                    calls = self._extract_function_calls(node, file_content)
                    graph[func_name] = calls

            for child in node.children:
                walk(child)

        walk(root)
        return graph

    def _add_reverse_dependencies(self, functions: list[FunctionMetadata], call_graph: dict[str, list[str]]):
        """Add 'called_by' field to functions based on call graph.

        Note: This modifies Pydantic models in-place, which requires using model_copy
        to work around the frozen constraint.
        """
        # Build reverse mapping
        called_by_map = {}
        for caller, callees in call_graph.items():
            for callee in callees:
                if callee not in called_by_map:
                    called_by_map[callee] = []
                called_by_map[callee].append(caller)

        # Update functions - need to replace frozen models
        for i, func in enumerate(functions):
            called_by = called_by_map.get(func.name, [])
            if called_by:
                functions[i] = func.model_copy(update={"called_by": called_by})

    def _extract_decorators(self, node: Node, file_content: str) -> list[str]:
        """Extract decorator names for a function/method."""
        decorators = []
        # Look for decorated_definition parent
        parent = node.parent
        if parent and parent.type == "decorated_definition":
            for child in parent.children:
                if child.type == "decorator":
                    # Get decorator text (e.g., "@property" or "@lru_cache(maxsize=128)")
                    decorator_text = file_content[child.start_byte:child.end_byte].strip()
                    decorators.append(decorator_text)
        return decorators

    def _extract_base_classes(self, node: Node, file_content: str) -> list[str]:
        """Extract base class names from class definition."""
        bases = []
        # Look for argument_list in class definition (e.g., class Foo(Bar, Baz):)
        for child in node.children:
            if child.type == "argument_list":
                for item in child.children:
                    if item.type == "identifier":
                        base_name = item.text.decode("utf8")
                        bases.append(base_name)
                    elif item.type == "attribute":
                        # Handle cases like class Foo(module.Base):
                        base_name = file_content[item.start_byte:item.end_byte]
                        bases.append(base_name)
        return bases
