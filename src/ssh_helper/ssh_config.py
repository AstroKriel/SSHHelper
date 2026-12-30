## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import fnmatch
import glob
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

## personal
from huginn import manage_log, manage_shell

## local
from ssh_helper import private_files, ssh_keys
from ssh_helper.host_config import (
    config_blocks,
    config_settings,
    host_aliases,
    host_options,
)

##
## === SSH CONFIG
## every host has a file of its own, ~/.ssh/config.d/<alias>.conf, so one host can change without touching the rest.
## ~/.ssh/config reads them through a single `Include` line, and is otherwise left as the user wrote it.
##

_MAX_INCLUDE_DEPTH = 16  # the limit `ssh` itself uses

##
## === DATA TYPES
##


@dataclass(frozen=True)
class LocatedLine:
    """
    One setting of the SSH config, and where it is.

    Fields
    ---
    - `header_line`:
        The `Host` or `Match` line it is under; `None` when it applies to every host.
    """

    config_line: config_settings.ConfigLine
    header_line: config_settings.ConfigLine | None
    config_path: Path

    @property
    def covers_unnamed_hosts(
        self,
    ) -> bool:
        """Whether it can apply to a host that the SSH config does not name, such as through a pattern."""
        if (self.header_line is None) or (self.header_line.lowercase_keyword == "match"):
            return True
        return not all(host_aliases.check_alias_is_valid(_pattern) for _pattern in self.header_line.values)


##
## === PATHS
##


def get_config_path() -> Path:
    return ssh_keys.SSH_DIR / "config"


def get_config_dir() -> Path:
    return ssh_keys.SSH_DIR / "config.d"


def get_archive_dir() -> Path:
    """Return the folder for the files of removed hosts, which `ssh` does not read."""
    return ssh_keys.SSH_DIR / "archived"


def get_host_path(
    alias: str,
) -> Path:
    host_aliases.ensure_valid_alias(alias=alias)
    return get_config_dir() / f"{alias}.conf"


##
## === READING THE CONFIG
##


def read_config_text() -> str:
    """Return ~/.ssh/config as written, without the files it includes."""
    config_path = get_config_path()
    if not config_path.is_file():
        raise FileNotFoundError(f"SSH config not found; searched for {config_path}.")
    return config_path.read_text()


def _read_config_lines(
    config_path: Path,
) -> list[config_settings.ConfigLine]:
    parsed_lines = [config_settings.parse_config_line(_line) for _line in config_path.read_text().splitlines()]
    return [_parsed_line for _parsed_line in parsed_lines if _parsed_line is not None]


def _resolve_include_pattern(
    include_pattern: str,
) -> str:
    ## `ssh` reads a relative `Include` from ~/.ssh
    return str(ssh_keys.SSH_DIR / Path(include_pattern).expanduser())


def _iterate_located_lines(
    *,
    config_path: Path,
    include_depth: int,
    header_line: config_settings.ConfigLine | None = None,
) -> Iterator[LocatedLine]:
    if (include_depth > _MAX_INCLUDE_DEPTH) or (not config_path.is_file()):
        return
    for config_line in _read_config_lines(config_path):
        if config_line.lowercase_keyword in ("host", "match"):
            header_line = config_line
        yield LocatedLine(
            config_line=config_line,
            header_line=header_line,
            config_path=config_path,
        )
        if config_line.lowercase_keyword == "include":
            for include_pattern in config_line.values:
                for included_path in sorted(glob.glob(_resolve_include_pattern(include_pattern))):
                    ## a file included inside a block only applies to that block
                    yield from _iterate_located_lines(
                        config_path=Path(included_path),
                        include_depth=include_depth + 1,
                        header_line=header_line,
                    )


def read_located_lines() -> list[LocatedLine]:
    """Return every setting in the SSH config and the files it includes, in the order `ssh` reads them."""
    return list(
        _iterate_located_lines(
            config_path=get_config_path(),
            include_depth=0,
        ),
    )


def _get_host_patterns() -> list[str]:
    return [
        _host_pattern for _located_line in read_located_lines()
        if _located_line.config_line.lowercase_keyword == "host"
        for _host_pattern in _located_line.config_line.values
    ]


def find_paths_naming_host(
    alias: str,
) -> list[Path]:
    """Return every config file with a `Host` line that has this exact name on it."""
    config_paths = [
        _located_line.config_path for _located_line in read_located_lines()
        if (_located_line.config_line.lowercase_keyword == "host") and (alias in _located_line.config_line.values)
    ]
    return list(dict.fromkeys(config_paths))


def find_include_reading(
    file_path: Path,
) -> str | None:
    """Return the `Include` pattern that makes `ssh` read a file at this path, or `None`; it need not exist yet."""
    for located_line in read_located_lines():
        if located_line.config_line.lowercase_keyword == "include":
            for include_pattern in located_line.config_line.values:
                if file_path.match(_resolve_include_pattern(include_pattern)):
                    return include_pattern
    return None


def get_aliases() -> list[str]:
    """Return every host named in the SSH config and the files it includes; patterns such as `*` are left out."""
    aliases = [
        _host_pattern for _host_pattern in _get_host_patterns()
        if host_aliases.check_alias_is_valid(_host_pattern)
    ]
    return list(dict.fromkeys(aliases))


def find_jump_problem(
    jump_name: str,
) -> str | None:
    """Return why a connection cannot go through this host, or `None`; a full address needs no entry of its own."""
    if any(_character in jump_name for _character in ".:"):
        return None
    host_patterns = _get_host_patterns()
    ## a pattern such as `node*` covers the jump host too, but `*` says nothing about it
    is_named = any(
        fnmatch.fnmatchcase(jump_name, _host_pattern) for _host_pattern in host_patterns
        if _host_pattern.strip("*") != ""
    )
    if is_named:
        return None
    return f"the SSH config has no host named `{jump_name}` to connect through"


def find_unread_host_paths() -> list[Path]:
    """Return the host files that `ssh` does not read, because the SSH config does not include their folder."""
    if _check_config_dir_is_included():
        return []
    return sorted(get_config_dir().glob("*.conf"))


def read_host(
    *,
    alias: str,
) -> config_blocks.SSHHost | None:
    """
    Return the host its own file describes, or `None` when it has no file.

    Raises when the file holds anything other than that one host.
    """
    host_path = get_host_path(alias)
    if not host_path.is_file():
        return None
    try:
        config_block = config_blocks.parse_config_block(host_path.read_text())
    except ValueError as error:
        raise ValueError(f"cannot read {host_path} as one host: {error}") from error
    if (not isinstance(config_block, config_blocks.SSHHost)) or (config_block.alias != alias):
        raise ValueError(f"cannot read {host_path} as one host: it describes `{config_block.pattern}`.")
    return config_block


def _check_config_dir_is_included() -> bool:
    if not get_config_path().is_file():
        return False
    some_host_path = str(get_config_dir() / "some-host.conf")
    for config_line in _read_config_lines(get_config_path()):
        ## an `Include` after a `Host` or `Match` line only applies to that block
        if config_line.lowercase_keyword in ("host", "match"):
            return False
        if config_line.lowercase_keyword == "include":
            for include_pattern in config_line.values:
                if fnmatch.fnmatch(some_host_path, _resolve_include_pattern(include_pattern)):
                    return True
    return False


##
## === WRITING THE CONFIG
##


def _append_to_file(
    *,
    file_path: Path,
    added_text: str,
) -> None:
    with file_path.open("a") as file:
        file.write(added_text)


def _ensure_host_dirs_exist(
    ssh_hosts: Sequence[config_blocks.SSHHost],
) -> None:
    private_files.ensure_private_dir_exists(ssh_keys.SSH_DIR)
    private_files.ensure_private_dir_exists(get_config_dir())
    a_login_is_shared = any(
        isinstance(_option, host_options.SharedLogin) for _ssh_host in ssh_hosts for _option in _ssh_host.options
    )
    if a_login_is_shared:
        private_files.ensure_private_dir_exists(host_options.SharedLogin.get_sockets_dir())


def _write_host_file(
    ssh_host: config_blocks.SSHHost,
) -> None:
    host_path = get_host_path(ssh_host.alias)
    manage_shell.run_fn(
        fn=private_files.write_private_file,
        fn_kwargs={
            "file_path": host_path,
            "file_text": ssh_host.config_text,
        },
        purpose=f"write the host file {host_path}",
    )


def ensure_config_is_not_a_link() -> None:
    config_path = get_config_path()
    if config_path.is_symlink():
        raise ValueError(
            f"{config_path} is a link to {config_path.resolve()}, which may be shared with other machines; "
            "replace the link with a copy of the file, then try again.",
        )


def _ensure_config_can_include() -> None:
    if get_config_path().is_symlink() and (not _check_config_dir_is_included()):
        raise ValueError(
            f"{get_config_path()} is a link to {get_config_path().resolve()}, which does not read "
            f"{get_config_dir()}; add `{get_include_line()}` at its top, then try again.",
        )


def get_include_line() -> str:
    return f"Include {ssh_keys.get_portable_path_text(get_config_dir())}/*.conf"


def add_missing_include(
    config_text: str,
) -> str:
    """Return this text for the main config with the `Include` of the host files on top, unless it is there now."""
    if _check_config_dir_is_included():
        return config_text
    else:
        return f"{get_include_line()}\n\n{config_text}"


def _ensure_config_dir_is_included() -> None:
    if _check_config_dir_is_included():
        return
    config_path = get_config_path()
    if config_path.is_file():
        config_text = config_path.read_text()
        backup_path = config_path.with_name("config.before-ssh_helper")
        if not backup_path.exists():
            manage_shell.run_fn(
                fn=private_files.write_private_file,
                fn_kwargs={
                    "file_path": backup_path,
                    "file_text": config_text,
                },
                purpose=f"keep a copy of {config_path} as {backup_path}",
            )
        new_config_text = add_missing_include(config_text)
    else:
        new_config_text = f"{get_include_line()}\n"
    manage_shell.run_fn(
        fn=private_files.write_private_file,
        fn_kwargs={
            "file_path": config_path,
            "file_text": new_config_text,
        },
        purpose=f"make {config_path} read every host file in {get_config_dir()}",
        items={"first line": get_include_line()},
    )


def _record_host(
    ssh_host: config_blocks.SSHHost,
) -> None:
    """Add the host entry to the newest record of its key, so the record says where the key is used."""
    key_login = ssh_host.ssh_key_login
    if key_login is None:
        return
    record_path = ssh_keys.find_newest_record_path(ssh_key=key_login.ssh_key)
    if record_path is None:
        manage_log.log_note(f"the key `{key_login.ssh_key.key_name}` has no record to add this host to")
    else:
        manage_shell.run_fn(
            fn=_append_to_file,
            fn_kwargs={
                "file_path": record_path,
                "added_text": f"\n## SSH config block\n{ssh_host.config_text}",
            },
            purpose=f"add this host to the record {record_path}",
        )


def _ensure_host_can_be_added(
    ssh_host: config_blocks.SSHHost,
) -> None:
    known_aliases = get_aliases()
    if (ssh_host.alias in known_aliases) or get_host_path(ssh_host.alias).exists():
        raise FileExistsError(f"the host `{ssh_host.alias}` already exists.")
    key_login = ssh_host.ssh_key_login
    if key_login is not None:
        key_problem = ssh_keys.find_key_problem(key_login.ssh_key.private_key_path)
        if key_problem is not None:
            raise FileNotFoundError(f"{key_problem}.")
    jump = ssh_host.jump
    if jump is not None:
        jump_problem = find_jump_problem(jump.via)
        if jump_problem is not None:
            raise ValueError(f"{jump_problem}; add it first.")


def add_host(
    ssh_host: config_blocks.SSHHost,
) -> None:
    """
    Write the host to a file of its own, and make the SSH config read it.

    Raises if the config already names the alias, or if the key or the jump host does not exist.
    """
    _ensure_host_can_be_added(ssh_host)
    _ensure_config_can_include()
    _ensure_host_dirs_exist([ssh_host])
    _write_host_file(ssh_host)
    _ensure_config_dir_is_included()
    _record_host(ssh_host)


def move_hosts(
    *,
    ssh_hosts: Sequence[config_blocks.SSHHost],
    remaining_text: str,
) -> Path:
    """
    Write each host to a file of its own, make `remaining_text` the main config, and return the path of the backup.

    The main config changes last: until then every host is still in it, so an interruption breaks nothing.
    """
    config_path = get_config_path()
    ensure_config_is_not_a_link()
    backup_path = private_files.back_up_file(
        file_path=config_path,
        change_name="import",
    )
    _ensure_host_dirs_exist(ssh_hosts)
    for ssh_host in ssh_hosts:
        _write_host_file(ssh_host)
    manage_shell.run_fn(
        fn=private_files.write_private_file,
        fn_kwargs={
            "file_path": config_path,
            "file_text": add_missing_include(remaining_text),
        },
        purpose=f"take the hosts out of {config_path}, and read them from {get_config_dir()}",
    )
    return backup_path


## } MODULE
