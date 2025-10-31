import unittest
from datasets import load_dataset
from ..metrics import format_code, ast_match


class TestCodeFormatting(unittest.TestCase):
    def setUp(self):
        self.dataset = load_dataset("replit/agent-challenge", split="train")

    def test_code_formatting_and_matching(self):
        for i, case in enumerate(self.dataset):
            with self.subTest(case=case):
                try:
                    # Format file_before and file_after
                    formatted_before = format_code(case["file_before"])
                    formatted_after = format_code(case["file_after"])
                except Exception as e:
                    self.fail(f"Formatting raised an exception: {str(e)}")

                # Check if formatting is consistent (idempotent)
                self.assertEqual(
                    formatted_before,
                    format_code(formatted_before),
                    "Formatting of file_before should be idempotent",
                )
                self.assertEqual(
                    formatted_after,
                    format_code(formatted_after),
                    "Formatting of file_after should be idempotent",
                )

                # Check ast_match for file_before with itself
                before_ast_match = ast_match(formatted_before, formatted_before)
                self.assertTrue(
                    before_ast_match, "AST should always match file_before with itself"
                )

                # Check ast_match for file_after with itself
                after_ast_match = ast_match(formatted_after, formatted_after)
                self.assertTrue(
                    after_ast_match, "AST should always match file_after with itself"
                )


if __name__ == "__main__":
    unittest.main()
