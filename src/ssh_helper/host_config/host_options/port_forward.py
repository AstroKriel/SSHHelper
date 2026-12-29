## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self, override

## personal
from heimdall import validate_types

## local
from ssh_helper.host_config import config_settings, host_aliases
from ssh_helper.host_config.host_options._base_option import HostOption

_PORT_FORWARD_PATTERN = re.compile(
    r"(?P<local_port>\d+)\s+(?P<remote_host>[A-Za-z0-9_][A-Za-z0-9._-]*):(?P<remote_port>\d+)",
)
_MAX_PORT = 65535

##
## === PORT FORWARD
##


@dataclass(frozen=True)
class PortForward(HostOption):
    """
    Open a port on this computer that leads to a port at the other end.

    Fields
    ---
    - `remote_host`:
        Where the remote port is, as seen from the host; the default is the host itself.
    """

    local_port: int
    remote_port: int
    remote_host: str = "localhost"

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_finite_int(
            param=self.local_port,
            param_name=f"{type(self).__name__}.local_port",
        )
        validate_types.ensure_finite_int(
            param=self.remote_port,
            param_name=f"{type(self).__name__}.remote_port",
        )
        validate_types.ensure_string(
            param=self.remote_host,
            param_name=f"{type(self).__name__}.remote_host",
        )
        for port in (self.local_port, self.remote_port):
            if not (1 <= port <= _MAX_PORT):
                raise ValueError(f"PortForward: a port must be from 1 to {_MAX_PORT}; got {port}.")
        host_aliases.ensure_valid_alias(alias=self.remote_host)

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        return [
            config_settings.ConfigLine(
                keyword="LocalForward",
                value_text=f"{self.local_port} {self.remote_host}:{self.remote_port}",
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        if self.remote_host == "localhost":
            remote_text = f"port {self.remote_port} of the host"
        else:
            remote_text = f"port {self.remote_port} of `{self.remote_host}`, as seen from the host"
        return f"opens http://localhost:{self.local_port} on this computer, which leads to {remote_text}"

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        port_forwards: list[Self] = []
        other_lines: list[config_settings.ConfigLine] = []
        for config_line in config_lines:
            forward_match = _PORT_FORWARD_PATTERN.fullmatch(config_line.value_text)
            if (config_line.lowercase_keyword != "localforward") or (forward_match is None):
                other_lines.append(config_line)
                continue
            try:
                port_forward = cls(
                    local_port=int(forward_match["local_port"]),
                    remote_port=int(forward_match["remote_port"]),
                    remote_host=forward_match["remote_host"],
                )
                port_forwards.append(port_forward)
            except ValueError:
                other_lines.append(config_line)
        return port_forwards, other_lines


## } MODULE
