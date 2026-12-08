from dataclasses import dataclass

from .config import Configuration, Notice
from .formats import ConfigError


@dataclass(frozen=True)
class Difference:
    server: str
    field: str
    kind: str


@dataclass(frozen=True)
class Comparison:
    client: str
    checked_servers: int
    matching_servers: int
    differences: tuple[Difference, ...]


@dataclass(frozen=True)
class ParityReport:
    baseline: str
    comparisons: tuple[Comparison, ...]
    review: tuple[Notice, ...]

    @property
    def passed(self) -> bool:
        return not self.review and not any(pair.differences for pair in self.comparisons)


def compare(configurations: list[Configuration], only: list[str]) -> ParityReport:
    baseline, *candidates = configurations
    selected = set(only)
    if selected:
        available = set().union(*(config.servers for config in configurations))
        unknown = selected - available
        if unknown:
            raise ConfigError(f"Unknown server {min(unknown)!r}.")

    comparisons = []
    for candidate in candidates:
        scope = baseline.servers.keys() | candidate.servers.keys()
        if selected:
            scope &= selected
        changes = []
        matches = 0
        for server in sorted(scope):
            expected = baseline.servers.get(server)
            actual = candidate.servers.get(server)
            if expected is None:
                changes.append(Difference(server, "server", "extra"))
                continue
            if actual is None:
                changes.append(Difference(server, "server", "missing"))
                continue
            if expected == actual:
                matches += 1
                continue
            for field in sorted(expected.keys() | actual.keys()):
                if expected.get(field) != actual.get(field):
                    kind = "extra" if field not in expected else "missing" if field not in actual else "changed"
                    changes.append(Difference(server, field, kind))
        comparisons.append(Comparison(candidate.client, len(scope), matches, tuple(changes)))

    notes = tuple(
        notice
        for config in configurations
        for notice in config.notices
        if not selected or notice.server is None or notice.server in selected
    )
    return ParityReport(baseline.client, tuple(comparisons), notes)
