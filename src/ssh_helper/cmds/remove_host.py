## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_log

## local
from ssh_helper import host_removal, ssh_config
from ssh_helper.cmds import confirmation

##
## === REPORTING
##


def _show_preview(
    removal_plan: host_removal.RemovalPlan,
) -> None:
    for removed_host in removal_plan.removed_hosts:
        manage_log.log_return(f"remove {removed_host.alias}")
        manage_log.log_return(f"    from {removed_host.host_path}")
        manage_log.log_return(f"    to   {removed_host.archive_path}")
        for line in removed_host.host_text.splitlines():
            manage_log.log_return(f"        {line}")


def _report_unused_keys(
    removal_plan: host_removal.RemovalPlan,
) -> None:
    for key_path in removal_plan.unused_key_paths:
        manage_log.log_note(
            f"no other host in the SSH config uses the key {key_path}; it is kept, so delete it yourself if nothing "
            "else needs it",
        )


##
## === COMMAND
##


def remove_host(
    *,
    aliases: list[str],
    reason: str,
) -> None:
    """Move the files of these hosts to ~/.ssh/archived/, after a preview and a yes; refuse if another host needs one."""
    aliases_text = ", ".join(f"`{_alias}`" for _alias in dict.fromkeys(aliases))
    manage_log.log_task(f"checking what else in the SSH config needs {aliases_text}")
    try:
        removal_plan = host_removal.make_removal_plan(
            aliases=aliases,
            reason=reason,
        )
        _show_preview(removal_plan)
        _report_unused_keys(removal_plan)
        removal_is_confirmed = confirmation.check_change_is_confirmed(f"remove {aliases_text}?")
        if not removal_is_confirmed:
            manage_log.log_outcome(
                "removed nothing",
                status=manage_log.OutcomeStatus.SKIPPED,
            )
            return
        host_removal.apply_removal_plan(removal_plan)
    except (ValueError, FileExistsError, FileNotFoundError) as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"removed {aliases_text}",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={"old settings": ssh_config.get_archive_dir()},
    )


## } MODULE
