## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from dataclasses import dataclass
from pathlib import Path

## local
from ssh_helper import (
    host_settings,
    ssh_config,
    ssh_keys,
)

##
## === KEY INVENTORY
## what each key is for comes from its comment, and where it is used comes from asking `ssh` about every host.
##

_KEY_COMMENT_PATTERN = re.compile(r"for (?P<purpose>.+) from (?P<device>.+) created on (?P<created>\d{4}-\d{2}-\d{2})")

##
## === DATA TYPES
##


@dataclass(frozen=True)
class KeyComment:
    purpose: str
    device: str
    created: str


@dataclass(frozen=True)
class KeyEntry:
    """
    One key in ~/.ssh, or one the SSH config names.

    Fields
    ---
    - `comment_text`:
        The comment as written in the public key; empty when there is none.

    - `aliases`:
        Hosts that log in with this key.
    """

    private_key_path: Path
    comment_text: str
    has_private_key: bool
    has_public_key: bool
    aliases: list[str]

    @property
    def key_comment(
        self,
    ) -> KeyComment | None:
        comment_match = _KEY_COMMENT_PATTERN.fullmatch(self.comment_text)
        if comment_match is None:
            return None
        return KeyComment(
            purpose=comment_match["purpose"],
            device=comment_match["device"],
            created=comment_match["created"],
        )


##
## === COLLECTING KEYS
##


def _get_public_key_path(
    private_key_path: Path,
) -> Path:
    return private_key_path.with_name(f"{private_key_path.name}.pub")


def _read_comment_text(
    private_key_path: Path,
) -> str:
    public_key_path = _get_public_key_path(private_key_path)
    if not public_key_path.is_file():
        return ""
    ## <type> <key> <comment>
    public_key_fields = public_key_path.read_text().strip().split(maxsplit=2)
    if len(public_key_fields) == 3:
        return public_key_fields[2]
    else:
        return ""


def _find_key_paths() -> set[Path]:
    """Return the private key path of every key in ~/.ssh, whichever half of it is there."""
    if not ssh_keys.SSH_DIR.is_dir():
        return set()
    public_key_paths = ssh_keys.SSH_DIR.glob("*.pub")
    key_paths = {_public_key_path.with_suffix("") for _public_key_path in public_key_paths}
    key_paths.update(_path for _path in ssh_keys.SSH_DIR.glob("id_*") if _path.suffix != ".pub")
    return key_paths


def _query_aliases_by_key_path() -> dict[Path, list[str]]:
    """Return the hosts that use each key; the default keys `ssh` tries on its own count only if they exist."""
    aliases_by_key_path: dict[Path, list[str]] = {}
    aliases = ssh_config.get_aliases()
    if len(aliases) == 0:
        return aliases_by_key_path
    default_values = host_settings.query_default_values(alias=aliases[0])
    default_key_texts = default_values.get("identityfile", [])
    for alias in aliases:
        setting_values = host_settings.query_setting_values(
            alias=alias,
            config_path=ssh_config.get_config_path(),
        )
        for key_text in setting_values.get("identityfile", []):
            key_path = Path(key_text).expanduser()
            key_is_expected = (key_text not in default_key_texts) and (key_text != "none")
            if key_is_expected or key_path.is_file():
                aliases_by_key_path.setdefault(key_path, []).append(alias)
    return aliases_by_key_path


def collect_key_entries() -> list[KeyEntry]:
    """Return every key in ~/.ssh and every key the SSH config names, sorted by path."""
    aliases_by_key_path = _query_aliases_by_key_path()
    key_paths = _find_key_paths() | set(aliases_by_key_path)
    return [
        KeyEntry(
            private_key_path=_key_path,
            comment_text=_read_comment_text(_key_path),
            has_private_key=_key_path.is_file(),
            has_public_key=_get_public_key_path(_key_path).is_file(),
            aliases=aliases_by_key_path.get(_key_path, []),
        ) for _key_path in sorted(key_paths)
    ]


## } MODULE
