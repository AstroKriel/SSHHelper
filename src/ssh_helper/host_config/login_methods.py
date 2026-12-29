## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from abc import ABC
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Self, override

## personal
from heimdall import validate_types

## local
from ssh_helper import ssh_keys
from ssh_helper.host_config import config_settings

##
## === LOGIN METHODS
## how a host checks who you are; a host has at most one.
##


class LoginMethod(config_settings.ConfigSetting, ABC):
    pass


@dataclass(frozen=True)
class KeyLogin(LoginMethod):
    """Log in with one key, and offer no other."""

    ssh_key: ssh_keys.SSHKey

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_type(
            param=self.ssh_key,
            param_name=f"{type(self).__name__}.ssh_key",
            valid_types=ssh_keys.SSHKey,
        )
        ssh_keys.ensure_valid_key_name(key_name=self.ssh_key.key_name)

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        return [
            config_settings.ConfigLine(
                keyword="IdentityFile",
                value_text=ssh_keys.get_portable_path_text(self.ssh_key.private_key_path),
            ),
            config_settings.ConfigLine(
                keyword="IdentitiesOnly",
                value_text="yes",
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        return (
            f"logs in with the key `{self.ssh_key.key_name}` and offers no other, so a host that counts failed "
            "logins does not lock you out"
        )

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        key_lines, other_lines = config_settings.split_config_lines(
            config_lines=config_lines,
            keywords=["IdentityFile", "IdentitiesOnly"],
        )
        value_texts = config_settings.collect_value_texts(key_lines)
        if (value_texts is None) or (value_texts.get("identitiesonly") != "yes"):
            return [], list(config_lines)
        ssh_key = ssh_keys.find_key_from_path_text(value_texts.get("identityfile", ""))
        if ssh_key is None:
            return [], list(config_lines)
        return [cls(ssh_key=ssh_key)], other_lines


class InteractiveMethod(str, Enum):
    """A way to log in by typing, under the name SSH gives it."""

    TWO_FACTOR = "keyboard-interactive"
    PASSWORD = "password"


@dataclass(frozen=True)
class InteractiveLogin(LoginMethod):
    """
    Log in by typing, and offer no key.

    Fields
    ---
    - `methods`:
        In the order they are tried; at least one, none repeated.
    """

    methods: tuple[InteractiveMethod, ...]

    def __post_init__(
        self,
    ) -> None:
        validate_types.ensure_sequence(
            param=self.methods,
            param_name=f"{type(self).__name__}.methods",
            valid_seq_types=tuple,
            valid_elem_types=InteractiveMethod,
        )
        if len(self.methods) == 0:
            raise ValueError("InteractiveLogin: `methods` must hold at least one method.")
        if len(set(self.methods)) != len(self.methods):
            raise ValueError("InteractiveLogin: `methods` must not repeat a method.")

    @property
    @override
    def config_lines(
        self,
    ) -> list[config_settings.ConfigLine]:
        return [
            config_settings.ConfigLine(
                keyword="PreferredAuthentications",
                value_text=",".join(_method.value for _method in self.methods),
            ),
        ]

    @property
    @override
    def explanation(
        self,
    ) -> str:
        method_texts = {
            InteractiveMethod.TWO_FACTOR: "answering the host's questions, such as a password and a 2FA code",
            InteractiveMethod.PASSWORD: "typing a password",
        }
        methods_text = ", then by ".join(method_texts[_method] for _method in self.methods)
        return f"logs in by {methods_text}; no key is offered"

    @classmethod
    @override
    def extract_from_lines(
        cls,
        config_lines: Sequence[config_settings.ConfigLine],
    ) -> tuple[Sequence[Self], list[config_settings.ConfigLine]]:
        method_lines, other_lines = config_settings.split_config_lines(
            config_lines=config_lines,
            keywords=["PreferredAuthentications"],
        )
        if len(method_lines) != 1:
            return [], list(config_lines)
        try:
            methods = tuple(InteractiveMethod(_name) for _name in method_lines[0].value_text.split(","))
            return [cls(methods=methods)], other_lines
        except ValueError:
            return [], list(config_lines)


## } MODULE
