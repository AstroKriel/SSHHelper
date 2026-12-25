## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_log

## local
from ssh_helper import key_inventory

##
## === REPORTING KEYS
##


def _report_key(
    key_entry: key_inventory.KeyEntry,
) -> None:
    key_comment = key_entry.key_comment
    items: dict[str, object] = {}
    if key_comment is not None:
        items["for"] = key_comment.purpose
        items["made on"] = f"{key_comment.device}, {key_comment.created}"
    elif key_entry.comment_text != "":
        items["comment"] = key_entry.comment_text
    if len(key_entry.aliases) > 0:
        items["used by"] = ", ".join(key_entry.aliases)
    else:
        items["used by"] = "no host in the SSH config"
    if not key_entry.has_private_key:
        items["problem"] = "the private key is missing, so it cannot be used to log in"
    elif not key_entry.has_public_key:
        items["problem"] = "the public key is missing, so what it is for is unknown"
    manage_log.log_return(key_entry.private_key_path.name)
    for item_name, item_value in items.items():
        manage_log.log_return(f"    {item_name:<8} {item_value}")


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
