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

##
## === ASKING BEFORE A CHANGE
##


def check_change_is_confirmed(
    question_text: str,
) -> bool:
    """Ask whether to make the change that was just shown."""
    ## a dry run never asks: the changes are shown and skipped either way
    if manage_cli.get_built_in_params().dry_run:
        return True
    return manage_log.ask(
        question_text,
        input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
    )


## } MODULE
