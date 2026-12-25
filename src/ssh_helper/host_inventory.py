## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from dataclasses import dataclass

## local
from ssh_helper import (
    host_settings,
    known_hosts,
    ssh_config,
    ssh_keys,
)
from ssh_helper.host_config import config_blocks

##
## === HOST INVENTORY
## what `ssh` does for a host, what its own file says, and what is wrong with it. Every command that reports a problem
## with a host in the SSH config takes it from here.
##

##
## === DATA TYPES
##


@dataclass(frozen=True)
class HostEntry:
    """
    One host of the SSH config.

    Fields
    ---
    - `ssh_host`:
        The host as its own file describes it; `None` when it has no file, or when the file holds more than the host.

    - `unread_reason`:
        Why there is a file but no `ssh_host`; `ssh` itself can still read it.

    - `is_trusted`:
        Whether `ssh` has a key recorded for the host, so it can tell that it reached the same one as before.

    - `problems`:
        What would stop the host from working as written; one line each.
    """

    settings: host_settings.HostSettings
    ssh_host: config_blocks.SSHHost | None
    unread_reason: str | None
    is_trusted: bool
    problems: tuple[str, ...]

    @property
    def trust_text(
        self,
    ) -> str:
        if self.is_trusted:
            return "yes"
        else:
            return "not yet; ssh shows its fingerprint and asks when you first connect"


##
## === FINDING PROBLEMS
##


def _find_override_problem(
    *,
    settings: host_settings.HostSettings,
    ssh_host: config_blocks.SSHHost,
) -> str | None:
    """Return a problem when an earlier line of the SSH config wins over the file, since ssh keeps the first value."""
    hostname_is_overridden = (ssh_host.hostname is not None) and (settings.hostname != ssh_host.hostname.lower())
    user_is_overridden = (ssh_host.user is not None) and (settings.user != ssh_host.user)
    if hostname_is_overridden or user_is_overridden:
        return (
            f"an earlier line in {ssh_config.get_config_path()} overrides its file, so ssh connects to "
            f"{settings.user}@{settings.hostname}"
        )
    return None


def _find_problems(
    *,
    settings: host_settings.HostSettings,
    ssh_host: config_blocks.SSHHost | None,
) -> tuple[str, ...]:
    possible_problems = [
        *[ssh_keys.find_key_problem(_key_path) for _key_path in settings.named_key_paths],
        *[ssh_config.find_jump_problem(_jump_name) for _jump_name in settings.jump_names],
    ]
    if ssh_host is not None:
        possible_problems.append(
            _find_override_problem(
                settings=settings,
                ssh_host=ssh_host,
            ),
        )
    return tuple(_problem for _problem in possible_problems if _problem is not None)


##
## === COLLECTING HOSTS
##


def _make_host_entry(
    settings: host_settings.HostSettings,
) -> HostEntry:
    ssh_host = None
    unread_reason = None
    try:
        ssh_host = ssh_config.read_host(alias=settings.alias)
    except ValueError as error:
        unread_reason = str(error)
    return HostEntry(
        settings=settings,
        ssh_host=ssh_host,
        unread_reason=unread_reason,
        is_trusted=known_hosts.check_host_is_trusted(settings),
        problems=_find_problems(
            settings=settings,
            ssh_host=ssh_host,
        ),
    )


def collect_host_entry(
    alias: str,
) -> HostEntry:
    return _make_host_entry(host_settings.query_host_settings(alias=alias))


def collect_host_entries() -> list[HostEntry]:
    """Return every host the SSH config names, in the order `ssh` reads them."""
    return [_make_host_entry(_settings) for _settings in host_settings.query_settings_of_every_host()]


## } MODULE
