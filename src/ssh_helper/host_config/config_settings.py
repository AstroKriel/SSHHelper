## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
import shlex
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

_CONFIG_LINE_PATTERN = re.compile(r"(?P<keyword>[A-Za-z0-9]+)(?:\s*=\s*|\s+)(?P<value_text>.*)")

##
## === DATA TYPES
##


@dataclass(frozen=True)
class ConfigLine:
    """
    One setting of an SSH config, as written.

    Fields
    ---
    - `value_text`:
        Everything after the keyword, quotes included, so the line can be written back unchanged.
    """

    keyword: str
    value_text: str

    @property
    def lowercase_keyword(
        self,
    ) -> str:
        """The keyword in the one form used to compare it, since `ssh` ignores its case."""
        return self.keyword.lower()

    @property
    def values(
        self,
    ) -> list[str]:
        try:
            return shlex.split(
                self.value_text,
                comments=True,
            )
        except ValueError:
            return self.value_text.split()

    @property
    def text(
        self,
    ) -> str:
        return f"{self.keyword} {self.value_text}"


class ConfigSetting(ABC):
    """Something the user wants from a connection, and the SSH settings that give it."""

    @property
    @abstractmethod
    def config_lines(
        self,
    ) -> list[ConfigLine]:
        """The lines that `extract_from_lines` reads back into an equal instance."""

    @property
    @abstractmethod
    def explanation(
        self,
    ) -> str:
        """What the setting does, in plain words."""

    @classmethod
    @abstractmethod
    def extract_from_lines(
        cls,
        config_lines: Sequence[ConfigLine],
    ) -> tuple[Sequence[Self], list[ConfigLine]]:
        """
        Return the instances these lines describe, and the lines left over.

        A line is only taken when writing it back would mean exactly the same; any other line is left over.
        """


##
## === READING LINES
##


def parse_config_line(
    line: str,
) -> ConfigLine | None:
    """Return the setting on this line, or `None` for a comment or an empty line."""
    line_match = _CONFIG_LINE_PATTERN.fullmatch(line.strip())
    if line_match is None:
        return None
    return ConfigLine(
        keyword=line_match["keyword"],
        value_text=line_match["value_text"],
    )


def split_config_lines(
    *,
    config_lines: Sequence[ConfigLine],
    keywords: Sequence[str],
) -> tuple[list[ConfigLine], list[ConfigLine]]:
    """Return the lines with one of these keywords, then all others; both keep their order."""
    lowercase_keywords = {_keyword.lower() for _keyword in keywords}
    matching_lines = [_line for _line in config_lines if _line.lowercase_keyword in lowercase_keywords]
    other_lines = [_line for _line in config_lines if _line.lowercase_keyword not in lowercase_keywords]
    return matching_lines, other_lines


def collect_value_texts(
    config_lines: Sequence[ConfigLine],
) -> dict[str, str] | None:
    """Return the value of each lower-case keyword, or `None` when a keyword is repeated."""
    value_texts = {_line.lowercase_keyword: _line.value_text for _line in config_lines}
    if len(value_texts) != len(config_lines):
        return None
    return value_texts


## } MODULE
