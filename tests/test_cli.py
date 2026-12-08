import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def audit(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "mcp_config_parity", *arguments],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


class CliTests(unittest.TestCase):
    def test_equivalent_sample_files_match(self):
        result = audit(
            f"codex={EXAMPLES / 'codex.toml'}",
            f"claude={EXAMPLES / 'claude.json'}",
            f"copilot={EXAMPLES / 'copilot.json'}",
            f"vscode={EXAMPLES / 'vscode.jsonc'}",
            "--format", "json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["passed"])
        self.assertEqual([pair["matching_servers"] for pair in report["comparisons"]], [2, 2, 2])

    def test_drifted_editor_config_fails_with_field_paths(self):
        result = audit(
            f"codex={EXAMPLES / 'codex.toml'}",
            f"vscode={EXAMPLES / 'vscode-drift.jsonc'}",
            "--format", "json",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        fields = {difference["field"]: difference["kind"] for difference in report["comparisons"][0]["differences"]}
        self.assertEqual(fields, {
            "args[1]": "changed",
            "headers.authorization": "changed",
            "headers.x-tenant": "missing",
        })
        self.assertEqual(report["review"][0]["field"], "headers.authorization")
        self.assertNotIn("sample-catalog-mcp==", result.stdout)
        self.assertNotIn("docs-token", result.stdout)

    def test_scoped_check_excludes_unrelated_servers_and_notices(self):
        result = audit(
            f"claude={EXAMPLES / 'claude.json'}",
            f"vscode={EXAMPLES / 'vscode-drift.jsonc'}",
            "--server", "catalog",
            "--format", "json",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["review"], [])
        self.assertEqual(report["comparisons"][0]["checked_servers"], 1)

    def test_unknown_server_scope_returns_input_error(self):
        result = audit(
            f"claude={EXAMPLES / 'claude.json'}",
            f"codex={EXAMPLES / 'codex.toml'}",
            "--server", "missing",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("Unknown server", result.stderr)

    def test_markdown_and_json_keep_configuration_values_out(self):
        with tempfile.TemporaryDirectory(prefix="mcp parity tests ") as directory:
            folder = Path(directory)
            source = folder / "base.toml"
            source.write_text('[mcp_servers."<reader>"]\nurl = "https://example.invalid/mcp"\n', encoding="utf-8")
            candidate = folder / "candidate.json"
            candidate.write_text(json.dumps({"mcpServers": {
                "<reader>": {
                    "type": "http",
                    "url": "https://example.invalid/mcp?token=fixture-only-value",
                    "headers": {"Authorization": "Bearer synthetic-private-value"},
                },
                "another": {"command": "fixture-only-command"},
            }}), encoding="utf-8")
            for output in ("json", "markdown"):
                with self.subTest(output=output):
                    result = audit(f"codex={source}", f"claude={candidate}", "--format", output)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertNotIn("fixture-only", result.stdout)
                    self.assertNotIn("synthetic-private-value", result.stdout)
                    self.assertIn("headers.authorization", result.stdout)
                    if output == "markdown":
                        self.assertIn("&lt;reader&gt;", result.stdout)
                        self.assertNotIn("<reader>", result.stdout)

    def test_syntax_error_does_not_show_config_line(self):
        with tempfile.TemporaryDirectory(prefix="mcp-parity-tests-") as directory:
            candidate = Path(directory) / "invalid.json"
            candidate.write_text('{"mcpServers": {"sample": {"command": "synthetic-private-value" X}}}',
                                 encoding="utf-8")
            result = audit(f"codex={EXAMPLES / 'codex.toml'}", f"claude={candidate}")
            self.assertEqual(result.returncode, 2)
            self.assertIn("Invalid JSON at line 1", result.stderr)
            self.assertNotIn("synthetic-private-value", result.stderr)
