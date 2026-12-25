## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self, override

## local
from ssh_helper.host_config import config_settings, setting_meanings
from ssh_helper.host_config.host_options._base_option import HostOption

##
## === AGENT FORWARDING
##


@dataclass(frozen=True)
class AgentForwarding(HostOption):
    """Let the host log in elsewhere with the keys of this computer."""

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        return [
            config_settings.ConfigLine(
                keyword="ForwardAgent",
                value_text="yes",
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        return setting_meanings.get_setting_meaning(keyword="ForwardAgent").meaning

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        agent_lines, other_lines = config_settings.split_config_lines(
            config_lines=config_lines,
            keywords=["ForwardAgent"],
        )
        if [_line.value_text for _line in agent_lines] != ["yes"]:
            return [], list(config_lines)
        return [cls()], other_lines


## } MODULE
