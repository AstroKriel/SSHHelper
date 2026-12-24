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

##
## === TYPE ALIASES
##

## lower-case keyword to every value it has; `IdentityFile` and `LocalForward` can have several
SettingValues: TypeAlias = dict[str, list[str]]

##
## === DATA TYPES
##


@dataclass(frozen=True)
class SettingMeaning:
    name: str
    meaning: str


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
## === MEANINGS
##

_SETTING_MEANINGS = [
    SettingMeaning(
        name="ProxyJump",
        meaning="connects through this host first, for machines that cannot be reached directly",
    ),
    SettingMeaning(
        name="ProxyCommand",
        meaning="reaches the host through this command instead of connecting directly",
    ),
    SettingMeaning(
        name="Port",
        meaning="connects to this port instead of 22",
    ),
    SettingMeaning(
        name="IdentityFile",
        meaning="the key used to log in",
    ),
    SettingMeaning(
        name="IdentitiesOnly",
        meaning="offers only the key named here, so a host that counts failed logins does not lock you out",
    ),
    SettingMeaning(
        name="PreferredAuthentications",
        meaning="the ways to log in, in the order they are tried; `keyboard-interactive` covers 2FA codes",
    ),
    SettingMeaning(
        name="AddKeysToAgent",
        meaning="remembers a key once its passphrase is typed, so it is not asked for again",
    ),
    SettingMeaning(
        name="ForwardAgent",
        meaning="lets this host log in elsewhere with your local keys; anyone with root there can use them "
        "while you are connected",
    ),
    SettingMeaning(
        name="LocalForward",
        meaning="opens a port on this computer that leads to a port at the other end, e.g. for Jupyter",
    ),
    SettingMeaning(
        name="RemoteForward",
        meaning="opens a port on the host that leads back to this computer",
    ),
    SettingMeaning(
        name="DynamicForward",
        meaning="opens a local proxy on this port, so a browser can reach sites through the host",
    ),
    SettingMeaning(
        name="ExitOnForwardFailure",
        meaning="stops the connection when a port cannot be forwarded, instead of only warning",
    ),
    SettingMeaning(
        name="ControlMaster",
        meaning="shares one login between terminals, so a password or 2FA code is typed once",
    ),
    SettingMeaning(
        name="ControlPath",
        meaning="the file terminals use to find the shared login",
    ),
    SettingMeaning(
        name="ControlPersist",
        meaning="how long the shared login stays open after the last terminal closes, in seconds",
    ),
    SettingMeaning(
        name="ServerAliveInterval",
        meaning="checks on the host after this many quiet seconds, so an idle session is not dropped",
    ),
    SettingMeaning(
        name="ServerAliveCountMax",
        meaning="gives up after this many checks in a row go unanswered",
    ),
    SettingMeaning(
        name="ConnectTimeout",
        meaning="gives up connecting after this many seconds",
    ),
    SettingMeaning(
        name="HashKnownHosts",
        meaning="stores the names of hosts you trust in scrambled form",
    ),
    SettingMeaning(
        name="StrictHostKeyChecking",
        meaning="what to do about a host whose key is not known yet",
    ),
    SettingMeaning(
        name="UserKnownHostsFile",
        meaning="where the keys of hosts you trust are stored",
    ),
    SettingMeaning(
        name="ForwardX11",
        meaning="shows windows of programs on the host on this computer",
    ),
    SettingMeaning(
        name="ForwardX11Trusted",
        meaning="gives those windows full access to this display",
    ),
    SettingMeaning(
        name="Compression",
        meaning="compresses traffic, which helps on slow connections",
    ),
    SettingMeaning(
        name="RequestTTY",
        meaning="whether to ask the host for an interactive terminal",
    ),
    SettingMeaning(
        name="RemoteCommand",
        meaning="runs this command on the host after logging in",
    ),
    SettingMeaning(
        name="SendEnv",
        meaning="passes these environment variables to the host",
    ),
    SettingMeaning(
        name="SetEnv",
        meaning="sets these environment variables on the host",
    ),
]
_SETTING_MEANINGS_BY_KEYWORD = {
    _setting_meaning.name.lower(): _setting_meaning
    for _setting_meaning in _SETTING_MEANINGS
}


def get_setting_meaning(
    *,
    keyword: str,
) -> SettingMeaning:
    """Return what a setting does in plain words; a setting without an entry points to the manual."""
    if keyword in _SETTING_MEANINGS_BY_KEYWORD:
        return _SETTING_MEANINGS_BY_KEYWORD[keyword]
    else:
        return SettingMeaning(
            name=keyword,
            meaning="not described here; see `man ssh_config`",
        )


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
    ssh_config.ensure_valid_alias(alias=alias)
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


## } MODULE
