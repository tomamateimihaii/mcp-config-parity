from dataclasses import dataclass
import re

from .formats import ConfigError, mapping, server_table

Value = tuple[tuple[str, ...], ...]
_REFERENCE = re.compile(r"\$\{([^{}]*)\}")
_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
_BARE_REFERENCE = re.compile(r"\$[A-Za-z_][A-Za-z_0-9]*")
_CLAUDE_FILTERED_REMOTE_NAMES = {
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "AWS_BEARER_TOKEN_BEDROCK",
    "HTTPS_PROXY",
    "NPM_TOKEN",
}


@dataclass(frozen=True)
class Notice:
    client: str
    server: str | None
    field: str
    message: str


@dataclass(frozen=True)
class Configuration:
    client: str
    servers: dict[str, dict[str, Value]]
    notices: tuple[Notice, ...]


def string(value: object, field: str, *, nonempty: bool = False) -> str:
    if not isinstance(value, str) or (nonempty and not value.strip()):
        raise ConfigError(f"{field} must be a {'nonempty ' if nonempty else ''}string.")
    return value


def array(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise ConfigError(f"{field} must be an array.")
    return value


def literal(text: str) -> Value:
    return (("literal", text),) if text else ()


def environment(name: str, source: str = "local") -> Value:
    return (("env", name),) if source == "local" else (("remote-env", name),)


def expression(client: str, value: str, *, remote: bool) -> tuple[Value, tuple[str, ...]]:
    if client == "codex":
        note = ("Codex treats inline placeholders in this field as literal text.",) if "${" in value else ()
        return literal(value), note

    parts: Value = ()
    notes = []
    end = 0
    for match in _REFERENCE.finditer(value):
        parts += literal(value[end:match.start()])
        expression_text = match[1]
        var, separator, fallback = expression_text.partition(":-")
        if client == "vscode":
            var = expression_text.removeprefix("env:")
            valid = expression_text.startswith("env:") and _NAME.fullmatch(var)
        else:
            valid = _NAME.fullmatch(var)
        if not valid:
            parts += (("unresolved", expression_text),)
            notes.append("This placeholder depends on client-specific resolution.")
        elif client == "claude" and remote and var in _CLAUDE_FILTERED_REMOTE_NAMES:
            parts += (("filtered-env", var),)
            notes.append("Claude Code filters this credential reference for remote servers.")
        elif separator:
            parts += (("env-default", var, fallback),)
        else:
            parts += environment(var)
        end = match.end()

    parts += literal(value[end:])
    if any("${" in part[1] for part in parts if part[0] == "literal"):
        notes.append("This field contains an unrecognized placeholder.")
    if client == "copilot" and any(_BARE_REFERENCE.search(part[1]) for part in parts if part[0] == "literal"):
        notes.append("Review how the client expands this bare variable reference.")
    return parts, tuple(dict.fromkeys(notes))


def transport_for(client: str, record: dict[str, object]) -> str:
    if client == "codex":
        if ("url" in record) == ("command" in record):
            raise ConfigError("Set exactly one of command or url.")
        return "http" if "url" in record else "stdio"
    transport = record.get("type", "stdio" if client == "claude" else None)
    if client == "copilot" and transport == "local":
        return "stdio"
    if transport not in ("stdio", "http", "sse"):
        raise ConfigError("Expected type stdio, http, or sse.")
    return transport


def tool_filters(client: str, record: dict[str, object]) -> dict[str, Value]:
    def names(field: str) -> set[str]:
        return {string(item, field, nonempty=True) for item in array(record[field], field)}

    if client == "copilot" and "tools" in record:
        allowed = names("tools")
        return {} if "*" in allowed else {"tools.allowed": tuple(("tool", x) for x in sorted(allowed))}
    if client != "codex":
        return {}
    denied = names("disabled_tools") if "disabled_tools" in record else set()
    if "enabled_tools" in record:
        allowed = names("enabled_tools") - denied
        return {"tools.allowed": tuple(("tool", x) for x in sorted(allowed))}
    return {"tools.denied": tuple(("tool", x) for x in sorted(denied))} if denied else {}


def server_fields(
    client: str, name: str, record: dict[str, object], notes: list[Notice],
) -> dict[str, Value]:
    transport = transport_for(client, record)
    remote = transport != "stdio"
    enabled = record.get("enabled", True) if client == "codex" else True
    if type(enabled) is not bool:
        raise ConfigError("enabled must be a boolean.")
    fields = {"transport": literal(transport), "enabled": literal(str(enabled).lower())}
    recognized = {
        "codex": {"enabled", "enabled_tools", "disabled_tools"},
        "claude": {"type"},
        "copilot": {"type", "tools"},
        "vscode": {"type"},
    }[client]
    fields.update(tool_filters(client, record))

    def report(field: str, message: str) -> None:
        notes.append(Notice(client, name, field, message))

    def value(raw: object, field: str, *, required: bool = False) -> Value:
        parsed, messages = expression(client, string(raw, field, nonempty=required), remote=remote)
        for message in messages:
            report(field, message)
        return parsed

    def bind(field: str, normalized: Value) -> None:
        if field in fields:
            report(field, "This binding has multiple declared sources.")
        fields[field] = normalized

    if remote:
        recognized.add("url")
        fields["url"] = value(record.get("url"), "url", required=True)
        header_key = "http_headers" if client == "codex" else "headers"
        recognized.add(header_key)
        for key, raw in mapping(record.get(header_key, {}), header_key).items():
            field = f"headers.{key.lower()}"
            bind(field, value(raw, field))
        if client == "codex":
            recognized.update(("env_http_headers", "bearer_token_env_var"))
            for key, raw in mapping(record.get("env_http_headers", {}), "env_http_headers").items():
                field = f"headers.{key.lower()}"
                token = string(raw, field, nonempty=True)
                bind(field, environment(token))
            if "bearer_token_env_var" in record:
                token = string(record["bearer_token_env_var"], "bearer_token_env_var", nonempty=True)
                bind("headers.authorization", literal("Bearer ") + environment(token))
    else:
        recognized.update(("command", "args", "env"))
        fields["command"] = value(record.get("command"), "command", required=True)
        for index, raw in enumerate(array(record.get("args", []), "args")):
            field = f"args[{index}]"
            fields[field] = value(raw, field)
        if client in {"codex", "vscode"}:
            recognized.add("cwd")
            if "cwd" in record:
                fields["cwd"] = value(record["cwd"], "cwd", required=True)
        if client == "codex":
            recognized.add("env_vars")
            for raw in array(record.get("env_vars", []), "env_vars"):
                if isinstance(raw, dict):
                    token = string(raw.get("name"), "env_vars name", nonempty=True)
                    source = raw.get("source", "local")
                    if source not in ("local", "remote"):
                        raise ConfigError("env_vars source must be local or remote.")
                    if raw.keys() - {"name", "source"}:
                        report("env_vars", "This binding has options outside the comparison.")
                else:
                    token = string(raw, "env_vars", nonempty=True)
                    source = "local"
                bind(f"env.{token}", environment(token, source))
        for key, raw in mapping(record.get("env", {}), "env").items():
            field = f"env.{key}"
            if client == "vscode" and (raw is None or type(raw) in (int, float)):
                normalized = (("editor-value", str(raw)),)
                report(field, "Number and null environment values use VS Code-specific behavior.")
            else:
                normalized = value(raw, field)
            bind(field, normalized)

    for key in sorted(record.keys() - recognized):
        report(key, "This setting is outside the static comparison.")
    return fields


def parse_configuration(client: str, text: str) -> Configuration:
    records, root = server_table(client, text)
    notes = []
    servers = {}
    if client == "vscode" and "sandbox" in root:
        notes.append(Notice(client, None, "sandbox", "Review the shared VS Code sandbox settings separately."))
    for name, value in records.items():
        if not name.strip():
            raise ConfigError("Server names must be nonempty.")
        try:
            servers[name] = server_fields(client, name, mapping(value, "Server"), notes)
        except ConfigError as error:
            raise ConfigError(f"Server {name!r} - {error}") from None
    return Configuration(client, servers, tuple(notes))
