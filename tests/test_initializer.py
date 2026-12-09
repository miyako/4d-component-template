import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("initialize", ROOT / "scripts" / "initialize.py")
initializer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(initializer)


class InitializerTests(unittest.TestCase):
    def setUp(self):
        if json.loads((ROOT / "template.json").read_text())["initialized"]:
            self.skipTest("fresh-template initializer tests require retained cli-starters/")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ("component", "cli-starters", "tests/host", ".github/workflows", "scripts", "tooling"):
            shutil.copytree(ROOT / name, self.root / name)
        for name in ("template.json", "package.json", "README.md", "release-policy.json", "workflow-contract.json"):
            shutil.copy2(ROOT / name, self.root / name)

    def configure(self, language="go", **changes):
        args = dict(repository="hello-tools", namespace="AcmeHello", cli="hello-cli",
                    language=language, feature="A deterministic greeting")
        args.update(changes)
        return initializer.initialize(self.root, **args)

    def test_each_language_names_namespace_docs_and_resources(self):
        for language in ("go", "rust", "cpp"):
            with self.subTest(language=language):
                # Each language starts with an untouched template.
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                destination = Path(temporary.name) / "checkout"
                shutil.copytree(self.root, destination)
                initializer.initialize(destination, "hello-tools", "AcmeHello", "hello-cli", language, "Greeting")
                config = json.loads((destination / "template.json").read_text())
                self.assertEqual(config["language"], language)
                self.assertEqual((destination / "release-policy.json").read_bytes(),
                                 (self.root / "release-policy.json").read_bytes())
                from workflow_contract import validate as validate_workflows
                self.assertEqual(validate_workflows(destination)["status"], "passed")
                for path in (".github/workflows/ci.yml", ".github/workflows/bump-version.yml",
                             ".github/workflows/build.yml",
                             "workflow-contract.json", "scripts/workflow_contract.py"):
                    self.assertEqual((destination / path).read_bytes(), (self.root / path).read_bytes())
                self.assertTrue(config["initialized"])
                component = destination / "component" / "hello-tools"
                self.assertTrue((component / "Project" / "hello-tools.4DProject").is_file())
                self.assertFalse((destination / "component" / "4d-component-template").exists())
                self.assertFalse((destination / "cli-starters").exists())
                manifests = {"go": "go.mod", "rust": "Cargo.toml", "cpp": "CMakeLists.txt"}
                self.assertTrue((destination / "cli" / manifests[language]).is_file())
                settings = ET.parse(component / "Project" / "Sources" / "settings.4DSettings")
                self.assertEqual(settings.find(".//general").attrib["component_classStore_name"], "AcmeHello")
                catalog = ET.parse(component / "Project" / "Sources" / "catalog.4DCatalog").getroot()
                self.assertEqual(catalog.attrib["name"], "hello-tools")
                self.assertEqual(catalog.attrib["uuid"], uuid.uuid5(uuid.NAMESPACE_URL, "hello-tools/AcmeHello").hex.upper())
                self.assertEqual(json.loads((destination / "package.json").read_text())["name"], "hello-tools")
                self.assertEqual(json.loads((destination / "tests/host/Project/Sources/dependencies.json").read_text())["dependencies"], {"hello-tools": {}})
                for directory in (component, destination / "cli", destination / "tests/host"):
                    for path in directory.rglob("*"):
                        if path.is_file() and path.suffix != ".png":
                            text = path.read_text(encoding="utf-8")
                            self.assertNotIn("TemplateCLI", text, path)
                            self.assertNotIn("4d-component-template", text, path)
                            self.assertNotIn("component-cli", text, path)
                self.assertIn("cs.AcmeHello.Greeting", (destination / "README.md").read_text())
                self.assertTrue((component / "Resources" / "logo.svg").is_file())
                notices = {"go": "Go-LICENSE.txt", "rust": "Rust-LICENSE-MIT.txt"}
                if language in notices:
                    self.assertEqual((component / "Resources/licenses" / notices[language]).read_bytes(),
                                     (destination / "cli/licenses" / notices[language]).read_bytes())

    def test_idempotence_and_reconfiguration_rejection(self):
        self.assertTrue(self.configure())
        files = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertFalse(self.configure())
        self.assertEqual(files, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        with self.assertRaisesRegex(ValueError, "already initialized"):
            self.configure(namespace="AnotherNamespace")

    def test_initialization_preserves_independent_version_signing_policy(self):
        policy = self.root / "release-policy.json"
        content = '{"schema":1,"apple_notarized_versions":["0.1.0"]}\n'
        policy.write_text(content)
        self.configure()
        self.assertEqual(policy.read_text(), content)

    def test_invalid_workflow_contract_does_not_partially_initialize(self):
        workflow = self.root / ".github/workflows/extra.yaml"
        workflow.write_text("name: Unexpected\n")
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, "exactly"):
            self.configure()
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()})

    def test_initialization_preserves_credential_helper_and_canonical_links(self):
        helper = self.root / "scripts/set-release-secrets.sh"
        helper.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / "scripts/set-release-secrets.sh", helper)
        for name in ("AGENTS.md", ".github/skills/4d-cli-component/SKILL.md"):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        before = {path: path.read_bytes() for path in (
            helper, self.root / "AGENTS.md",
            self.root / ".github/skills/4d-cli-component/SKILL.md",
        )}
        self.configure()
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)
        readme = (self.root / "README.md").read_text()
        self.assertIn("(scripts/set-release-secrets.sh)", readme)
        self.assertIn("(AGENTS.md#user-owned-credential-setup-and-reuse)", readme)

    def test_invalid_inputs_do_not_mutate(self):
        cases = [
            {"repository": "../escape"}, {"repository": "owner/name"}, {"repository": "name.with.dot"},
            {"repository": "4d-component-template"}, {"repository": ""}, {"repository": "a" * 81},
            {"repository": "CON"}, {"repository": "Lpt9"},
            {"namespace": "cs"}, {"namespace": "TemplateCLI"}, {"namespace": "123abc"},
            {"namespace": "Name.Space"}, {"namespace": "name-with-dash"}, {"namespace": "a" * 32},
            {"cli": "../../bad"}, {"cli": "BadName"}, {"cli": "x; echo"}, {"cli": "a" * 64},
            {"cli": "nul"}, {"cli": "com1"},
            {"language": "python"}, {"feature": ""}, {"feature": "bad\nline"}, {"feature": "x" * 201},
        ]
        original = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.configure(**changes)
            self.assertEqual(original, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_missing_project_does_not_partially_initialize(self):
        (self.root / "component/4d-component-template/Project/4d-component-template.4DProject").unlink()
        with self.assertRaisesRegex(ValueError, ".4DProject"):
            self.configure()
        self.assertFalse((self.root / "cli").exists())
        self.assertFalse(json.loads((self.root / "template.json").read_text())["initialized"])

    def test_case_and_substitution_collision(self):
        self.configure(repository="TemplateCLI", namespace="OtherSpace", cli="component-cli")
        settings = ET.parse(self.root / "component/TemplateCLI/Project/Sources/settings.4DSettings")
        self.assertEqual(settings.find(".//general").attrib["component_classStore_name"], "OtherSpace")
        catalog = ET.parse(self.root / "component/TemplateCLI/Project/Sources/catalog.4DCatalog")
        self.assertEqual(catalog.getroot().attrib["name"], "TemplateCLI")

    def test_readme_provenance_urls_are_not_destination_identities(self):
        readme = self.root / "README.md"
        readme.write_text(readme.read_text() + "\nhttps://github.com/miyako/4d-component-template/pull/2\n")
        self.configure()
        self.assertIn("https://github.com/miyako/4d-component-template/pull/2", readme.read_text())
        self.assertIn("component/hello-tools/", readme.read_text())


class IconTests(unittest.TestCase):
    def test_svg_icon_embeds_artwork_and_matches_resources(self):
        import generate_icons
        name = json.loads((ROOT / "template.json").read_text())["repository"]
        resources = ROOT / "component" / name / "Resources"
        svg = (ROOT / "assets" / "logo.svg").read_bytes()
        generate_icons.validate_svg(svg)
        generate_icons.generate(ROOT, check=True)
        self.assertEqual((resources / "logo.svg").read_bytes(), svg)
        self.assertFalse((ROOT / "assets" / "logo.png").exists())
        self.assertFalse((resources / "logo.png").exists())

    def test_svg_icon_rejects_external_references_and_missing_artwork(self):
        import generate_icons
        wrap = '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">{}</svg>'
        for body in ('<image href="https://example.com/icon.png"/>',
                     '<image href="images/icon.png"/>',
                     '<rect width="8" height="8" fill="url(https://example.com/p.svg#g)"/>',
                     '<image href=""/>'):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "external reference"):
                generate_icons.validate_svg(wrap.format(body).encode())
        with self.assertRaisesRegex(ValueError, "no drawing"):
            generate_icons.validate_svg(wrap.format("").encode())
        with self.assertRaisesRegex(ValueError, "viewBox"):
            generate_icons.validate_svg(
                '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0h1v1z"/></svg>'.encode())
        # Embedded raster data URIs and pure vector artwork are both accepted.
        generate_icons.validate_svg(wrap.format(
            '<image href="data:image/png;base64,iVBORw0KGgo="/>').encode())
        generate_icons.validate_svg(wrap.format('<path d="M0 0h1v1z"/>').encode())
