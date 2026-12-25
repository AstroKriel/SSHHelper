## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

## local
from ssh_helper import host_settings, ssh_config
from ssh_helper.host_config import config_blocks, config_sections

##
## === IMPORTING HOSTS
## a host written in ~/.ssh/config moves to a file of its own only when `ssh` would do exactly the same afterwards.
## `ssh` itself is asked, on a copy of the config, before anything is written.
##

## stands for every host the config does not name
_UNNAMED_HOST = "ssh-helper-unnamed-host"

##
## === DATA TYPES
##


@dataclass(frozen=True)
class MovableBlock:
    """A block of the main config, and the hosts it describes."""

    section: config_sections.ConfigSection
    ssh_hosts: tuple[config_blocks.SSHHost, ...]


@dataclass(frozen=True)
class KeptBlock:
    """A block that stays in the main config, and why."""

    section: config_sections.ConfigSection
    reason: str


@dataclass(frozen=True)
class ImportPlan:
    """
    What importing would do.

    Fields
    ---
    - `config_text`:
        The main config the plan was made from.

    - `remaining_text`:
        What is left of the main config once the hosts have moved.
    """

    config_text: str
    remaining_text: str
    ssh_hosts: tuple[config_blocks.SSHHost, ...]
    kept_blocks: tuple[KeptBlock, ...]


##
## === CHOOSING BLOCKS
##


def _read_movable_block(
    *,
    section: config_sections.ConfigSection,
    num_blocks_by_pattern: Mapping[str, int],
) -> MovableBlock:
    """Raises, with the reason, when the block has to stay."""
    ssh_hosts = config_sections.read_hosts(section)
    for ssh_host in ssh_hosts:
        if num_blocks_by_pattern[ssh_host.alias] > 1:
            raise ValueError(f"`{ssh_host.alias}` is named in more than one block.")
        ## a file with the same text is left from an import that was interrupted
        host_path = ssh_config.get_host_path(ssh_host.alias)
        if host_path.exists() and (host_path.read_text() != ssh_host.config_text):
            raise ValueError(f"{host_path} already exists, and says something else.")
    return MovableBlock(
        section=section,
        ssh_hosts=tuple(ssh_hosts),
    )


def _join_remaining_text(
    *,
    sections: Sequence[config_sections.ConfigSection],
    movable_blocks: Sequence[MovableBlock],
) -> str:
    moved_section_ids = {id(_movable_block.section) for _movable_block in movable_blocks}
    return "".join(_section.text for _section in sections if id(_section) not in moved_section_ids)


##
## === ASKING SSH
##


def _query_comparable_values(
    *,
    alias: str,
    config_path: Path,
) -> host_settings.SettingValues:
    setting_values = host_settings.query_setting_values(
        alias=alias,
        config_path=config_path,
    )
    ## every forward is opened, so their order means nothing; the order of keys does, as `ssh` tries them in turn
    if "localforward" in setting_values:
        setting_values["localforward"].sort()
    return setting_values


def _find_changed_keywords(
    *,
    values_before: Mapping[str, host_settings.SettingValues],
    remaining_text: str,
    movable_blocks: Sequence[MovableBlock],
) -> dict[str, list[str]]:
    """Return the settings that moving these blocks would change, for each host that would be affected."""
    changed_keywords: dict[str, list[str]] = {}
    with tempfile.TemporaryDirectory(prefix="ssh_helper-") as trial_dir_text:
        trial_dir = Path(trial_dir_text)
        for movable_block in movable_blocks:
            for ssh_host in movable_block.ssh_hosts:
                (trial_dir / f"{ssh_host.alias}.conf").write_text(ssh_host.config_text)
        trial_config_path = trial_dir / "config"
        ## the folder of host files can hold files that nothing includes yet, and that would now be read too
        main_config_text = ssh_config.add_missing_include(remaining_text)
        trial_config_path.write_text(f'Include "{trial_dir}/*.conf"\n\n{main_config_text}')
        for alias, alias_values_before in values_before.items():
            alias_values_after = _query_comparable_values(
                alias=alias,
                config_path=trial_config_path,
            )
            keywords = sorted({*alias_values_before, *alias_values_after})
            alias_changed_keywords = [
                _keyword for _keyword in keywords
                if alias_values_before.get(_keyword) != alias_values_after.get(_keyword)
            ]
            if len(alias_changed_keywords) > 0:
                changed_keywords[alias] = alias_changed_keywords
    return changed_keywords


def _find_reason_to_keep(
    *,
    movable_block: MovableBlock,
    changed_keywords: Mapping[str, list[str]],
) -> str | None:
    for ssh_host in movable_block.ssh_hosts:
        if ssh_host.alias in changed_keywords:
            keywords_text = ", ".join(f"`{_keyword}`" for _keyword in changed_keywords[ssh_host.alias])
            return (
                f"moving `{ssh_host.alias}` would change {keywords_text}, which another part of the config also sets; "
                "if that is a `Host *` block above it, move that block to the end of the file."
            )
    return None


##
## === MAKING AND APPLYING A PLAN
##


def make_import_plan() -> ImportPlan:
    """
    Work out which hosts can leave the main config, without changing anything.

    A block stays when it covers more than single hosts, or when `ssh` would treat any of its hosts differently.
    """
    config_text = ssh_config.read_config_text()
    ssh_config.ensure_config_is_not_a_link()
    sections = config_sections.split_config_text(config_text)
    num_blocks_by_pattern = Counter(_pattern for _section in sections for _pattern in _section.patterns)
    movable_blocks: list[MovableBlock] = []
    kept_blocks: list[KeptBlock] = []
    for section in sections:
        if section.header_line is None:
            continue
        try:
            movable_blocks.append(
                _read_movable_block(
                    section=section,
                    num_blocks_by_pattern=num_blocks_by_pattern,
                ),
            )
        except ValueError as error:
            kept_blocks.append(
                KeptBlock(
                    section=section,
                    reason=str(error),
                ),
            )
    values_before: dict[str, host_settings.SettingValues] = {}
    if len(movable_blocks) > 0:
        for alias in [*ssh_config.get_aliases(), _UNNAMED_HOST]:
            values_before[alias] = _query_comparable_values(
                alias=alias,
                config_path=ssh_config.get_config_path(),
            )
    while len(movable_blocks) > 0:
        changed_keywords = _find_changed_keywords(
            values_before=values_before,
            remaining_text=_join_remaining_text(
                sections=sections,
                movable_blocks=movable_blocks,
            ),
            movable_blocks=movable_blocks,
        )
        if len(changed_keywords) == 0:
            break
        unchanged_blocks: list[MovableBlock] = []
        for movable_block in movable_blocks:
            reason = _find_reason_to_keep(
                movable_block=movable_block,
                changed_keywords=changed_keywords,
            )
            if reason is None:
                unchanged_blocks.append(movable_block)
            else:
                kept_blocks.append(
                    KeptBlock(
                        section=movable_block.section,
                        reason=reason,
                    ),
                )
        if len(unchanged_blocks) == len(movable_blocks):
            raise ValueError(
                f"moving the hosts would change what `ssh` does for {', '.join(changed_keywords)}, so none can move.",
            )
        movable_blocks = unchanged_blocks
    return ImportPlan(
        config_text=config_text,
        remaining_text=_join_remaining_text(
            sections=sections,
            movable_blocks=movable_blocks,
        ),
        ssh_hosts=tuple(_ssh_host for _block in movable_blocks for _ssh_host in _block.ssh_hosts),
        kept_blocks=tuple(kept_blocks),
    )


def apply_import_plan(
    import_plan: ImportPlan,
) -> Path:
    """Move the hosts, and return the path of the backup; raises if the main config changed since the plan was made."""
    config_changed = ssh_config.read_config_text() != import_plan.config_text
    if config_changed:
        raise ValueError(f"{ssh_config.get_config_path()} changed in the meantime; nothing was moved, so try again.")
    return ssh_config.move_hosts(
        ssh_hosts=import_plan.ssh_hosts,
        remaining_text=import_plan.remaining_text,
    )


## } MODULE
