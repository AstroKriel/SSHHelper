## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self, override

## personal
from heimdall import validate_types

## local
from ssh_helper import ssh_keys
from ssh_helper.host_config import config_settings
from ssh_helper.host_config.host_options._base_option import HostOption

_DURATION_PATTERN = re.compile(r"(\d+[smhdw]?)+", re.IGNORECASE)

##
## === SHARED LOGIN
##


@dataclass(frozen=True)
class SharedLogin(HostOption):
    """
    Share one login between terminals, so a password or 2FA code is typed once.

    Fields
    ---
    - `keep_for`:
        How long the login stays open after the last terminal closes, as SSH writes a time, e.g. `8h` or `30m`.
    """

    keep_for: str

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_string(
            param=self.keep_for,
            param_name=f"{type(self).__name__}.keep_for",
        )
        if _DURATION_PATTERN.fullmatch(self.keep_for) is None:
            raise ValueError(f"SharedLogin: `keep_for` must be a time such as `8h` or `30m`; got `{self.keep_for}`.")

    @staticmethod
    def get_sockets_dir() -> Path:
        """Return the folder that must exist before `ssh` can share a login."""
        return ssh_keys.SSH_DIR / "ctrl"

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        sockets_dir_text = ssh_keys.get_portable_path_text(self.get_sockets_dir())
        return [
            config_settings.ConfigLine(
                keyword="ControlMaster",
                value_text="auto",
            ),
            config_settings.ConfigLine(
                keyword="ControlPath",
                value_text=f"{sockets_dir_text}/%r@%h:%p",
            ),
            config_settings.ConfigLine(
                keyword="ControlPersist",
                value_text=self.keep_for,
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        return (
            "shares one login between terminals, so a password or 2FA code is typed once; the login stays open for "
            f"{self.keep_for} after the last terminal closes"
        )

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        control_lines, other_lines = config_settings.split_config_lines(
            config_lines=config_lines,
            keywords=["ControlMaster", "ControlPath", "ControlPersist"],
        )
        value_texts = config_settings.collect_value_texts(control_lines)
        if (value_texts is None) or ("controlpersist" not in value_texts):
            return [], list(config_lines)
        try:
            shared_login = cls(keep_for=value_texts["controlpersist"])
        except ValueError:
            return [], list(config_lines)
        ## another `ControlMaster` or `ControlPath` means something else, so it is left as it is
        if value_texts != config_settings.collect_value_texts(shared_login.config_lines):
            return [], list(config_lines)
        return [shared_login], other_lines


## } MODULE
