# MCP Config Parity

Keep the same MCP servers configured across multiple coding agents. Catch a stale package pin, a missing server, or a credential reference that stopped working after a migration.

The CLI compares a baseline configuration with one or more other client files. Reports identify the server and changed fields, while keeping command arguments, endpoint URLs, and secret values out of the output. The check runs locally with Python and uses only the files you pass it.

## Install

Requires Python 3.11 or later and Git for installation.

```sh
python -m pip install git+https://github.com/tomamateimihaii/mcp-config-parity.git
```

## Try it

From a clone of this repository, compare four equivalent [example configurations](examples).

```sh
mcp-config-parity codex=examples/codex.toml claude=examples/claude.json copilot=examples/copilot.json vscode=examples/vscode.jsonc
```

The sample servers are fictional. To see the report for a drifted config, pass the alternate VS Code file.

```sh
mcp-config-parity codex=examples/codex.toml vscode=examples/vscode-drift.jsonc
```

The report finds the older pin, the changed Authorization binding, and the missing tenant header. It also flags the VS Code input prompt for review.

## Check your project

```sh
mcp-config-parity codex=.codex/config.toml claude=.mcp.json --format json
```

The first file is the baseline. Add `--server NAME` to check an intentionally shared server, or repeat it to select several. Use `--format markdown` for job summaries.

| Client | File shape |
|---|---|
| Codex | TOML with `mcp_servers` |
| Claude Code | JSON with `mcpServers` |
| GitHub Copilot CLI | JSON with `mcpServers` or a bare server map |
| VS Code editor-managed MCP | JSON or JSONC with `servers` |

The comparison covers transport, enabled state, executable, ordered arguments, supported working-directory settings, declared environment bindings, remote URL, HTTP headers, and tool filters in Codex and Copilot. Equivalent environment references compare symbolically. For example, a Codex `bearer_token_env_var` and a Claude Code `Bearer ${DOCS_SAMPLE_TOKEN}` header use the same binding when both name `DOCS_SAMPLE_TOKEN`. Header names compare case-insensitively.

Client-specific settings and unfamiliar substitutions appear under **Needs review**. The report covers the supplied declarations. Live connection behavior also depends on each client's environment, credential filtering, and configuration layers.

| Exit code | Meaning |
|---:|---|
| 0 | All modeled fields match and there are no review items |
| 1 | At least one difference or review item |
| 2 | Invalid input or an unreadable configuration |

## Run in CI

Copy [examples/check-mcp-parity.yml](examples/check-mcp-parity.yml) to `.github/workflows/` and set the input paths for your repository. GitHub Actions adds the comparison to its job summary and fails the check when it finds drift or a field that needs review.

## Format references

- [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)
- [Claude Code MCP configuration](https://code.claude.com/docs/en/mcp)
- [GitHub Copilot CLI MCP configuration](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers)
- [VS Code MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)

## Develop

```sh
python -m pip install .
python -m unittest discover -s tests -v
```
