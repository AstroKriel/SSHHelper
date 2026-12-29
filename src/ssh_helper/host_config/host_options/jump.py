## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self, override

## personal
from heimdall import validate_types

## local
from ssh_helper.host_config import config_settings, host_aliases
from ssh_helper.host_config.host_options._base_option import HostOption

##
## === JUMP
##


@dataclass(frozen=True)
class Jump(HostOption):
    """Connect through another host first."""

    via: str

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_string(
            param=self.via,
            param_name=f"{type(self).__name__}.via",
        )
        host_aliases.ensure_valid_alias(alias=self.via)
        if self.via.lower() == "none":
            raise ValueError("Jump: `via` must name a host; `none` means no jump to `ssh`.")

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        return [
            config_settings.ConfigLine(
                keyword="ProxyJump",
                value_text=self.via,
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        return f"connects through `{self.via}` first, since the host cannot be reached directly"

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        jump_lines, other_lines = config_settings.split_config_lines(
            config_lines=config_lines,
            keywords=["ProxyJump"],
        )
        ## `ssh` follows whichever of the two comes first, so a jump beside a `ProxyCommand` is left where it is
        proxy_lines, _ = config_settings.split_config_lines(
            config_lines=other_lines,
            keywords=["ProxyCommand"],
        )
        if (len(jump_lines) != 1) or (len(proxy_lines) > 0):
            return [], list(config_lines)
        try:
            return [cls(via=jump_lines[0].value_text)], other_lines
        except ValueError:
            return [], list(config_lines)


## } MODULE
