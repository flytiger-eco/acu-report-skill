"""Repository consistency checks: Python syntax, markdown links and file references."""
import py_compile
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MD_FILES = sorted(REPO.glob("*.md")) + sorted((REPO / "helpers").glob("*.md")) \
    + sorted((REPO / "reference").glob("*.md"))
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FILE_REF = re.compile(r"\b((?:reference|helpers)/[A-Za-z0-9_.-]+\.(?:md|py|cu|h))\b")


class PythonSyntax(unittest.TestCase):
    def test_helpers_compile(self):
        for py in sorted((REPO / "helpers").glob("*.py")):
            with self.subTest(script=py.name):
                py_compile.compile(str(py), doraise=True)

    def test_skill_frontmatter_is_present(self):
        text = (REPO / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), "SKILL.md must start with YAML frontmatter")
        self.assertIn("\nname:", text.split("\n---\n", 1)[0])


class MarkdownLinks(unittest.TestCase):
    def test_relative_links_resolve(self):
        for md in MD_FILES:
            for target in LINK.findall(md.read_text(encoding="utf-8")):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                path = (md.parent / target.split("#", 1)[0]).resolve()
                with self.subTest(doc=str(md.relative_to(REPO)), target=target):
                    self.assertTrue(path.exists(), f"{md.name} links to missing {target}")

    def test_backticked_file_references_exist(self):
        # Skills index files like `reference/04-python-api.md` in prose, not only as links.
        for md in MD_FILES:
            for ref in set(FILE_REF.findall(md.read_text(encoding="utf-8"))):
                with self.subTest(doc=str(md.relative_to(REPO)), ref=ref):
                    self.assertTrue((REPO / ref).exists(), f"{md.name} references missing {ref}")

    def test_numbered_reference_docs_are_complete(self):
        names = sorted(p.name for p in (REPO / "reference").glob("[0-9][0-9]-*.md"))
        expected = [f"{i:02d}-" for i in range(10)]
        self.assertEqual([n[:3] for n in names], expected)


if __name__ == "__main__":
    unittest.main()
