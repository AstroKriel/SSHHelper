## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_log

## local
from ssh_helper import (
    host_inventory,
    host_settings,
    ssh_config,
    ssh_keys,
)
from ssh_helper.cmds import entry_report

##
## === REPORTING HOSTS
##


def _describe_login(
    settings: host_settings.HostSettings,
) -> str:
    if not settings.allows_keys:
        return "typed, such as a password or a 2FA code"
    if len(settings.named_key_paths) == 0:
        return "your default keys, then a password"
    key_names: list[str] = []
    for key_path in settings.named_key_paths:
        ssh_key = ssh_keys.find_key_from_path_text(str(key_path))
        if ssh_key is None:
            key_names.append(str(key_path))
        else:
            key_names.append(ssh_key.key_name)
    return f"key {', '.join(key_names)}"


def _report_host(
    host_entry: host_inventory.HostEntry,
) -> None:
    settings = host_entry.settings
    ssh_host = host_entry.ssh_host
    items: list[tuple[str, str]] = []
    if (ssh_host is not None) and (ssh_host.purpose is not None):
        items.append(("for", ssh_host.purpose))
    items.append(("address", f"{settings.user}@{settings.hostname}"))
    items.append(("login", _describe_login(settings)))
    if len(settings.jump_names) > 0:
        items.append(("through", ", ".join(settings.jump_names)))
    items.append(("trusted", host_entry.trust_text))
    items.extend(("problem", _problem) for _problem in host_entry.problems)
    entry_report.report_entry(
        entry_name=settings.alias,
        items=items,
    )


##
## === COMMAND
##


def list_hosts() -> None:
    """List every host, what it is for, how to get in, and what is wrong with it; connect to nothing."""
    manage_log.log_task("asking ssh what it would do for each host")
    try:
        host_entries = host_inventory.collect_host_entries()
    except ValueError as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"found {len(host_entries)} host(s)",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    unread_paths = ssh_config.find_unread_host_paths()
    if len(unread_paths) > 0:
        manage_log.log_outcome(
            f"ssh does not read the files in {ssh_config.get_config_dir()}, so their hosts are not listed",
            status=manage_log.OutcomeStatus.WARNING,
            items={"add at the top of the SSH config": ssh_config.get_include_line()},
        )
    for host_entry in host_entries:
        _report_host(host_entry)


## } MODULE
