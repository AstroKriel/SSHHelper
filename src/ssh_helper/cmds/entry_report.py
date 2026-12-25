## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from collections.abc import Sequence

## personal
from huginn import manage_log

##
## === REPORTING ENTRIES
##


def report_entry(
    *,
    entry_name: str,
    items: Sequence[tuple[str, str]],
) -> None:
    """Return a key or a host with what is known about it, one item per line; item names can repeat."""
    manage_log.log_return(entry_name)
    for item_name, item_text in items:
        manage_log.log_return(f"    {item_name:<8} {item_text}")


## } MODULE
