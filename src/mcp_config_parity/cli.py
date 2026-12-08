import argparse
from dataclasses import asdict
from html import escape
import json
from pathlib import Path
import sys

from .config import parse_configuration
from .formats import ConfigError, ENVELOPES, read_utf8
from .parity import ParityReport, compare


def printable(value: str) -> str:
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in value)


def input_path(spec: str) -> tuple[str, Path]:
    client, separator, path = spec.partition("=")
    if not separator or client not in ENVELOPES or not path:
        raise argparse.ArgumentTypeError("Use CLIENT=PATH with codex, claude, copilot, or vscode.")
    return client, Path(path)


def render(report: ParityReport, output: str) -> str:
    if output == "json":
        return json.dumps({"passed": report.passed, **asdict(report)}, indent=2)

    markdown = output == "markdown"

    def label(value: str) -> str:
        text = printable(value)
        return f"<code>{escape(text)}</code>" if markdown else text

    def heading(value: str, level: int) -> str:
        return "#" * level + " " + value if markdown else value

    lines = [heading("MCP configuration parity", 1)]
    for pair in report.comparisons:
        lines += [
            "",
            heading(f"{pair.client} compared with {report.baseline}", 2),
            "",
            f"{pair.matching_servers} of {pair.checked_servers} servers match in modeled fields.",
        ]
        if pair.differences:
            lines.append("")
        for difference in pair.differences:
            item = label(difference.server)
            if difference.field != "server":
                item += f" / {label(difference.field)}"
            lines.append(f"- {item} is {difference.kind} relative to {report.baseline}.")

    if report.review:
        lines += ["", heading("Needs review", 2), ""]
        for notice in report.review:
            scope = notice.client
            if notice.server is not None:
                scope += f" / {label(notice.server)}"
            lines.append(f"- {scope} / {label(notice.field)}. {notice.message}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mcp-config-parity",
        description="Compare MCP server declarations without starting servers or showing config values.",
    )
    parser.add_argument("configs", metavar="CLIENT=PATH", nargs="+", type=input_path,
                        help="baseline first, then one or more other client configs")
    parser.add_argument("--server", action="append", default=[], metavar="NAME",
                        help="limit the check to a named server (repeat to select several)")
    parser.add_argument("--format", choices=("text", "markdown", "json"), default="text",
                        help="report format (default text)")
    args = parser.parse_args(argv)
    if len(args.configs) < 2:
        parser.error("Provide a baseline and at least one candidate configuration.")
    if len({client for client, _ in args.configs}) != len(args.configs):
        parser.error("Use each client format at most once.")

    configurations = []
    for client, path in args.configs:
        try:
            configurations.append(parse_configuration(client, read_utf8(path)))
        except ConfigError as error:
            print(f"{client} configuration - {printable(str(error))}", file=sys.stderr)
            return 2
    try:
        report = compare(configurations, args.server)
    except ConfigError as error:
        print(f"mcp-config-parity - {printable(str(error))}", file=sys.stderr)
        return 2
    print(render(report, args.format))
    return 0 if report.passed else 1
