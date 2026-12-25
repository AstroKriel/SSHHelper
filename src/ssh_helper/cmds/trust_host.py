## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_log

## local
from ssh_helper import host_keys

##
## === COMMAND
##


def trust_host(
    *,
    host: str,
    fingerprint: str,
) -> None:
    """Add the host key of `host` to ~/.ssh/known_hosts once its fingerprint matches `fingerprint`."""
    try:
        host_keys.ensure_host_trusted(
            host=host,
            expected_fingerprint=fingerprint,
        )
    except ValueError as error:
        manage_log.exit_with_error(str(error))


## } MODULE
