## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re

##
## === HOST ALIASES
## the short name a host is connected with, e.g. `cluster` in `ssh cluster`.
##

_ALIAS_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")


def check_alias_is_valid(
    alias: str,
) -> bool:
    return _ALIAS_PATTERN.fullmatch(alias) is not None


def ensure_valid_alias(
    *,
    alias: str,
) -> None:
    alias_is_valid = check_alias_is_valid(alias)
    if not alias_is_valid:
        raise ValueError(
            "a host alias must hold only letters, digits, `.`, `-`, and `_`, and start with a letter, digit, or "
            f"`_`; got `{alias}`.",
        )


## } MODULE
