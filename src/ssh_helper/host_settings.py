## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias

## personal
from huginn import manage_shell

## local
from ssh_helper import ssh_config
from ssh_helper.host_config import host_aliases

DEFAULT_PORT = 22

## [ssh://][user@]name[:port], where a name with colons in it is in brackets
_JUMP_PATTERN = re.compile(r"(?:ssh://)?(?:[^@]*@)?\[?(?P<jump_name>[^\[\]@]+?)\]?(?::\d+)?")

##
## === TYPE ALIASES
##

## lower-case keyword to every value it has; `IdentityFile` and `LocalForward` can have several
SettingValues: TypeAlias = dict[str, list[str]]

##
## === DATA TYPES
##


@dataclass(frozen=True)
class HostSettings:
    """
    What `ssh` uses for one host, worked out by `ssh` itself.

    Fields
    ---
    - `changed_values`:
        Only the settings that differ from what `ssh` does without a config.
    """

    alias: str
    hostname: str
    user: str
    changed_values: Mapping[str, list[str]]

    @property
    def allows_keys(
        self,
    ) -> bool:
        """Whether `ssh` offers a key at all, rather than only asking for a password or a code."""
        allowed_methods = self.changed_values.get("preferredauthentications")
        return (allowed_methods is None) or ("publickey" in allowed_methods[0].split(","))

    @property
    def named_key_paths(
        self,
    ) -> list[Path]:
        """The keys the SSH config names, apart from any path that `ssh` only completes when it connects."""
        key_texts = self.changed_values.get("identityfile", [])
        return [
            Path(_key_text).expanduser() for _key_text in key_texts
            if (_key_text != "none") and ("%" not in _key_text) and ("${" not in _key_text)
        ]

    @property
    def port(
        self,
    ) -> int:
        return int(self.changed_values.get("port", [str(DEFAULT_PORT)])[0])

    @property
    def host_key_alias(
        self,
    ) -> str | None:
        """The name the key of the host is kept under, when the SSH config gives one instead of its address."""
        return self.changed_values.get("hostkeyalias", [None])[0]

    @property
    def jump_names(
        self,
    ) -> list[str]:
        """The hosts to connect through, in order, without any user or port."""
        return extract_jump_names(",".join(self.changed_values.get("proxyjump", [])))


##
## === READING JUMPS
##


def extract_jump_names(
    value_text: str,
) -> list[str]:
    """Return the hosts in the value of a `ProxyJump`, in order, without any user or port."""
    jump_names: list[str] = []
    for jump_text in value_text.split(","):
        jump_match = _JUMP_PATTERN.fullmatch(jump_text)
        if (jump_match is not None) and (jump_text != "none"):
            jump_names.append(jump_match["jump_name"])
    return jump_names


##
## === ASKING SSH
##


def _parse_setting_values(
    settings_text: str,
) -> SettingValues:
    setting_values: SettingValues = {}
    for line in settings_text.splitlines():
        keyword, _, value = line.partition(" ")
        setting_values.setdefault(keyword.lower(), []).append(value)
    return setting_values


def query_setting_values(
    *,
    alias: str,
    config_path: Path,
) -> SettingValues:
    """Return every setting `ssh` would use for the host with this config, defaults included; connects to nothing."""
    host_aliases.ensure_valid_alias(alias=alias)
    cmd_show_settings = [
        "ssh",
        "-F",
        str(config_path),
        "-G",
        alias,
    ]
    cmd_outcome = manage_shell.query_cmd_and_capture_outcome(cmd_parts=cmd_show_settings)
    if cmd_outcome.exit_code != 0:
        raise ValueError(f"`ssh` cannot read {config_path}: {cmd_outcome.stderr.strip()}")
    return _parse_setting_values(cmd_outcome.stdout)


def query_default_values(
    *,
    alias: str,
) -> SettingValues:
    """Return every setting `ssh` would use for the host without any config."""
    return query_setting_values(
        alias=alias,
        config_path=Path("/dev/null"),
    )


def _query_changed_settings(
    *,
    alias: str,
    default_values: SettingValues,
) -> HostSettings:
    setting_values = query_setting_values(
        alias=alias,
        config_path=ssh_config.get_config_path(),
    )
    changed_values = {
        _keyword: _values
        for _keyword, _values in setting_values.items()
        if (_keyword not in ("host", "hostname", "user")) and (_values != default_values.get(_keyword))
    }
    return HostSettings(
        alias=alias,
        hostname=setting_values["hostname"][0],
        user=setting_values["user"][0],
        changed_values=changed_values,
    )


def query_host_settings(
    *,
    alias: str,
) -> HostSettings:
    """Return what the SSH config of the user makes `ssh` do for the host."""
    config_path = ssh_config.get_config_path()
    if not config_path.is_file():
        raise FileNotFoundError(f"SSH config not found; searched for {config_path}.")
    return _query_changed_settings(
        alias=alias,
        default_values=query_default_values(alias=alias),
    )


def query_address_settings(
    *,
    alias: str,
) -> HostSettings:
    """Return the same for an alias or an address, also when there is no SSH config."""
    if ssh_config.get_config_path().is_file():
        return query_host_settings(alias=alias)
    default_values = query_default_values(alias=alias)
    return HostSettings(
        alias=alias,
        hostname=default_values["hostname"][0],
        user=default_values["user"][0],
        changed_values={},
    )


def query_settings_of_every_host() -> list[HostSettings]:
    """Return the same for every host the SSH config names; empty without a config."""
    aliases = ssh_config.get_aliases()
    if len(aliases) == 0:
        return []
    ## what `ssh` does without a config is the same for every host, apart from its name
    default_values = query_default_values(alias=aliases[0])
    return [
        _query_changed_settings(
            alias=_alias,
            default_values=default_values,
        ) for _alias in aliases
    ]


def query_values_from_elsewhere(
    *,
    settings: HostSettings,
    host_path: Path,
) -> dict[str, list[str]]:
    """
    Return the settings the file of the host does not account for.

    This covers settings only made elsewhere, and settings the file makes but another part of the config changes.
    """
    values_from_host_file = query_setting_values(
        alias=settings.alias,
        config_path=host_path,
    )
    return {
        _keyword: _values
        for _keyword, _values in settings.changed_values.items() if _values != values_from_host_file.get(_keyword)
    }


## } MODULE
