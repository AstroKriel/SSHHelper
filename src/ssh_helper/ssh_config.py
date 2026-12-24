## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import fnmatch
import glob
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

## personal
from huginn import manage_log, manage_shell

## local
from ssh_helper import ssh_keys

##
## === SSH CONFIG
## every host has a file of its own, ~/.ssh/config.d/<alias>.conf, so one host can change without touching the rest.
## ~/.ssh/config reads them through a single `Include` line, and is otherwise left as the user wrote it.
##

_ALIAS_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
_HOSTNAME_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._:-]*")
_USER_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@-]*")
_CONFIG_LINE_PATTERN = re.compile(r"(?P<keyword>[A-Za-z0-9]+)(?:\s*=\s*|\s+)(?P<value>.*)")
_MAX_INCLUDE_DEPTH = 16  # the limit `ssh` itself uses

##
## === DATA TYPES
##


@dataclass(frozen=True)
class SSHHost:
    """
    One host entry of the SSH config.

    Fields
    ---
    - `ssh_key`:
        Key to log in with; `None` leaves the login to a password or the default keys.

    - `jump_alias`:
        Host to connect through first; `None` connects directly.
    """

    alias: str
    hostname: str
    user: str
    ssh_key: ssh_keys.SSHKey | None = None
    jump_alias: str | None = None

    def __post_init__(
        self,
    ) -> None:
        ensure_valid_alias(alias=self.alias)
        if _HOSTNAME_PATTERN.fullmatch(self.hostname) is None:
            raise ValueError(f"`hostname` must be a host name or an address; got `{self.hostname}`.")
        if _USER_PATTERN.fullmatch(self.user) is None:
            raise ValueError(f"`user` must be a username; got `{self.user}`.")
        if self.ssh_key is not None:
            ssh_keys.ensure_valid_key_name(key_name=self.ssh_key.key_name)
        if self.jump_alias is not None:
            ensure_valid_alias(alias=self.jump_alias)

    @property
    def config_path(
        self,
    ) -> Path:
        return get_config_dir() / f"{self.alias}.conf"

    @property
    def config_text(
        self,
    ) -> str:
        config_lines = [
            f"Host {self.alias}",
            f"    HostName {self.hostname}",
            f"    User {self.user}",
        ]
        if self.ssh_key is not None:
            config_lines.append(f"    IdentityFile {get_portable_path_text(self.ssh_key.private_key_path)}")
            config_lines.append("    IdentitiesOnly yes")
        if self.jump_alias is not None:
            config_lines.append(f"    ProxyJump {self.jump_alias}")
        return "\n".join(config_lines) + "\n"


@dataclass(frozen=True)
class _ConfigLine:
    keyword: str
    values: list[str]


##
## === PATHS
##


def get_config_path() -> Path:
    return ssh_keys.SSH_DIR / "config"


def get_config_dir() -> Path:
    return ssh_keys.SSH_DIR / "config.d"


def get_portable_path_text(
    path: Path,
) -> str:
    """Write a path under the home folder from `~`, so the same config works for any username."""
    if path.is_relative_to(Path.home()):
        return f"~/{path.relative_to(Path.home())}"
    else:
        return str(path)


##
## === READING THE CONFIG
##


def ensure_valid_alias(
    *,
    alias: str,
) -> None:
    if _ALIAS_PATTERN.fullmatch(alias) is None:
        raise ValueError(
            "a host alias must hold only letters, digits, `.`, `-`, and `_`, and start with a letter, digit, or "
            f"`_`; got `{alias}`.",
        )


def _parse_config_line(
    line: str,
) -> _ConfigLine | None:
    line_match = _CONFIG_LINE_PATTERN.fullmatch(line.strip())
    if line_match is None:
        return None
    value_text = line_match["value"]
    try:
        values = shlex.split(
            value_text,
            comments=True,
        )
    except ValueError:
        values = value_text.split()
    return _ConfigLine(
        keyword=line_match["keyword"].lower(),
        values=values,
    )


def _read_config_lines(
    config_path: Path,
) -> list[_ConfigLine]:
    parsed_lines = [_parse_config_line(_line) for _line in config_path.read_text().splitlines()]
    return [_parsed_line for _parsed_line in parsed_lines if _parsed_line is not None]


def _resolve_include_pattern(
    include_pattern: str,
) -> str:
    ## `ssh` reads a relative `Include` from ~/.ssh
    return str(ssh_keys.SSH_DIR / Path(include_pattern).expanduser())


def _iterate_host_patterns(
    *,
    config_path: Path,
    include_depth: int,
) -> Iterator[str]:
    if (include_depth > _MAX_INCLUDE_DEPTH) or (not config_path.is_file()):
        return
    for config_line in _read_config_lines(config_path):
        if config_line.keyword == "host":
            yield from config_line.values
        elif config_line.keyword == "include":
            for include_pattern in config_line.values:
                for included_path in sorted(glob.glob(_resolve_include_pattern(include_pattern))):
                    yield from _iterate_host_patterns(
                        config_path=Path(included_path),
                        include_depth=include_depth + 1,
                    )


def get_aliases() -> list[str]:
    """Return every host named in the SSH config and the files it includes; patterns such as `*` are left out."""
    host_patterns = _iterate_host_patterns(
        config_path=get_config_path(),
        include_depth=0,
    )
    aliases = [
        _host_pattern for _host_pattern in host_patterns if _ALIAS_PATTERN.fullmatch(_host_pattern) is not None
    ]
    return list(dict.fromkeys(aliases))


def _check_config_dir_is_included() -> bool:
    if not get_config_path().is_file():
        return False
    some_host_path = str(get_config_dir() / "some-host.conf")
    for config_line in _read_config_lines(get_config_path()):
        ## an `Include` after a `Host` or `Match` line only applies to that block
        if config_line.keyword in ("host", "match"):
            return False
        if config_line.keyword == "include":
            for include_pattern in config_line.values:
                if fnmatch.fnmatch(some_host_path, _resolve_include_pattern(include_pattern)):
                    return True
    return False


##
## === WRITING THE CONFIG
##


def _write_private_file(
    *,
    file_path: Path,
    file_text: str,
) -> None:
    ## replaced in one step, so an interruption never leaves half a config behind
    unfinished_path = file_path.with_name(f"{file_path.name}.unfinished")
    unfinished_path.touch(mode=0o600)
    unfinished_path.write_text(file_text)
    unfinished_path.replace(file_path)


def _append_to_file(
    *,
    file_path: Path,
    added_text: str,
) -> None:
    with file_path.open("a") as file:
        file.write(added_text)


def _ensure_config_dir_exists() -> None:
    for directory in (ssh_keys.SSH_DIR, get_config_dir()):
        if not directory.is_dir():
            manage_shell.run_fn(
                fn=directory.mkdir,
                fn_kwargs={"mode": 0o700},
                purpose=f"create {directory} with access for its owner only",
            )


def _ensure_config_can_include() -> None:
    if get_config_path().is_symlink() and (not _check_config_dir_is_included()):
        raise ValueError(
            f"{get_config_path()} is a link to {get_config_path().resolve()}, which does not read "
            f"{get_config_dir()}; add `{_get_include_line()}` at its top, then try again.",
        )


def _get_include_line() -> str:
    return f"Include {get_portable_path_text(get_config_dir())}/*.conf"


def _ensure_config_dir_is_included() -> None:
    if _check_config_dir_is_included():
        return
    config_path = get_config_path()
    if config_path.is_file():
        config_text = config_path.read_text()
        backup_path = config_path.with_name("config.before-ssh_helper")
        if not backup_path.exists():
            manage_shell.run_fn(
                fn=_write_private_file,
                fn_kwargs={
                    "file_path": backup_path,
                    "file_text": config_text,
                },
                purpose=f"keep a copy of {config_path} as {backup_path}",
            )
        new_config_text = f"{_get_include_line()}\n\n{config_text}"
    else:
        new_config_text = f"{_get_include_line()}\n"
    manage_shell.run_fn(
        fn=_write_private_file,
        fn_kwargs={
            "file_path": config_path,
            "file_text": new_config_text,
        },
        purpose=f"make {config_path} read every host file in {get_config_dir()}",
        items={"first line": _get_include_line()},
    )


def _record_host(
    ssh_host: SSHHost,
) -> None:
    """Add the host entry to the newest record of its key, so the record says where the key is used."""
    if ssh_host.ssh_key is None:
        return
    record_path = ssh_keys.find_newest_record_path(ssh_key=ssh_host.ssh_key)
    if record_path is None:
        manage_log.log_note(f"the key `{ssh_host.ssh_key.key_name}` has no record to add this host to")
    else:
        manage_shell.run_fn(
            fn=_append_to_file,
            fn_kwargs={
                "file_path": record_path,
                "added_text": f"\n## SSH config block\n{ssh_host.config_text}",
            },
            purpose=f"add this host to the record {record_path}",
        )


def add_host(
    ssh_host: SSHHost,
) -> None:
    """
    Write the host to a file of its own, and make the SSH config read it.

    Raises if the config already names the alias, or if the key or the jump host does not exist.
    """
    known_aliases = get_aliases()
    if (ssh_host.alias in known_aliases) or ssh_host.config_path.exists():
        raise FileExistsError(f"the host `{ssh_host.alias}` already exists.")
    if (ssh_host.ssh_key is not None) and (not ssh_host.ssh_key.private_key_path.is_file()):
        raise FileNotFoundError(
            f"key not found: `{ssh_host.ssh_key.key_name}`; searched for {ssh_host.ssh_key.private_key_path}.",
        )
    if (ssh_host.jump_alias is not None) and (ssh_host.jump_alias not in known_aliases):
        raise ValueError(
            f"jump host not found: `{ssh_host.jump_alias}`; add it first, so `{ssh_host.alias}` can go through it.",
        )
    _ensure_config_can_include()
    _ensure_config_dir_exists()
    manage_shell.run_fn(
        fn=_write_private_file,
        fn_kwargs={
            "file_path": ssh_host.config_path,
            "file_text": ssh_host.config_text,
        },
        purpose=f"write the host file {ssh_host.config_path}",
    )
    _ensure_config_dir_is_included()
    _record_host(ssh_host)


## } MODULE
