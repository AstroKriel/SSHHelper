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
from ssh_helper.host_config import config_settings, setting_meanings
from ssh_helper.host_config.host_options._base_option import HostOption

##
## === RAW SETTING
##


@dataclass(frozen=True)
class RawSetting(HostOption):
    """Any one setting without a class of its own, kept as written."""

    keyword: str
    value_text: str

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_string(
            param=self.keyword,
            param_name=f"{type(self).__name__}.keyword",
        )
        validate_types.ensure_nonblank_string(
            param=self.value_text,
            param_name=f"{type(self).__name__}.value_text",
        )
        if re.fullmatch(r"[A-Za-z0-9]+", self.keyword) is None:
            raise ValueError(f"RawSetting: `keyword` must be the name of an SSH setting; got `{self.keyword}`.")
        if self.keyword.lower() in ("host", "match", "include"):
            raise ValueError(f"RawSetting: `keyword` must be a setting of one host; got `{self.keyword}`.")
        if len(self.value_text.splitlines()) != 1:
            raise ValueError(f"RawSetting: `value_text` for `{self.keyword}` must be one line of text.")

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        return [
            config_settings.ConfigLine(
                keyword=self.keyword,
                value_text=self.value_text,
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        return setting_meanings.get_setting_meaning(keyword=self.keyword).meaning

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        raw_settings = [
            cls(
                keyword=_line.keyword,
                value_text=_line.value_text,
            ) for _line in config_lines
        ]
        return raw_settings, []


## } MODULE
