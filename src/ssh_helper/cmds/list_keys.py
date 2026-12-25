## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_log

## local
from ssh_helper import key_inventory
from ssh_helper.cmds import entry_report

##
## === REPORTING KEYS
##


def _report_key(
    key_entry: key_inventory.KeyEntry,
) -> None:
    key_comment = key_entry.key_comment
    items: list[tuple[str, str]] = []
    if key_comment is not None:
        items.append(("for", key_comment.purpose))
        items.append(("made on", f"{key_comment.device}, {key_comment.created}"))
    elif key_entry.comment_text != "":
        items.append(("comment", key_entry.comment_text))
    if len(key_entry.aliases) > 0:
        items.append(("used by", ", ".join(key_entry.aliases)))
    else:
        items.append(("used by", "no host in the SSH config"))
    if key_entry.problem is not None:
        items.append(("problem", key_entry.problem))
    entry_report.report_entry(
        entry_name=key_entry.private_key_path.name,
        items=items,
    )


##
## === COMMAND
##


def list_keys() -> None:
    """List every SSH key, what it is for, and which hosts use it."""
    manage_log.log_task("reading the keys, and asking ssh which key each host uses")
    try:
        key_entries = key_inventory.collect_key_entries()
    except ValueError as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"found {len(key_entries)} key(s)",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    for key_entry in key_entries:
        _report_key(key_entry)


## } MODULE
