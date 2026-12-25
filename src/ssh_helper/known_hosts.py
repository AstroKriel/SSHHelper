## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

## personal
from huginn import manage_shell

## local
from ssh_helper import (
    host_settings,
    private_files,
    ssh_keys,
)

##
## === KNOWN HOSTS
## `ssh` keeps the keys of the hosts it trusts in ~/.ssh/known_hosts. A host can have one of each type, its name can be
## scrambled, and one line can cover several hosts, so `ssh-keygen` is asked which lines are about a host.
##

_FOUND_LINE_PATTERN = re.compile(r"# Host .+ found: line (?P<line_number>\d+)\s*(?P<marker>\w*)\s*")

##
## === DATA TYPES
##


@dataclass(frozen=True)
class KnownHostKey:
    """
    One line of a known_hosts file that is about a host.

    Fields
    ---
    - `line_index`:
        Where the line is in its file, from 0.

    - `names_text`:
        The hosts the line covers, as written: names with commas between them, or one scrambled name.
    """

    file_path: Path
    line_index: int
    names_text: str
    key_type: str
    key_blob_text: str
    is_revoked: bool

    def get_other_names(
        self,
        known_name: str,
    ) -> list[str] | None:
        """Return the names left without `known_name`; `None` when only a pattern such as `*.org` covers it."""
        if self.names_text.startswith("|"):
            return []
        names = self.names_text.split(",")
        other_names = [_name for _name in names if _name.lower() != known_name]
        if len(other_names) == len(names):
            return None
        return other_names


##
## === READING
##


def get_known_hosts_path() -> Path:
    return ssh_keys.SSH_DIR / "known_hosts"


def get_known_name(
    settings: host_settings.HostSettings,
) -> str:
    """Return the name `ssh` looks the host up by, which has the port in it unless that is the usual one."""
    if settings.host_key_alias is not None:
        return settings.host_key_alias.lower()
    if settings.port == host_settings.DEFAULT_PORT:
        return settings.hostname.lower()
    return f"[{settings.hostname.lower()}]:{settings.port}"


def get_file_paths(
    settings: host_settings.HostSettings,
) -> list[Path]:
    """Return the files with the keys of this host; empty when the SSH config tells `ssh` to keep none."""
    file_texts = settings.changed_values.get("userknownhostsfile")
    if file_texts is None:
        return [get_known_hosts_path()]
    return [
        Path(_file_text).expanduser() for _file_text in " ".join(file_texts).split()
        if _file_text not in ("none", "/dev/null")
    ]


def _find_keys_in_file(
    *,
    known_name: str,
    file_path: Path,
) -> list[KnownHostKey]:
    if not file_path.is_file():
        return []
    cmd_find_host = [
        "ssh-keygen",
        "-F",
        known_name,
        "-f",
        str(file_path),
    ]
    find_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_find_host,
        raise_error=False,
    )
    file_lines = file_path.read_text().split("\n")
    known_host_keys: list[KnownHostKey] = []
    for output_line in find_output.splitlines():
        found_match = _FOUND_LINE_PATTERN.fullmatch(output_line)
        ## a certificate authority vouches for hosts, and is not the key of one
        if (found_match is None) or (found_match["marker"] == "CA"):
            continue
        line_index = int(found_match["line_number"]) - 1
        key_fields = file_lines[line_index].split()
        is_revoked = key_fields[0].startswith("@")
        if is_revoked:
            key_fields = key_fields[1:]
        known_host_keys.append(
            KnownHostKey(
                file_path=file_path,
                line_index=line_index,
                names_text=key_fields[0],
                key_type=key_fields[1],
                key_blob_text=key_fields[2],
                is_revoked=is_revoked,
            ),
        )
    return known_host_keys


def find_known_host_keys(
    settings: host_settings.HostSettings,
) -> list[KnownHostKey]:
    """Return every key recorded for the host, revoked ones included."""
    known_name = get_known_name(settings)
    return [
        _known_host_key for _file_path in get_file_paths(settings) for _known_host_key in _find_keys_in_file(
            known_name=known_name,
            file_path=_file_path,
        )
    ]


def check_host_is_trusted(
    settings: host_settings.HostSettings,
) -> bool:
    """Whether a key is recorded for the host; only connecting can tell whether the host still has that key."""
    known_host_keys = find_known_host_keys(settings)
    return any(not _known_host_key.is_revoked for _known_host_key in known_host_keys)


##
## === WRITING
##


def add_key(
    *,
    file_path: Path,
    host_key_line: str,
) -> None:
    private_files.ensure_private_dir_exists(file_path.parent)
    if file_path.is_file():
        file_text = file_path.read_text()
    else:
        file_text = ""
    if (file_text != "") and (not file_text.endswith("\n")):
        file_text += "\n"
    manage_shell.run_fn(
        fn=private_files.write_private_file,
        fn_kwargs={
            ## a link stays a link
            "file_path": file_path.resolve(),
            "file_text": f"{file_text}{host_key_line}\n",
        },
        purpose=f"add the host key to {file_path}",
        items={"line": host_key_line},
    )


def replace_keys(
    *,
    known_name: str,
    old_keys: Sequence[KnownHostKey],
    file_path: Path,
    host_key_line: str,
) -> list[Path]:
    """
    Take the host out of the line of each old key, add the new line to `file_path`, and return the backups.

    Other hosts on the same line keep the key. Every old key must name the host itself, rather than by a pattern.
    """
    backup_paths: list[Path] = []
    for changed_path in dict.fromkeys([*[_old_key.file_path for _old_key in old_keys], file_path]):
        if changed_path.is_file():
            backup_paths.append(
                private_files.back_up_file(
                    file_path=changed_path,
                    change_name="replace",
                ),
            )
            file_lines = changed_path.read_text().rstrip("\n").split("\n")
        else:
            private_files.ensure_private_dir_exists(changed_path.parent)
            file_lines = []
        ## from the last line up, so the earlier line numbers stay right
        file_old_keys = [_old_key for _old_key in old_keys if _old_key.file_path == changed_path]
        for old_key in sorted(
            file_old_keys,
            key=lambda _old_key: _old_key.line_index,
            reverse=True,
        ):
            other_names = old_key.get_other_names(known_name)
            if other_names is None:
                raise ValueError(f"line {old_key.line_index + 1} of {changed_path} does not name `{known_name}`.")
            if len(other_names) == 0:
                del file_lines[old_key.line_index]
            else:
                file_lines[old_key.line_index] = file_lines[old_key.line_index].replace(
                    old_key.names_text,
                    ",".join(other_names),
                    1,
                )
        if changed_path == file_path:
            file_lines.append(host_key_line)
        manage_shell.run_fn(
            fn=private_files.write_private_file,
            fn_kwargs={
                "file_path": changed_path.resolve(),
                "file_text": "".join(f"{_file_line}\n" for _file_line in file_lines),
            },
            purpose=f"update the keys of `{known_name}` in {changed_path}",
        )
    return backup_paths


## } MODULE
