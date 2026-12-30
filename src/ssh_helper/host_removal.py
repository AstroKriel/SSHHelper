## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

## personal
from huginn import manage_shell

## local
from ssh_helper import (
    host_settings,
    key_inventory,
    private_files,
    ssh_config,
)
from ssh_helper.host_config import config_blocks

##
## === REMOVING HOSTS
## the file of a removed host moves to ~/.ssh/archived/, so its settings can still be looked up or put back.
## only a host with a file of its own can be removed; the main config is never edited.
##

##
## === DATA TYPES
##


@dataclass(frozen=True)
class RemovedHost:
    """
    One host to remove.

    Fields
    ---
    - `host_text`:
        Its file as written, edits by hand included.
    """

    alias: str
    host_path: Path
    host_text: str
    archive_path: Path


@dataclass(frozen=True)
class RemovalPlan:
    """
    What removing would do.

    Fields
    ---
    - `unused_key_paths`:
        Keys that no host in the SSH config would use any more; they are never deleted.
    """

    removed_hosts: tuple[RemovedHost, ...]
    reason: str
    removed_at: datetime
    unused_key_paths: tuple[Path, ...]


##
## === CHECKING THE HOSTS
##


def _ensure_host_is_known(
    alias: str,
) -> None:
    known_aliases = ssh_config.get_aliases()
    if (alias not in known_aliases) and (not ssh_config.get_host_path(alias).is_file()):
        raise ValueError(f"host not found: `{alias}`; the SSH config names {', '.join(known_aliases) or 'no host'}.")


def _ensure_host_has_only_its_own_file(
    alias: str,
) -> None:
    host_path = ssh_config.get_host_path(alias)
    for config_path in ssh_config.find_paths_naming_host(alias):
        if config_path.resolve() == ssh_config.get_config_path().resolve():
            raise ValueError(
                f"`{alias}` is written in {config_path} rather than in a file of its own; run "
                "`ssh_helper import-hosts` to move it, then try again. If it cannot move, take it out by hand.",
            )
        if config_path.resolve() != host_path.resolve():
            raise ValueError(
                f"`{alias}` is also named in {config_path}, which `ssh_helper` does not manage; take it out of that "
                "file by hand, then try again.",
            )
    ## raises when the file describes more than this one host, which would then be lost with it
    ssh_config.read_host(alias=alias)


##
## === FINDING WHAT STILL NEEDS THEM
##


def _find_gateways_used(
    *,
    keyword: str,
    value_text: str,
    aliases: Collection[str],
) -> list[str]:
    """Return which of these hosts a `ProxyJump` or a `ProxyCommand` connects through."""
    if keyword == "proxyjump":
        jump_names = host_settings.extract_jump_names(value_text)
        return [_alias for _alias in aliases if _alias in jump_names]
    elif keyword == "proxycommand":
        ## the command can be anything, such as `ssh -W %h:%p user@gateway`, so the name is looked for as a whole word
        return [
            _alias for _alias in aliases
            if re.search(rf"(?<![A-Za-z0-9._-]){re.escape(_alias)}(?![A-Za-z0-9._-])", value_text) is not None
        ]
    else:
        return []


def _find_dependents(
    aliases: Collection[str],
) -> list[str]:
    """Return a line for each other part of the SSH config that connects through one of these hosts."""
    dependents: list[str] = []
    for settings in host_settings.query_settings_of_every_host():
        if settings.alias in aliases:
            continue
        for keyword, values in settings.changed_values.items():
            for gateway in _find_gateways_used(
                keyword=keyword,
                value_text=",".join(values),
                aliases=aliases,
            ):
                dependents.append(f"`{settings.alias}` connects through `{gateway}`")
    ## `ssh` can only be asked about a host by name, so blocks for other hosts are read as written
    for located_line in ssh_config.read_located_lines():
        if not located_line.covers_unnamed_hosts:
            continue
        if located_line.header_line is None:
            block_text = "a setting for every host"
        else:
            block_text = f"the block `{located_line.header_line.text}`"
        for gateway in _find_gateways_used(
            keyword=located_line.config_line.lowercase_keyword,
            value_text=located_line.config_line.value_text,
            aliases=aliases,
        ):
            dependents.append(f"{block_text} in {located_line.config_path} connects through `{gateway}`")
    return list(dict.fromkeys(dependents))


def _ensure_nothing_connects_through(
    aliases: Collection[str],
) -> None:
    dependents = _find_dependents(aliases)
    if len(dependents) > 0:
        raise ValueError(
            f"{'; '.join(dependents)}. Remove what connects through it in the same command, or change how that "
            "connects first; nothing was removed.",
        )


##
## === MAKING AND APPLYING A PLAN
##


def _plan_host(
    *,
    alias: str,
    removed_at: datetime,
) -> RemovedHost:
    host_path = ssh_config.get_host_path(alias)
    archive_path = ssh_config.get_archive_dir() / f"{alias}-{removed_at:%Y-%m-%d-%H%M%S}.conf"
    include_pattern = ssh_config.find_include_reading(archive_path)
    if include_pattern is not None:
        raise ValueError(
            f"`Include {include_pattern}` in the SSH config also reads {archive_path.parent}, so an archived host "
            "would stay active; make that line narrower, then try again.",
        )
    return RemovedHost(
        alias=alias,
        host_path=host_path,
        host_text=host_path.read_text(),
        archive_path=archive_path,
    )


def make_removal_plan(
    *,
    aliases: Sequence[str],
    reason: str,
) -> RemovalPlan:
    """
    Work out what removing these hosts would do, without changing anything.

    Raises if a host has no file of its own, or if anything that stays connects through one of them.
    """
    config_blocks.ensure_one_line(
        text=reason,
        param_name="reason",
    )
    unique_aliases = list(dict.fromkeys(aliases))
    for alias in unique_aliases:
        _ensure_host_is_known(alias)
        _ensure_host_has_only_its_own_file(alias)
    _ensure_nothing_connects_through(unique_aliases)
    removed_at = datetime.now()
    return RemovalPlan(
        removed_hosts=tuple(
            _plan_host(
                alias=_alias,
                removed_at=removed_at,
            ) for _alias in unique_aliases
        ),
        reason=reason,
        removed_at=removed_at,
        unused_key_paths=tuple(key_inventory.find_keys_only_used_by(unique_aliases)),
    )


def _ensure_plan_still_holds(
    removal_plan: RemovalPlan,
) -> None:
    for removed_host in removal_plan.removed_hosts:
        host_path = removed_host.host_path
        host_is_unchanged = host_path.is_file() and (host_path.read_text() == removed_host.host_text)
        if not host_is_unchanged:
            raise ValueError(f"{host_path} changed in the meantime; nothing was removed, so try again.")
        if removed_host.archive_path.exists():
            raise FileExistsError(f"{removed_host.archive_path} already exists; nothing was removed, so try again.")
    _ensure_nothing_connects_through([_removed_host.alias for _removed_host in removal_plan.removed_hosts])


def apply_removal_plan(
    removal_plan: RemovalPlan,
) -> None:
    """
    Move the file of each host to the archive, with the date and the reason on top.

    Every archived copy is written before any host file is deleted, so an interruption loses nothing. Raises if the
    config changed since the plan was made.
    """
    _ensure_plan_still_holds(removal_plan)
    private_files.ensure_private_dir_exists(ssh_config.get_archive_dir())
    for removed_host in removal_plan.removed_hosts:
        manage_shell.run_fn(
            fn=private_files.write_private_file,
            fn_kwargs={
                "file_path": removed_host.archive_path,
                "file_text": (
                    f"## removed: {removal_plan.removed_at:%Y-%m-%d}\n"
                    f"## reason: {removal_plan.reason}\n"
                    f"{removed_host.host_text}"
                ),
            },
            purpose=f"keep the settings of `{removed_host.alias}` as {removed_host.archive_path}",
        )
    for removed_host in removal_plan.removed_hosts:
        manage_shell.run_fn(
            fn=removed_host.host_path.unlink,
            fn_kwargs={},
            purpose=f"take `{removed_host.alias}` out of the SSH config by deleting {removed_host.host_path}",
        )


## } MODULE
