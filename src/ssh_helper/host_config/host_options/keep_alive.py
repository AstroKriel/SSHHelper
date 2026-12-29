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
from ssh_helper.host_config import config_settings
from ssh_helper.host_config.host_options._base_option import HostOption

##
## === KEEP ALIVE
##


@dataclass(frozen=True)
class KeepAlive(HostOption):
    """
    Check on the host while nothing happens, so an idle session is not dropped.

    Fields
    ---
    - `interval_seconds`:
        Quiet time before each check.

    - `max_missed`:
        Checks in a row that may go unanswered; `None` leaves it to `ssh`.
    """

    interval_seconds: int
    max_missed: int | None = None

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_finite_int(
            param=self.interval_seconds,
            param_name=f"{type(self).__name__}.interval_seconds",
            require_positive=True,
            allow_zero=False,
        )
        validate_types.ensure_finite_int(
            param=self.max_missed,
            param_name=f"{type(self).__name__}.max_missed",
            allow_none=True,
            require_positive=True,
            allow_zero=False,
        )

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        keep_alive_lines = [
            config_settings.ConfigLine(
                keyword="ServerAliveInterval",
                value_text=str(self.interval_seconds),
            ),
        ]
        if self.max_missed is not None:
            keep_alive_lines.append(
                config_settings.ConfigLine(
                    keyword="ServerAliveCountMax",
                    value_text=str(self.max_missed),
                ),
            )
        return keep_alive_lines

    @property
    @override
    def explanation(
        self,
    ) -> str:
        check_text = f"checks on the host after {self.interval_seconds} quiet seconds, so an idle session is not dropped"
        if self.max_missed is None:
            return check_text
        else:
            return f"{check_text}; gives up after {self.max_missed} unanswered checks"

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        keep_alive_lines, other_lines = config_settings.split_config_lines(
            config_lines=config_lines,
            keywords=["ServerAliveInterval", "ServerAliveCountMax"],
        )
        value_texts = config_settings.collect_value_texts(keep_alive_lines)
        if (value_texts is None) or ("serveraliveinterval" not in value_texts):
            return [], list(config_lines)
        try:
            if "serveralivecountmax" in value_texts:
                max_missed = int(value_texts["serveralivecountmax"])
            else:
                max_missed = None
            keep_alive = cls(
                interval_seconds=int(value_texts["serveraliveinterval"]),
                max_missed=max_missed,
            )
        except ValueError:
            return [], list(config_lines)
        return [keep_alive], other_lines


## } MODULE
