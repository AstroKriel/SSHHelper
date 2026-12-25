## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from dataclasses import dataclass

## local
from ssh_helper.host_config import (
    config_blocks,
    config_settings,
    host_aliases,
)

##
## === DATA TYPES
##


@dataclass(frozen=True)
class ConfigSection:
    """
    Part of an SSH config file, as written; the texts of all sections, joined in order, are the file.

    Fields
    ---
    - `text`:
        A block with the comments right above it and the empty lines below it, or whatever lies between two blocks.

    - `header_line`:
        The `Host` or `Match` line of the block; `None` for text outside a block.
    """

    text: str
    header_line: config_settings.ConfigLine | None = None

    @property
    def patterns(
        self,
    ) -> list[str]:
        """Every name or pattern after `Host`, without repeats; empty when this is not a `Host` block."""
        if (self.header_line is None) or (self.header_line.lowercase_keyword != "host"):
            return []
        return list(dict.fromkeys(self.header_line.values))


##
## === SPLITTING THE FILE
##


def _parse_header_line(
    line: str,
) -> config_settings.ConfigLine | None:
    parsed_line = config_settings.parse_config_line(line)
    if (parsed_line is None) or (parsed_line.lowercase_keyword not in ("host", "match")):
        return None
    return parsed_line


def _check_line_is_comment(
    line: str,
) -> bool:
    return line.strip().startswith("#")


def _check_line_is_empty(
    line: str,
) -> bool:
    return line.strip() == ""


def _find_block_start(
    *,
    lines: list[str],
    header_index: int,
) -> int:
    ## an indented comment belongs to the block above it
    start_index = header_index
    while (start_index > 0) and lines[start_index - 1].startswith("#"):
        start_index -= 1
    return start_index


def _find_block_end(
    *,
    lines: list[str],
    header_index: int,
    limit_index: int,
) -> int:
    """Return where the block stops: after its last setting, the comments right below that, and any empty lines."""
    end_index = header_index + 1
    for line_index in range(header_index + 1, limit_index):
        line_is_setting = not (_check_line_is_empty(lines[line_index]) or _check_line_is_comment(lines[line_index]))
        if line_is_setting:
            end_index = line_index + 1
    while (end_index < limit_index) and _check_line_is_comment(lines[end_index]):
        end_index += 1
    while (end_index < limit_index) and _check_line_is_empty(lines[end_index]):
        end_index += 1
    return end_index


def split_config_text(
    config_text: str,
) -> list[ConfigSection]:
    """Split the text of an SSH config file into its blocks and the text around them; nothing is lost."""
    lines = config_text.splitlines(keepends=True)
    header_lines = {
        _line_index: _header_line
        for _line_index, _line in enumerate(lines) if (_header_line := _parse_header_line(_line)) is not None
    }
    block_starts = [
        _find_block_start(
            lines=lines,
            header_index=_header_index,
        ) for _header_index in header_lines
    ]
    sections: list[ConfigSection] = []
    previous_end = 0
    for block_index, (header_index, header_line) in enumerate(header_lines.items()):
        block_start = block_starts[block_index]
        limit_index = [*block_starts, len(lines)][block_index + 1]
        block_end = _find_block_end(
            lines=lines,
            header_index=header_index,
            limit_index=limit_index,
        )
        sections.append(ConfigSection(text="".join(lines[previous_end:block_start])))
        sections.append(
            ConfigSection(
                text="".join(lines[block_start:block_end]),
                header_line=header_line,
            ),
        )
        previous_end = block_end
    sections.append(ConfigSection(text="".join(lines[previous_end:])))
    return [_section for _section in sections if _section.text != ""]


##
## === READING HOSTS
##


def _check_line_is_decoration(
    line: str,
) -> bool:
    """Whether the line is a comment without a word in it, such as a ruler."""
    has_word = any(_character.isalnum() for _character in line)
    return _check_line_is_comment(line) and (not has_word)


def read_hosts(
    section: ConfigSection,
) -> list[config_blocks.SSHHost]:
    """
    Return one host for each name after `Host`, all with the settings of the block.

    Comments become notes, apart from those without a word in them. Raises when the block is not just hosts.
    """
    if len(section.patterns) == 0:
        raise ValueError("only a `Host` block describes a host.")
    for pattern in section.patterns:
        pattern_is_alias = host_aliases.check_alias_is_valid(pattern)
        if not pattern_is_alias:
            raise ValueError(f"`{pattern}` is a pattern rather than the name of one host.")
    body_lines: list[str] = []
    for line in section.text.splitlines():
        parsed_line = config_settings.parse_config_line(line)
        if (parsed_line is not None) and (parsed_line.lowercase_keyword == "include"):
            raise ValueError("it holds an `Include` line, which only applies to this block.")
        line_is_header = _parse_header_line(line) is not None
        if line_is_header:
            _, _, header_comment = line.partition("#")
            body_lines.append(f"# {header_comment}")
        else:
            body_lines.append(line)
    body_text = "\n".join(_line for _line in body_lines if not _check_line_is_decoration(_line))
    ssh_hosts: list[config_blocks.SSHHost] = []
    for alias in section.patterns:
        ssh_host = config_blocks.parse_config_block(f"Host {alias}\n{body_text}")
        assert isinstance(ssh_host, config_blocks.SSHHost)
        ssh_hosts.append(ssh_host)
    return ssh_hosts


## } MODULE
