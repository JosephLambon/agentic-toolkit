import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/feature-planner/scripts/explorer.py"


class PlannerTest(unittest.TestCase):
    def render(self, rows):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        source = Path(directory.name) / "files.txt"
        source.write_text(rows, encoding="utf-8")
        self.output = source.with_suffix(".svg")
        return subprocess.run([sys.executable, str(SCRIPT), str(source), str(self.output)],
                              capture_output=True, text=True)

    def test_groups_by_repository_and_preserves_dependencies(self):
        run = self.render("M api/src/Program.cs\nA api/src/Models/A & B.cs\n"
                          "= ui/src/Program.cs\nD api/src/Old.cs\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        root = ET.parse(self.output)
        labels = [node.text for node in root.findall(".//{*}text")]
        self.assertEqual(labels.count("Program.cs"), 2)
        self.assertIn("A & B.cs", labels)
        self.assertLess(labels.index("api"), labels.index("Old.cs"))
        self.assertLess(labels.index("Old.cs"), labels.index("ui"))
        self.assertEqual([s for s in labels if s in ("A", "M", "D")], ["A", "D", "M"])

    def test_ambiguous_or_invalid_inventory_writes_nothing(self):
        for rows in ("", "X api/a.cs", "A api/a.cs\nM api/a.cs", "A api/../a.cs", "A api/a\0.cs"):
            with self.subTest(rows=rows):
                run = self.render(rows)
                self.assertNotEqual(run.returncode, 0)
                self.assertFalse(self.output.exists())

    def test_infrastructure_has_its_own_panel_with_repo_context(self):
        run = self.render("A api/src/Handler.cs\n= api/iac/main.bicep\nM ui/pipelines/check.yml\n"
                          "M api/azure-pipelines.yml")
        self.assertEqual(run.returncode, 0, run.stderr)
        labels = [node.text for node in ET.parse(self.output).findall(".//{*}text")]
        self.assertEqual(labels.count("api"), 2)
        self.assertLess(labels.index("Handler.cs"), labels.index("INFRASTRUCTURE & PIPELINES"))
        self.assertLess(labels.index("INFRASTRUCTURE & PIPELINES"), labels.index("azure-pipelines.yml"))
        self.assertIn("main.bicep", labels)
