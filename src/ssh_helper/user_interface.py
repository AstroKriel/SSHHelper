## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from typing import ClassVar

## personal
from huginn import (
    cmd_args,
    manage_cli,
    manage_log,
)

## local
from ssh_helper import (
    host_keys,
    host_settings,
    key_inventory,
    ssh_config,
    ssh_keys,
)

##
## === INPUT VALUE TYPES
##


class InputValueTypes(cmd_args.InputValueTypes):
    HOST: ClassVar[cmd_args.InputValueType] = cmd_args.InputValueType(
        placeholder_name="host",
        convert_fn=str,
    )
    FINGERPRINT: ClassVar[cmd_args.InputValueType] = cmd_args.InputValueType(
        placeholder_name="fingerprint",
        convert_fn=str,
    )
    ALIAS: ClassVar[cmd_args.InputValueType] = cmd_args.InputValueType(
        placeholder_name="alias",
        convert_fn=str,
    )
    USER: ClassVar[cmd_args.InputValueType] = cmd_args.InputValueType(
        placeholder_name="user",
        convert_fn=str,
    )
    KEY_NAME: ClassVar[cmd_args.InputValueType] = cmd_args.InputValueType(
        placeholder_name="key-name",
        convert_fn=str,
    )


##
## === COMMANDS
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


def _report_key(
    key_entry: key_inventory.KeyEntry,
) -> None:
    key_comment = key_entry.key_comment
    items: dict[str, object] = {}
    if key_comment is not None:
        items["for"] = key_comment.purpose
        items["made on"] = f"{key_comment.device}, {key_comment.created}"
    elif key_entry.comment_text != "":
        items["comment"] = key_entry.comment_text
    if len(key_entry.aliases) > 0:
        items["used by"] = ", ".join(key_entry.aliases)
    else:
        items["used by"] = "no host in the SSH config"
    if not key_entry.has_private_key:
        items["problem"] = "the private key is missing, so it cannot be used to log in"
    elif not key_entry.has_public_key:
        items["problem"] = "the public key is missing, so what it is for is unknown"
    manage_log.log_return(key_entry.private_key_path.name)
    for item_name, item_value in items.items():
        manage_log.log_return(f"    {item_name:<8} {item_value}")


def list_keys() -> None:
    """List every SSH key, what it is for, and which hosts use it."""
    manage_log.log_task("reading the keys, and asking ssh which key each host uses")
    try:
        key_entries = key_inventory.collect_key_entries()
    except ValueError as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"found {len(key_entries)} key(s)",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    for key_entry in key_entries:
        _report_key(key_entry)


def _check_host_resolves(
    ssh_host: ssh_config.SSHHost,
) -> None:
    """Warn when an earlier line of the SSH config overrides the new host, since ssh keeps the first value."""
    settings = host_settings.query_host_settings(alias=ssh_host.alias)
    host_is_overridden = (settings.hostname != ssh_host.hostname.lower()) or (settings.user != ssh_host.user)
    if host_is_overridden:
        manage_log.log_outcome(
            f"an earlier line in {ssh_config.get_config_path()} overrides `{ssh_host.alias}`",
            status=manage_log.OutcomeStatus.WARNING,
            items={"ssh would connect to": f"{settings.user}@{settings.hostname}"},
        )


def add_host(
    *,
    alias: str,
    hostname: str,
    user: str,
    key: str | None,
    jump: str | None,
) -> None:
    """Write ~/.ssh/config.d/<alias>.conf, so `ssh <alias>` connects to the host; refuse if the alias exists."""
    if key is None:
        ssh_key = None
    else:
        ssh_key = ssh_keys.SSHKey(key_name=key)
    manage_log.log_task(f"adding the host `{alias}`")
    try:
        ssh_host = ssh_config.SSHHost(
            alias=alias,
            hostname=hostname,
            user=user,
            ssh_key=ssh_key,
            jump_alias=jump,
        )
        ssh_config.add_host(ssh_host)
        if not manage_cli.get_built_in_params().dry_run:
            _check_host_resolves(ssh_host)
    except (ValueError, FileExistsError, FileNotFoundError) as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"added `{alias}`",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={"host file": ssh_host.config_path},
    )
    next_steps: dict[str, object] = {}
    if ssh_key is None:
        manage_log.log_note("no key was given, so ssh tries your default keys, then a password")
    else:
        next_steps["give the host your public key"] = f"ssh-copy-id -i {ssh_key.public_key_path} {alias}"
    next_steps["connect"] = f"ssh {alias}"
    next_steps["see what each setting does"] = f"ssh_helper explain {alias}"
    manage_log.log_note(
        "next steps",
        items=next_steps,
    )


def explain(
    *,
    alias: str,
) -> None:
    """Say in plain words what the SSH config does for a host; connect to nothing."""
    manage_log.log_task(f"asking ssh what it would do for `{alias}`")
    try:
        settings = host_settings.query_host_settings(alias=alias)
    except (ValueError, FileNotFoundError) as error:
        manage_log.exit_with_error(str(error))
    known_aliases = ssh_config.get_aliases()
    if alias not in known_aliases:
        manage_log.log_outcome(
            f"the SSH config does not name `{alias}`, so only general settings apply",
            status=manage_log.OutcomeStatus.WARNING,
            items={"known hosts": ", ".join(known_aliases)},
        )
    manage_log.log_return(f"ssh {alias} connects to {settings.hostname} as {settings.user}")
    for keyword, values in settings.changed_values.items():
        setting_meaning = host_settings.get_setting_meaning(keyword=keyword)
        for value in values:
            manage_log.log_return(f"    {setting_meaning.name} {value}")
        manage_log.log_return(f"        {setting_meaning.meaning}")
    if "identityfile" not in settings.changed_values:
        manage_log.log_return("    no key is named, so ssh tries its default keys, then a password")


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


##
## === COMMAND TABLE
##

COMMAND_LINE_TOOL = manage_cli.CommandLineTool(
    name="ssh_helper",
    description="SSH keys and hosts, without editing the SSH config by hand",
    cmd_groups=[
        manage_cli.CommandGroup(
            title="Keys",
            cmds=[
                manage_cli.Command(
                    name="generate-key",
                    description=
                    "create ~/.ssh/id_ed25519_<name> with a standard comment and a record of how it was made",
                    fn=generate_key,
                    args=[
                        cmd_args.NamedArgument(
                            long_arg_name="name",
                            description="suffix for ~/.ssh/id_ed25519_<name>",
                            input_value_type=InputValueTypes.TEXT,
                            is_required=True,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="purpose",
                            description="short description of what the key is for",
                            input_value_type=InputValueTypes.TEXT,
                            is_required=True,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="device",
                            description="device the key is generated from",
                            input_value_type=InputValueTypes.TEXT,
                            is_required=True,
                        ),
                        cmd_args.FlagArgument(
                            long_arg_name="no-passphrase",
                            description="create the key without a passphrase, for unattended use such as cron",
                        ),
                    ],
                ),
                manage_cli.Command(
                    name="list-keys",
                    description="list every key, what it is for, and which hosts use it",
                    fn=list_keys,
                ),
            ],
        ),
        manage_cli.CommandGroup(
            title="Hosts",
            cmds=[
                manage_cli.Command(
                    name="add-host",
                    description="add a host to the SSH config, so `ssh <alias>` connects to it",
                    fn=add_host,
                    args=[
                        cmd_args.PositionalArgument(
                            param_name="alias",
                            description="short name to connect with, e.g. gadi",
                            input_value_type=InputValueTypes.ALIAS,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="hostname",
                            description="full address, e.g. gadi.nci.org.au",
                            input_value_type=InputValueTypes.HOST,
                            is_required=True,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="user",
                            description="your username on the host",
                            input_value_type=InputValueTypes.USER,
                            is_required=True,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="key",
                            description="name of the key to log in with, as given to generate-key (default: none)",
                            input_value_type=InputValueTypes.KEY_NAME,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="jump",
                            description="alias of a host to connect through first (default: connect directly)",
                            input_value_type=InputValueTypes.ALIAS,
                        ),
                    ],
                ),
                manage_cli.Command(
                    name="explain",
                    description="say in plain words what the SSH config does for a host",
                    fn=explain,
                    args=[
                        cmd_args.PositionalArgument(
                            param_name="alias",
                            description="host to explain, e.g. gadi",
                            input_value_type=InputValueTypes.ALIAS,
                        ),
                    ],
                ),
                manage_cli.Command(
                    name="trust-host",
                    description=
                    "add a host key to ~/.ssh/known_hosts once its fingerprint matches the one given",
                    fn=trust_host,
                    args=[
                        cmd_args.NamedArgument(
                            long_arg_name="host",
                            description="host name, e.g. github.com",
                            input_value_type=InputValueTypes.HOST,
                            is_required=True,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="fingerprint",
                            description=
                            "expected SHA256 fingerprint of its ed25519 host key, from a trusted source",
                            input_value_type=InputValueTypes.FINGERPRINT,
                            is_required=True,
                        ),
                    ],
                ),
            ],
        ),
    ],
)

##
## === ENTRY POINT
##


def main() -> None:
    log_file_path = manage_log.get_home_log_file_path(tool_name=COMMAND_LINE_TOOL.name)
    manage_log.set_log_file_path(log_file_path=log_file_path)
    manage_cli.run_cli(command_line_tool=COMMAND_LINE_TOOL)


## } MODULE
