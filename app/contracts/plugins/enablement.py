"""Which plugins this process runs: the host's ``EnabledPlugins``, resolved from the service registry.

The host builds it once, after plugin loading, from the entry points it loaded. A
plugin the configuration switches off and a plugin nothing installs read the same.
A feature reads it only to show or hide a control another plugin answers, and never
calls that plugin through it (decisions/plugins.md); a capability's availability is
its own ``is_available()``.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EnabledPlugins:
    """The entry-point names this process loaded.

    Attributes:
        names: The loaded entry-point names, as in pyproject.toml.
    """

    names: frozenset[str]

    def is_enabled(self, name: str) -> bool:
        """Whether the plugin named ``name`` is loaded in this process."""
        return name in self.names
