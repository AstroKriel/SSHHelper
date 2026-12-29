## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import override

## personal
from heimdall import validate_types

## local
from ssh_helper.host_config import (
    config_settings,
    host_aliases,
    host_options,
    login_methods,
)

_HOSTNAME_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._:-]*")
_USER_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@-]*")
_LOGIN_TYPES: tuple[type[login_methods.LoginMethod], ...] = (
    login_methods.KeyLogin,
    login_methods.InteractiveLogin,
)
## `RawSetting` takes every line it is given, so it reads last
_OPTION_TYPES: tuple[type[host_options.HostOption], ...] = (
    host_options.Jump,
    host_options.PortForward,
    host_options.SharedLogin,
    host_options.KeepAlive,
    host_options.AgentForwarding,
    host_options.RawSetting,
)

## a second one of these would be ignored by `ssh`, which keeps the first value it reads
_SINGLE_OPTION_TYPES: tuple[type[host_options.HostOption], ...] = (
    host_options.Jump,
    host_options.SharedLogin,
    host_options.KeepAlive,
    host_options.AgentForwarding,
)
_INDENT = " " * 4
_PURPOSE_LABEL = "purpose: "
_NOTE_LABEL = "note: "

##
## === CONFIG BLOCKS
## a block is one `Host` line and what is under it. What SSH has no setting for is kept in comments, so the file stays
## the only copy, and can still be edited by hand.
##


def _ensure_one_line(
    *,
    text: str,
    param_name: str,
) -> None:
    if (text.strip() != text) or (len(text.splitlines()) != 1):
        raise ValueError(f"`{param_name}` must be one line of text, with no spaces around it; got `{text}`.")


@dataclass(frozen=True, kw_only=True)
class ConfigBlock(ABC):
    """
    One `Host` block of the SSH config.

    Fields
    ---
    - `options`:
        At most one of each kind, except `PortForward` and `RawSetting`.

    - `notes`:
        Anything worth remembering that SSH has no setting for, e.g. that a VPN is needed; one line each.
    """

    options: tuple[host_options.HostOption, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_sequence(
            param=self.options,
            param_name=f"{type(self).__name__}.options",
            valid_seq_types=tuple,
            valid_elem_types=host_options.HostOption,
        )
        validate_types.ensure_tuple_of_strings(
            param=self.notes,
            param_name=f"{type(self).__name__}.notes",
        )
        for option_type in _SINGLE_OPTION_TYPES:
            num_options = len([_option for _option in self.options if isinstance(_option, option_type)])
            if num_options > 1:
                raise ValueError(f"`options` must hold at most one `{option_type.__name__}`; got {num_options}.")
        for note in self.notes:
            _ensure_one_line(
                text=note,
                param_name="notes",
            )

    @property
    @abstractmethod
    def pattern(
        self,
    ) -> str:
        """What follows `Host` on the first line."""

    @property
    def comments(
        self,
    ) -> list[str]:
        return [f"{_NOTE_LABEL}{_note}" for _note in self.notes]

    @property
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        ## `ssh` keeps the first value of most settings, so raw settings go after the options they might repeat
        raw_settings = [_option for _option in self.options if isinstance(_option, host_options.RawSetting)]
        known_options = [_option for _option in self.options if not isinstance(_option, host_options.RawSetting)]
        return [_line for _option in [*known_options, *raw_settings] for _line in _option.config_lines]

    @property
    def config_text(
        self,
    ) -> str:
        text_lines = [
            f"Host {self.pattern}",
            *[f"{_INDENT}## {_comment}" for _comment in self.comments],
            *[f"{_INDENT}{_line.text}" for _line in self.config_lines],
        ]
        return "\n".join(text_lines) + "\n"


@dataclass(frozen=True, kw_only=True)
class SSHHost(ConfigBlock):
    """
    Everything known about one connection.

    Fields
    ---
    - `hostname`:
        Address of the host; `None` uses the alias.

    - `user`:
        Username on the host; `None` uses the one on this computer.

    - `login`:
        `None` leaves it to `ssh`, which tries its default keys and then a password.

    - `purpose`:
        What the host is for; one line.
    """

    alias: str
    hostname: str | None = None
    user: str | None = None
    login: login_methods.LoginMethod | None = None
    purpose: str | None = None

    @override
    def __post_init__(
        self,
    ) -> None:
        super().__post_init__()
        validate_types.ensure_string(
            param=self.alias,
            param_name=f"{type(self).__name__}.alias",
        )
        validate_types.ensure_string(
            param=self.hostname,
            param_name=f"{type(self).__name__}.hostname",
            allow_none=True,
        )
        validate_types.ensure_string(
            param=self.user,
            param_name=f"{type(self).__name__}.user",
            allow_none=True,
        )
        validate_types.ensure_type(
            param=self.login,
            param_name=f"{type(self).__name__}.login",
            valid_types=login_methods.LoginMethod,
            allow_none=True,
        )
        validate_types.ensure_string(
            param=self.purpose,
            param_name=f"{type(self).__name__}.purpose",
            allow_none=True,
        )
        host_aliases.ensure_valid_alias(alias=self.alias)
        if (self.hostname is not None) and (_HOSTNAME_PATTERN.fullmatch(self.hostname) is None):
            raise ValueError(f"`hostname` must be a host name or an address; got `{self.hostname}`.")
        if (self.user is not None) and (_USER_PATTERN.fullmatch(self.user) is None):
            raise ValueError(f"`user` must be a username; got `{self.user}`.")
        if self.purpose is not None:
            _ensure_one_line(
                text=self.purpose,
                param_name="purpose",
            )

    @property
    @override
    def pattern(
        self,
    ) -> str:
        return self.alias

    @property
    @override
    def comments(
        self,
    ) -> list[str]:
        if self.purpose is None:
            return super().comments
        else:
            return [f"{_PURPOSE_LABEL}{self.purpose}", *super().comments]

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        host_lines: list[config_settings.ConfigLine] = []
        if self.hostname is not None:
            host_lines.append(
                config_settings.ConfigLine(
                    keyword="HostName",
                    value_text=self.hostname,
                ),
            )
        if self.user is not None:
            host_lines.append(
                config_settings.ConfigLine(
                    keyword="User",
                    value_text=self.user,
                ),
            )
        if self.login is not None:
            host_lines.extend(self.login.config_lines)
        return [*host_lines, *super().config_lines]

    @property
    def ssh_key_login(
        self,
    ) -> login_methods.KeyLogin | None:
        """The login when it uses a key, else `None`."""
        if isinstance(self.login, login_methods.KeyLogin):
            return self.login
        else:
            return None

    @property
    def jump(
        self,
    ) -> host_options.Jump | None:
        jumps = [_option for _option in self.options if isinstance(_option, host_options.Jump)]
        if len(jumps) == 0:
            return None
        return jumps[0]


@dataclass(frozen=True, kw_only=True)
class HostDefaults(ConfigBlock):
    """The `Host *` block: options for every host that does not set them itself."""

    @property
    @override
    def pattern(
        self,
    ) -> str:
        return "*"


##
## === READING BLOCKS
##


def _extract_options(
    config_lines: Sequence[config_settings.ConfigLine],
) -> tuple[host_options.HostOption, ...]:
    options: list[host_options.HostOption] = []
    remaining_lines = list(config_lines)
    for option_type in _OPTION_TYPES:
        found_options, remaining_lines = option_type.extract_from_lines(remaining_lines)
        options.extend(found_options)
    return tuple(options)


def _extract_login(
    config_lines: Sequence[config_settings.ConfigLine],
) -> tuple[login_methods.LoginMethod | None, list[config_settings.ConfigLine]]:
    for login_type in _LOGIN_TYPES:
        found_logins, remaining_lines = login_type.extract_from_lines(config_lines)
        if len(found_logins) > 0:
            return found_logins[0], remaining_lines
    return None, list(config_lines)


def _extract_plain_value(
    *,
    config_lines: Sequence[config_settings.ConfigLine],
    keyword: str,
    value_pattern: re.Pattern[str],
) -> tuple[str | None, list[config_settings.ConfigLine]]:
    matching_lines, other_lines = config_settings.split_config_lines(
        config_lines=config_lines,
        keywords=[keyword],
    )
    if (len(matching_lines) != 1) or (value_pattern.fullmatch(matching_lines[0].value_text) is None):
        return None, list(config_lines)
    return matching_lines[0].value_text, other_lines


def _create_host(
    *,
    alias: str,
    comments: Sequence[str],
    config_lines: Sequence[config_settings.ConfigLine],
) -> SSHHost:
    purposes = [_comment for _comment in comments if _comment.startswith(_PURPOSE_LABEL)]
    if len(purposes) > 0:
        purpose = purposes[0].removeprefix(_PURPOSE_LABEL).strip()
    else:
        purpose = None
    notes = [_comment.removeprefix(_NOTE_LABEL).strip() for _comment in comments if _comment not in purposes[:1]]
    hostname, remaining_lines = _extract_plain_value(
        config_lines=config_lines,
        keyword="HostName",
        value_pattern=_HOSTNAME_PATTERN,
    )
    user, remaining_lines = _extract_plain_value(
        config_lines=remaining_lines,
        keyword="User",
        value_pattern=_USER_PATTERN,
    )
    login, remaining_lines = _extract_login(remaining_lines)
    return SSHHost(
        alias=alias,
        hostname=hostname,
        user=user,
        login=login,
        options=_extract_options(remaining_lines),
        purpose=purpose,
        notes=tuple(notes),
    )


def parse_config_block(
    config_text: str,
) -> ConfigBlock:
    """
    Read the text of one block, as `config_text` writes it or as edited by hand.

    Settings without a class become a `RawSetting`, and comments without a label become notes, so nothing is lost.
    Raises when the text is not exactly one block for one alias or for `*`.
    """
    comments: list[str] = []
    parsed_lines: list[config_settings.ConfigLine] = []
    for line in config_text.splitlines():
        parsed_line = config_settings.parse_config_line(line)
        if parsed_line is not None:
            parsed_lines.append(parsed_line)
        elif line.strip().startswith("#"):
            comments.append(line.strip().lstrip("#").strip())
        elif line.strip() != "":
            raise ValueError(f"not an SSH setting: `{line.strip()}`.")
    comments = [_comment for _comment in comments if _comment != ""]
    header_lines, setting_lines = config_settings.split_config_lines(
        config_lines=parsed_lines,
        keywords=["Host", "Match", "Include"],
    )
    text_is_one_block = (
        (len(header_lines) == 1)
        and (header_lines[0].lowercase_keyword == "host")
        and (len(header_lines[0].values) == 1)
        and (parsed_lines[0] is header_lines[0])
    )
    if not text_is_one_block:
        raise ValueError("the text must hold exactly one `Host` line, with one name, before any setting.")
    pattern = header_lines[0].values[0]
    if pattern == "*":
        return HostDefaults(
            options=_extract_options(setting_lines),
            notes=tuple(_comment.removeprefix(_NOTE_LABEL).strip() for _comment in comments),
        )
    else:
        return _create_host(
            alias=pattern,
            comments=comments,
            config_lines=setting_lines,
        )


## } MODULE
