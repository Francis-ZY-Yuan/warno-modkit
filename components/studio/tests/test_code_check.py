"""Tests for modkit.studio.code_check: code that is right has no problem. What it finds is in test_code_package."""
import unittest
from pathlib import Path

import modkit.ops
from modkit.studio import code_check

EXAMPLES = Path(modkit.ops.__file__).parents[3] / "examples"


class CodeCheckTest(unittest.TestCase):
    def test_the_examples_have_no_problem(self):
        for folder in ("twin-strike/code/twinstrike", "open-door/code/opendoor", "probes/probes"):
            files = {f"code/{p.parent.name}/{p.name}": p.read_text(encoding="utf-8")
                     for p in (EXAMPLES / folder).glob("*.py")}
            self.assertTrue(files)
            self.assertEqual(code_check.problems(files), [])


if __name__ == "__main__":
    unittest.main()
