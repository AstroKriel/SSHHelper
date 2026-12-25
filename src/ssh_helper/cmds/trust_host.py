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
    replace: bool,
) -> None:
    """Trust the host once its fingerprint matches; with `replace`, stop trusting any other key it had."""
    try:
        host_keys.ensure_host_trusted(
            host=host,
            expected_fingerprint=fingerprint,
            replace_old_keys=replace,
        )
    except ValueError as error:
        manage_log.exit_with_error(str(error))


## } MODULE
