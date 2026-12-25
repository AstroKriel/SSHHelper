## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_cli, manage_log

## local
from ssh_helper import ssh_keys

##
## === COMMAND
##


def generate_key(
    *,
    name: str,
    purpose: str,
    device: str,
    no_passphrase: bool,
) -> None:
    """Create ~/.ssh/id_ed25519_<name> with a standard comment and a record; refuse if it exists."""
    ssh_key = ssh_keys.SSHKey(key_name=name)
    try:
        ssh_keys.create_key(
            ssh_key=ssh_key,
            purpose=purpose,
            device=device,
            no_passphrase=no_passphrase,
        )
    except (ValueError, FileExistsError) as error:
        manage_log.exit_with_error(str(error))
    ## a dry run creates no key, so there is no public key to show
    if manage_cli.get_built_in_params().dry_run:
        return
    public_key = ssh_keys.read_public_key(ssh_key=ssh_key)
    manage_log.log_note(
        "share the public key with the host granting access",
        items={"public key": public_key},
    )


## } MODULE
