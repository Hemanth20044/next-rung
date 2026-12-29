"""Every text box must tell the browser how to autofill it."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent


class Autocomplete(unittest.TestCase):
    def test_every_text_box_sets_it(self):
        found = 0
        for path in [*ROOT.glob("*.py"), *ROOT.glob("views/*.py")]:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "text_input":
                    found += 1
                    with self.subTest(file=path.name, line=node.lineno):
                        self.assertIn("autocomplete", [word.arg for word in node.keywords])
        self.assertGreater(found, 0)


if __name__ == "__main__":
    unittest.main()
