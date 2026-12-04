import tomllib
import unittest
from importlib.metadata import EntryPoint
from pathlib import Path

from reconciliation.cli import main


ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / "pyproject.toml").open("rb") as config:
            cls.config = tomllib.load(config)

    def test_build_configuration(self):
        self.assertEqual(self.config["build-system"], {
            "requires": ["flit_core==3.12.0"],
            "build-backend": "flit_core.buildapi",
        })
        self.assertEqual(self.config["tool"]["flit"]["module"]["name"], "reconciliation")

    def test_static_project_metadata(self):
        project = self.config["project"]
        self.assertEqual(project["name"], "veyrit-reconciliation-engine")
        self.assertEqual(project["version"], "1.0.0rc1")
        self.assertEqual(project["requires-python"], ">=3.13,<3.14")
        self.assertEqual(project["authors"], [{"name": "veyrit"}])
        self.assertTrue(project["description"].strip())
        self.assertEqual(project["license"], "MIT")
        self.assertEqual(project["license-files"], ["LICENSE"])
        self.assertFalse(project.get("dynamic"))

    def test_runtime_dependency_matches_export_lock(self):
        dependencies = self.config["project"]["dependencies"]
        self.assertEqual(dependencies, ["openpyxl==3.1.5"])
        with (ROOT / "requirements-export.txt").open(encoding="utf-8") as lock:
            locked = [line.split()[0] for line in lock if line.lstrip().startswith("openpyxl==")]
        self.assertEqual(dependencies, locked)

    def test_console_script_resolves_to_cli_main(self):
        scripts = self.config["project"]["scripts"]
        self.assertEqual(scripts, {"veyrit-reconcile": "reconciliation.cli:main"})
        entry = EntryPoint(name="veyrit-reconcile", value=scripts["veyrit-reconcile"],
                           group="console_scripts")
        target = entry.load()
        self.assertIs(target, main)
        self.assertTrue(callable(target))
