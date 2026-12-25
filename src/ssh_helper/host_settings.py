## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias

## personal
from huginn import manage_shell

## local
from ssh_helper import ssh_config
from ssh_helper.host_config import host_aliases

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


def query_host_settings(
    *,
    alias: str,
) -> HostSettings:
    """Return what the SSH config of the user makes `ssh` do for the host."""
    config_path = ssh_config.get_config_path()
    if not config_path.is_file():
        raise FileNotFoundError(f"SSH config not found; searched for {config_path}.")
    setting_values = query_setting_values(
        alias=alias,
        config_path=config_path,
    )
    default_values = query_default_values(alias=alias)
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
