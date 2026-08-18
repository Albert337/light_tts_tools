import ast
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app.py"
SOURCE = APP.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def get_function(name):
    for node in TREE.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            module = ast.Module(body=[node], type_ignores=[])
            ns = {"re": re}
            exec(compile(module, str(APP), "exec"), ns)
            return ns[name]
    raise KeyError(name)


class TestPureFunctions(unittest.TestCase):
    def test_syntax(self):
        self.assertIsNotNone(TREE)

    def test_clamp(self):
        clamp = get_function("clamp")
        self.assertEqual(clamp(10, -5, 5), 5)
        self.assertEqual(clamp(-10, -5, 5), -5)
        self.assertEqual(clamp(2, -5, 5), 2)

    def test_detect_language(self):
        fn = get_function("detect_primary_language")
        self.assertEqual(fn("你好，这是中文文本。"), "zh")
        self.assertEqual(fn("Hello, this is English."), "en")


if __name__ == "__main__":
    unittest.main()
