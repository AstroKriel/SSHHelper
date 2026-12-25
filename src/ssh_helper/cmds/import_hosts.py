## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import (
    cmd_args,
    manage_cli,
    manage_log,
)

## local
from ssh_helper import host_import, ssh_config

##
## === PREVIEW
##


def _show_preview(
    import_plan: host_import.ImportPlan,
) -> None:
    for ssh_host in import_plan.ssh_hosts:
        manage_log.log_return(f"new file {ssh_config.get_host_path(ssh_host.alias)}")
        for line in ssh_host.config_text.splitlines():
            manage_log.log_return(f"    {line}")
    for kept_block in import_plan.kept_blocks:
        header_line = kept_block.section.header_line
        if header_line is not None:
            manage_log.log_return(f"stays in {ssh_config.get_config_path()}: {header_line.text}")
            manage_log.log_return(f"    {kept_block.reason}")


def _import_is_confirmed(
    *,
    num_hosts: int,
) -> bool:
    ## a dry run never asks: the changes are shown and skipped either way
    if manage_cli.get_built_in_params().dry_run:
        return True
    return manage_log.ask(
        f"move {num_hosts} host(s) out of {ssh_config.get_config_path()}?",
        input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
    )


##
## === COMMAND
##


def import_hosts() -> None:
    """Move the hosts written in ~/.ssh/config into files of their own, after a preview and a yes at the prompt."""
    manage_log.log_task(f"reading {ssh_config.get_config_path()}, and asking ssh what moving its hosts would do")
    try:
        import_plan = host_import.make_import_plan()
        _show_preview(import_plan)
        num_hosts = len(import_plan.ssh_hosts)
        if num_hosts == 0:
            manage_log.log_outcome(
                "there is no host to move",
                status=manage_log.OutcomeStatus.SKIPPED,
            )
            return
        manage_log.log_note("ssh would treat every host exactly as it does now")
        import_is_confirmed = _import_is_confirmed(num_hosts=num_hosts)
        if not import_is_confirmed:
            manage_log.log_outcome(
                "moved nothing",
                status=manage_log.OutcomeStatus.SKIPPED,
            )
            return
        backup_path = host_import.apply_import_plan(import_plan)
    except (ValueError, FileNotFoundError) as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"moved {num_hosts} host(s)",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={
            "host files": ssh_config.get_config_dir(),
            "config as it was": backup_path,
        },
    )


## } MODULE
