## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_cli, manage_log

## local
from ssh_helper import (
    host_inventory,
    ssh_config,
    ssh_keys,
)
from ssh_helper.host_config import (
    config_blocks,
    host_options,
    login_methods,
)

##
## === DESCRIBING THE HOST
##


def _make_host(
    *,
    alias: str,
    hostname: str | None,
    user: str,
    key: str | None,
    jump: str | None,
    purpose: str | None,
    notes: list[str] | None,
) -> config_blocks.SSHHost:
    if key is None:
        login = None
    else:
        login = login_methods.KeyLogin(ssh_key=ssh_keys.SSHKey(key_name=key))
    options: list[host_options.HostOption] = []
    if jump is not None:
        options.append(host_options.Jump(via=jump))
    if notes is None:
        given_notes = []
    else:
        given_notes = notes
    return config_blocks.SSHHost(
        alias=alias,
        hostname=hostname,
        user=user,
        login=login,
        options=tuple(options),
        purpose=purpose,
        notes=tuple(given_notes),
    )


##
## === CHECKING AND REPORTING
##


def _report_problems(
    alias: str,
) -> None:
    for problem in host_inventory.collect_host_entry(alias).problems:
        manage_log.log_outcome(
            f"`{alias}` was added, but {problem}",
            status=manage_log.OutcomeStatus.WARNING,
        )


def _report_next_steps(
    ssh_host: config_blocks.SSHHost,
) -> None:
    next_steps: dict[str, object] = {}
    key_login = ssh_host.ssh_key_login
    if key_login is None:
        manage_log.log_note("no key was given, so ssh tries your default keys, then a password")
    else:
        public_key_path = key_login.ssh_key.public_key_path
        next_steps["give the host your public key"] = f"ssh-copy-id -i {public_key_path} {ssh_host.alias}"
    next_steps["connect"] = f"ssh {ssh_host.alias}"
    next_steps["see what each setting does"] = f"ssh_helper explain {ssh_host.alias}"
    manage_log.log_note(
        "next steps",
        items=next_steps,
    )


##
## === COMMAND
##


def add_host(
    *,
    alias: str,
    hostname: str | None,
    user: str,
    key: str | None,
    jump: str | None,
    purpose: str | None,
    notes: list[str] | None,
) -> None:
    """Write ~/.ssh/config.d/<alias>.conf, so `ssh <alias>` connects to the host; refuse if the alias exists."""
    manage_log.log_task(f"adding the host `{alias}`")
    try:
        ssh_host = _make_host(
            alias=alias,
            hostname=hostname,
            user=user,
            key=key,
            jump=jump,
            purpose=purpose,
            notes=notes,
        )
        ssh_config.add_host(ssh_host)
        if not manage_cli.get_built_in_params().dry_run:
            _report_problems(alias)
    except (ValueError, FileExistsError, FileNotFoundError) as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"added `{alias}`",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={"host file": ssh_config.get_host_path(alias)},
    )
    _report_next_steps(ssh_host)


## } MODULE
