import json
import unittest

from mcp_config_parity.config import parse_configuration
from mcp_config_parity.formats import ConfigError
from mcp_config_parity.parity import compare


class ConfigurationTests(unittest.TestCase):
    def test_codex_forwards_remote_env_separately_from_local_env(self):
        codex = parse_configuration("codex", '''
[mcp_servers.reader]
command = "reader"
env_vars = [{ name = "PROFILE", source = "remote" }]
''')
        claude = parse_configuration("claude", '''
{"mcpServers":{"reader":{"command":"reader","env":{"PROFILE":"${PROFILE}"}}}}
''')
        result = compare([codex, claude], [])
        self.assertEqual([x.field for x in result.comparisons[0].differences], ["env.PROFILE"])

    def test_deny_list_is_applied_after_allow_list(self):
        codex = parse_configuration("codex", '''
[mcp_servers.reader]
command = "reader"
enabled_tools = ["fetch", "list"]
disabled_tools = ["list"]
''')
        copilot = parse_configuration("copilot", '''
{"reader":{"type":"local","command":"reader","tools":["fetch"]}}
''')
        self.assertTrue(compare([codex, copilot], []).passed)

    def test_credentials_and_literal_environment_references_differ(self):
        codex = parse_configuration("codex", '''
[mcp_servers.reader]
url = "https://example.invalid/mcp"
http_headers = { Authorization = "Bearer ${SAMPLE_TOKEN}" }
''')
        claude = parse_configuration("claude", '''
{"mcpServers":{"reader":{"type":"http","url":"https://example.invalid/mcp",
  "headers":{"Authorization":"Bearer ${SAMPLE_TOKEN}"}}}}
''')
        result = compare([codex, claude], [])
        self.assertEqual(result.comparisons[0].differences[0].field, "headers.authorization")
        self.assertIn("literal text", result.review[0].message)

    def test_case_insensitive_duplicate_header_is_flagged(self):
        config = parse_configuration("claude", '''
{"mcpServers":{"reader":{"type":"http","url":"https://example.invalid/mcp",
  "headers":{"X-Sample":"one","x-sample":"two"}}}}
''')
        self.assertEqual(config.notices[0].field, "headers.x-sample")
        self.assertIn("multiple declared sources", config.notices[0].message)

    def test_claude_filtered_credentials_are_reviewed(self):
        config = parse_configuration("claude", '''
{"mcpServers":{"reader":{"type":"http","url":"https://example.invalid/mcp",
  "headers":{"Authorization":"Bearer ${NPM_TOKEN}"}}}}
''')
        self.assertEqual(config.notices[0].field, "headers.authorization")
        self.assertIn("filters this credential reference", config.notices[0].message)

    def test_env_default_and_no_default_differ(self):
        def config(client, binding):
            return parse_configuration(client, json.dumps({"mcpServers": {
                "reader": {"type": "stdio", "command": "reader", "env": {"PROFILE": binding}},
            }}))
        claude = config("claude", "${PROFILE:-sample}")
        copilot = config("copilot", "${PROFILE}")
        self.assertFalse(compare([claude, copilot], []).passed)
        copilot = config("copilot", "${PROFILE:-sample}")
        self.assertTrue(compare([claude, copilot], []).passed)

    def test_vscode_comments_and_trailing_commas_preserve_strings(self):
        config = parse_configuration("vscode", r'''
{
    /* example */
    "servers": {
        "reader": {"type":"stdio","command":"reader",
          "args": ["https://example.invalid", "quoted \"/* text */\"",],}, // tail
    },
}
''')
        self.assertEqual(config.servers["reader"]["args[0]"], (("literal", "https://example.invalid"),))
        self.assertEqual(config.servers["reader"]["args[1]"], (("literal", 'quoted "/* text */"'),))

    def test_invalid_empty_slot_does_not_become_valid_jsonc(self):
        for value in ("{,}", "[,]"):
            with self.subTest(value=value), self.assertRaisesRegex(ConfigError, "Invalid JSON"):
                parse_configuration("vscode", value)

    def test_json_duplicate_keys_are_rejected(self):
        with self.assertRaisesRegex(ConfigError, "duplicate JSON property"):
            parse_configuration("claude", '{"mcpServers":{"reader":{},"reader":{}}}')

    def test_disabled_server_and_unsupported_settings_are_visible(self):
        codex = parse_configuration("codex", '''
[mcp_servers.reader]
command = "reader"
enabled = false
startup_timeout_sec = 2
''')
        claude = parse_configuration("claude", '{"mcpServers":{"reader":{"command":"reader"}}}')
        result = compare([codex, claude], [])
        self.assertEqual(result.comparisons[0].differences[0].field, "enabled")
        self.assertEqual(result.review[0].field, "startup_timeout_sec")
