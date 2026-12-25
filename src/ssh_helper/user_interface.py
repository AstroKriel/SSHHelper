## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from collections.abc import Mapping
from typing import ClassVar

## personal
from huginn import (
    cmd_args,
    manage_cli,
    manage_log,
)

## local
from ssh_helper import (
    config_blocks,
    host_keys,
    host_options,
    host_settings,
    key_inventory,
    login_methods,
    setting_meanings,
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
    ssh_host: config_blocks.SSHHost,
) -> None:
    """Warn when an earlier line of the SSH config overrides the new host, since ssh keeps the first value."""
    settings = host_settings.query_host_settings(alias=ssh_host.alias)
    if ssh_host.hostname is None:
        expected_hostname = ssh_host.alias
    else:
        expected_hostname = ssh_host.hostname
    host_is_overridden = (settings.hostname != expected_hostname.lower()) or (settings.user != ssh_host.user)
    if host_is_overridden:
        manage_log.log_outcome(
            f"an earlier line in {ssh_config.get_config_path()} overrides `{ssh_host.alias}`",
            status=manage_log.OutcomeStatus.WARNING,
            items={"ssh would connect to": f"{settings.user}@{settings.hostname}"},
        )


def _make_host(
    *,
    alias: str,
    hostname: str | None,
    user: str,
    key: str | None,
    jump: str | None,
    purpose: str | None,
    notes: list[str] | None,
) -> config_blocks.SSHHost:
    if key is None:
        login = None
    else:
        login = login_methods.KeyLogin(ssh_key=ssh_keys.SSHKey(key_name=key))
    options: list[host_options.HostOption] = []
    if jump is not None:
        options.append(host_options.Jump(via=jump))
    if notes is None:
        given_notes = []
    else:
        given_notes = notes
    return config_blocks.SSHHost(
        alias=alias,
        hostname=hostname,
        user=user,
        login=login,
        options=tuple(options),
        purpose=purpose,
        notes=tuple(given_notes),
    )


def _report_next_steps(
    ssh_host: config_blocks.SSHHost,
) -> None:
    next_steps: dict[str, object] = {}
    key_login = ssh_host.ssh_key_login
    if key_login is None:
        manage_log.log_note("no key was given, so ssh tries your default keys, then a password")
    else:
        public_key_path = key_login.ssh_key.public_key_path
        next_steps["give the host your public key"] = f"ssh-copy-id -i {public_key_path} {ssh_host.alias}"
    next_steps["connect"] = f"ssh {ssh_host.alias}"
    next_steps["see what each setting does"] = f"ssh_helper explain {ssh_host.alias}"
    manage_log.log_note(
        "next steps",
        items=next_steps,
    )


def add_host(
    *,
    alias: str,
    hostname: str | None,
    user: str,
    key: str | None,
    jump: str | None,
    purpose: str | None,
    notes: list[str] | None,
) -> None:
    """Write ~/.ssh/config.d/<alias>.conf, so `ssh <alias>` connects to the host; refuse if the alias exists."""
    manage_log.log_task(f"adding the host `{alias}`")
    try:
        ssh_host = _make_host(
            alias=alias,
            hostname=hostname,
            user=user,
            key=key,
            jump=jump,
            purpose=purpose,
            notes=notes,
        )
        ssh_config.add_host(ssh_host)
        if not manage_cli.get_built_in_params().dry_run:
            _check_host_resolves(ssh_host)
    except (ValueError, FileExistsError, FileNotFoundError) as error:
        manage_log.exit_with_error(str(error))
    manage_log.log_outcome(
        f"added `{alias}`",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={"host file": ssh_config.get_host_path(alias)},
    )
    _report_next_steps(ssh_host)


def _read_host_file(
    alias: str,
) -> config_blocks.SSHHost | None:
    """Return the host from its own file; a file that holds more than the host is noted, and explained through ssh."""
    try:
        return ssh_config.read_host(alias=alias)
    except ValueError as error:
        manage_log.log_note(str(error))
        return None


def _explain_host_file(
    ssh_host: config_blocks.SSHHost,
) -> None:
    if ssh_host.purpose is not None:
        manage_log.log_return(f"    purpose: {ssh_host.purpose}")
    for note in ssh_host.notes:
        manage_log.log_return(f"    note: {note}")
    stated_settings: list[login_methods.LoginMethod | host_options.HostOption] = list(ssh_host.options)
    if ssh_host.login is not None:
        stated_settings.insert(0, ssh_host.login)
    for config_setting in stated_settings:
        manage_log.log_return(f"    {config_setting.explanation}")
        for config_line in config_setting.config_lines:
            manage_log.log_return(f"        {config_line.text}")


def _explain_other_settings(
    changed_values: Mapping[str, list[str]],
) -> None:
    for keyword, values in changed_values.items():
        setting_meaning = setting_meanings.get_setting_meaning(keyword=keyword)
        manage_log.log_return(f"    {setting_meaning.meaning}")
        for value in values:
            manage_log.log_return(f"        {setting_meaning.name} {value}")


def explain(
    *,
    alias: str,
) -> None:
    """Say in plain words what the SSH config does for a host; connect to nothing."""
    manage_log.log_task(f"asking ssh what it would do for `{alias}`")
    try:
        settings = host_settings.query_host_settings(alias=alias)
        ssh_host = _read_host_file(alias)
        if ssh_host is None:
            other_values = settings.changed_values
        else:
            other_values = host_settings.query_values_from_elsewhere(
                settings=settings,
                host_path=ssh_config.get_host_path(alias),
            )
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
    if ssh_host is not None:
        _explain_host_file(ssh_host)
    if (ssh_host is not None) and (len(other_values) > 0):
        manage_log.log_return("from elsewhere in the SSH config:")
    _explain_other_settings(other_values)
    login_is_stated = ("identityfile" in settings.changed_values) or (
        "preferredauthentications" in settings.changed_values
    )
    if not login_is_stated:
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
                            description="full address, e.g. gadi.nci.org.au (default: the alias)",
                            input_value_type=InputValueTypes.HOST,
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
                        cmd_args.NamedArgument(
                            long_arg_name="purpose",
                            description="what the host is for, kept in its file and shown by explain",
                            input_value_type=InputValueTypes.TEXT,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="notes",
                            description="anything else to remember, e.g. \"needs the VPN\"; one value per note",
                            input_value_type=InputValueTypes.TEXT,
                            allowed_num_input_values=cmd_args.AllowedNumInputValues.ONE_OR_MORE,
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
