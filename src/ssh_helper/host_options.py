## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from abc import ABC
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self, override

## local
from ssh_helper import (
    config_settings,
    setting_meanings,
    ssh_keys,
)

_ALIAS_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
_PORT_FORWARD_PATTERN = re.compile(
    r"(?P<local_port>\d+)\s+(?P<remote_host>[A-Za-z0-9_][A-Za-z0-9._-]*):(?P<remote_port>\d+)",
)
_DURATION_PATTERN = re.compile(r"(\d+[smhdw]?)+", re.IGNORECASE)
_MAX_PORT = 65535

##
## === ALIASES
##


def check_alias_is_valid(
    alias: str,
) -> bool:
    return _ALIAS_PATTERN.fullmatch(alias) is not None


def ensure_valid_alias(
    *,
    alias: str,
) -> None:
    alias_is_valid = check_alias_is_valid(alias)
    if not alias_is_valid:
        raise ValueError(
            "a host alias must hold only letters, digits, `.`, `-`, and `_`, and start with a letter, digit, or "
            f"`_`; got `{alias}`.",
        )


##
## === HOST OPTIONS
## what a connection does beyond logging in; a block can have any number, in any mix.
##


class HostOption(config_settings.ConfigSetting, ABC):
    pass


@dataclass(frozen=True)
class Jump(HostOption):
    """Connect through another host first."""

    via: str

    def __post_init__(
        self,
    ) -> None:
        ensure_valid_alias(alias=self.via)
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
        for port in (self.local_port, self.remote_port):
            if not (1 <= port <= _MAX_PORT):
                raise ValueError(f"PortForward: a port must be from 1 to {_MAX_PORT}; got {port}.")
        ensure_valid_alias(alias=self.remote_host)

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


@dataclass(frozen=True)
class SharedLogin(HostOption):
    """
    Share one login between terminals, so a password or 2FA code is typed once.

    Fields
    ---
    - `keep_for`:
        How long the login stays open after the last terminal closes, as SSH writes a time, e.g. `8h` or `30m`.
    """

    keep_for: str

    def __post_init__(
        self,
    ) -> None:
        if _DURATION_PATTERN.fullmatch(self.keep_for) is None:
            raise ValueError(f"SharedLogin: `keep_for` must be a time such as `8h` or `30m`; got `{self.keep_for}`.")

    @staticmethod
    def get_sockets_dir() -> Path:
        """Return the folder that must exist before `ssh` can share a login."""
        return ssh_keys.SSH_DIR / "ctrl"

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        sockets_dir_text = ssh_keys.get_portable_path_text(self.get_sockets_dir())
        return [
            config_settings.ConfigLine(
                keyword="ControlMaster",
                value_text="auto",
            ),
            config_settings.ConfigLine(
                keyword="ControlPath",
                value_text=f"{sockets_dir_text}/%r@%h:%p",
            ),
            config_settings.ConfigLine(
                keyword="ControlPersist",
                value_text=self.keep_for,
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        return (
            "shares one login between terminals, so a password or 2FA code is typed once; the login stays open for "
            f"{self.keep_for} after the last terminal closes"
        )

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        control_lines, other_lines = config_settings.split_config_lines(
            config_lines=config_lines,
            keywords=["ControlMaster", "ControlPath", "ControlPersist"],
        )
        value_texts = config_settings.collect_value_texts(control_lines)
        if (value_texts is None) or ("controlpersist" not in value_texts):
            return [], list(config_lines)
        try:
            shared_login = cls(keep_for=value_texts["controlpersist"])
        except ValueError:
            return [], list(config_lines)
        ## another `ControlMaster` or `ControlPath` means something else, so it is left as it is
        if value_texts != config_settings.collect_value_texts(shared_login.config_lines):
            return [], list(config_lines)
        return [shared_login], other_lines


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
        if self.interval_seconds < 1:
            raise ValueError(f"KeepAlive: `interval_seconds` must be at least 1; got {self.interval_seconds}.")
        if (self.max_missed is not None) and (self.max_missed < 1):
            raise ValueError(f"KeepAlive: `max_missed` must be at least 1; got {self.max_missed}.")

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


@dataclass(frozen=True)
class RawSetting(HostOption):
    """Any one setting without a class of its own, kept as written."""

    keyword: str
    value_text: str

    def __post_init__(
        self,
    ) -> None:
        if re.fullmatch(r"[A-Za-z0-9]+", self.keyword) is None:
            raise ValueError(f"RawSetting: `keyword` must be the name of an SSH setting; got `{self.keyword}`.")
        if self.keyword.lower() in ("host", "match", "include"):
            raise ValueError(f"RawSetting: `keyword` must be a setting of one host; got `{self.keyword}`.")
        if (self.value_text.strip() == "") or (len(self.value_text.splitlines()) != 1):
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


## `RawSetting` takes every line it is given, so it reads last
OPTION_TYPES: tuple[type[HostOption], ...] = (
    Jump,
    PortForward,
    SharedLogin,
    KeepAlive,
    AgentForwarding,
    RawSetting,
)

## a second one of these would be ignored by `ssh`, which keeps the first value it reads
SINGLE_OPTION_TYPES: tuple[type[HostOption], ...] = (
    Jump,
    SharedLogin,
    KeepAlive,
    AgentForwarding,
)

## } MODULE
