## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from collections.abc import Mapping

## personal
from huginn import manage_log

## local
from ssh_helper import (
    host_inventory,
    host_settings,
    ssh_config,
)
from ssh_helper.host_config import (
    config_blocks,
    host_options,
    login_methods,
    setting_meanings,
)

##
## === EXPLAINING SETTINGS
##


def _explain_host_file(
    ssh_host: config_blocks.SSHHost,
) -> None:
    if ssh_host.purpose is not None:
        manage_log.log_return(f"    purpose: {ssh_host.purpose}")
    for note in ssh_host.notes:
        manage_log.log_return(f"    note: {note}")
    stated_settings: list[login_methods.LoginMethod | host_options.HostOption] = list(ssh_host.options)
    if ssh_host.login is not None:
        stated_settings.insert(0, ssh_host.login)
    for config_setting in stated_settings:
        manage_log.log_return(f"    {config_setting.explanation}")
        for config_line in config_setting.config_lines:
            manage_log.log_return(f"        {config_line.text}")


def _explain_other_settings(
    changed_values: Mapping[str, list[str]],
) -> None:
    for keyword, values in changed_values.items():
        setting_meaning = setting_meanings.get_setting_meaning(keyword=keyword)
        manage_log.log_return(f"    {setting_meaning.meaning}")
        for value in values:
            manage_log.log_return(f"        {setting_meaning.name} {value}")


##
## === COMMAND
##


def explain(
    *,
    alias: str,
) -> None:
    """Say in plain words what the SSH config does for a host; connect to nothing."""
    manage_log.log_task(f"asking ssh what it would do for `{alias}`")
    try:
        host_entry = host_inventory.collect_host_entry(alias)
        settings = host_entry.settings
        ssh_host = host_entry.ssh_host
        if ssh_host is None:
            other_values = settings.changed_values
        else:
            other_values = host_settings.query_values_from_elsewhere(
                settings=settings,
                host_path=ssh_config.get_host_path(alias),
            )
    except (ValueError, FileNotFoundError) as error:
        manage_log.exit_with_error(str(error))
    if host_entry.unread_reason is not None:
        manage_log.log_note(host_entry.unread_reason)
    known_aliases = ssh_config.get_aliases()
    if alias not in known_aliases:
        manage_log.log_outcome(
            f"the SSH config does not name `{alias}`, so only general settings apply",
            status=manage_log.OutcomeStatus.WARNING,
            items={"known hosts": ", ".join(known_aliases)},
        )
    manage_log.log_return(f"ssh {alias} connects to {settings.hostname} as {settings.user}")
    manage_log.log_return(f"    trusted: {host_entry.trust_text}")
    for problem in host_entry.problems:
        manage_log.log_return(f"    problem: {problem}")
    if ssh_host is not None:
        _explain_host_file(ssh_host)
    if (ssh_host is not None) and (len(other_values) > 0):
        manage_log.log_return("from elsewhere in the SSH config:")
    _explain_other_settings(other_values)
    if settings.allows_keys and ("identityfile" not in settings.changed_values):
        manage_log.log_return("    no key is named, so ssh tries its default keys, then a password")


## } MODULE
