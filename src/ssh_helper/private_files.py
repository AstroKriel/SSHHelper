## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from datetime import datetime
from pathlib import Path

## personal
from huginn import manage_shell

##
## === PRIVATE FILES
## what is written under ~/.ssh is only for its owner, and `ssh` refuses some files that others can change.
##


def write_private_file(
    *,
    file_path: Path,
    file_text: str,
) -> None:
    ## replaced in one step, so an interruption never leaves half a file behind
    unfinished_path = file_path.with_name(f"{file_path.name}.unfinished")
    unfinished_path.touch(mode=0o600)
    unfinished_path.write_text(file_text)
    unfinished_path.replace(file_path)


def ensure_private_dir_exists(
    directory: Path,
) -> None:
    if not directory.is_dir():
        manage_shell.run_fn(
            fn=directory.mkdir,
            fn_kwargs={"mode": 0o700},
            purpose=f"create {directory} with access for its owner only",
        )


def back_up_file(
    *,
    file_path: Path,
    change_name: str,
) -> Path:
    """Keep a copy beside the file, named after the change that is about to be made, and return its path."""
    backup_path = file_path.with_name(f"{file_path.name}.before-{change_name}-{datetime.now():%Y-%m-%d-%H%M%S}")
    manage_shell.run_fn(
        fn=write_private_file,
        fn_kwargs={
            "file_path": backup_path,
            "file_text": file_path.read_text(),
        },
        purpose=f"keep a copy of {file_path} as {backup_path}",
    )
    return backup_path


## } MODULE
