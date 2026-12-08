import json
from pathlib import Path
import re
import tomllib


ENVELOPES = {
    "codex": "mcp_servers",
    "claude": "mcpServers",
    "copilot": "mcpServers",
    "vscode": "servers",
}

_JSON_STRING = r'"(?:[^"\\]|\\.)*"'
_COMMENTS = re.compile(_JSON_STRING + r"|//[^\r\n]*|/\*[\s\S]*?\*/")
_TRAILING = re.compile(_JSON_STRING + r"|,(?=\s*[\]}])")


class ConfigError(ValueError):
    """The selected file could not be parsed as the requested client format."""


def jsonc_to_json(text: str) -> str:
    def remove_comment(match: re.Match[str]) -> str:
        token = match[0]
        return re.sub(r"[^\r\n]", " ", token) if token.startswith("/") else token

    text = _COMMENTS.sub(remove_comment, text)

    def remove_trailing(match: re.Match[str]) -> str:
        if match[0] != ",":
            return match[0]
        preceding = match.start() - 1
        while preceding >= 0 and text[preceding].isspace():
            preceding -= 1
        if preceding < 0 or text[preceding] in "{[,:":
            return ","
        return " "

    return _TRAILING.sub(remove_trailing, text)


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError("Contains a duplicate JSON property.")
        result[key] = value
    return result


def reject_nonfinite(_: str) -> None:
    raise ConfigError("Contains a non-finite JSON number.")


def mapping(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ConfigError(f"{field} must be an object.")
    return value


def server_table(client: str, text: str) -> tuple[dict[str, object], dict[str, object]]:
    try:
        if client == "codex":
            payload = tomllib.loads(text)
        else:
            if client == "vscode":
                text = jsonc_to_json(text)
            payload = json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_nonfinite)
    except json.JSONDecodeError as error:
        raise ConfigError(f"Invalid JSON at line {error.lineno}, column {error.colno}.") from None
    except tomllib.TOMLDecodeError as error:
        location = re.search(r"\(at line \d+, column \d+\)$", str(error))
        where = f" {location[0]}" if location else ""
        raise ConfigError(f"Invalid TOML{where}.") from None
    except RecursionError:
        raise ConfigError("Configuration is nested too deeply.") from None
    except ConfigError:
        raise
    except ValueError:
        raise ConfigError("Contains an invalid JSON value.") from None

    root = mapping(payload, "The configuration")
    key = ENVELOPES[client]
    if key in root:
        return mapping(root[key], key), root
    if client == "codex" and not root.keys() & {"mcpServers", "servers"}:
        return {}, root
    if client == "copilot":
        return root, {}
    raise ConfigError(f"Expected a top-level {key} object.")


def read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeError:
        raise ConfigError("Configuration must be UTF-8.") from None
    except (OSError, ValueError):
        raise ConfigError("Could not read the configuration file.") from None
