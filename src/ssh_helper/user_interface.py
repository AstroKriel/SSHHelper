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
from ssh_helper.cmds import (
    add_host,
    explain,
    generate_key,
    import_hosts,
    list_hosts,
    list_keys,
    remove_host,
    trust_host,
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
                    fn=generate_key.generate_key,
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
                    fn=list_keys.list_keys,
                ),
            ],
        ),
        manage_cli.CommandGroup(
            title="Hosts",
            cmds=[
                manage_cli.Command(
                    name="add-host",
                    description="add a host to the SSH config, so `ssh <alias>` connects to it",
                    fn=add_host.add_host,
                    args=[
                        cmd_args.NamedArgument(
                            long_arg_name="alias",
                            description="short name to connect with, e.g. cluster",
                            input_value_type=InputValueTypes.ALIAS,
                            is_required=True,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="hostname",
                            description="full address, e.g. cluster.example.org (default: the alias)",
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
                    name="list-hosts",
                    description="list every host, what it is for, how to get in, and any problem with it",
                    fn=list_hosts.list_hosts,
                ),
                manage_cli.Command(
                    name="import-hosts",
                    description="move the hosts written in ~/.ssh/config into files of their own, after a preview",
                    fn=import_hosts.import_hosts,
                ),
                manage_cli.Command(
                    name="remove-host",
                    description="take hosts out of the SSH config, and keep their settings in ~/.ssh/archived",
                    fn=remove_host.remove_host,
                    args=[
                        cmd_args.NamedArgument(
                            long_arg_name="aliases",
                            description="host to remove; name a gateway together with the hosts behind it",
                            input_value_type=InputValueTypes.ALIAS,
                            allowed_num_input_values=cmd_args.AllowedNumInputValues.ONE_OR_MORE,
                            is_required=True,
                        ),
                        cmd_args.NamedArgument(
                            long_arg_name="reason",
                            description="why it is removed, kept with its settings, e.g. \"account closed\"",
                            input_value_type=InputValueTypes.TEXT,
                            is_required=True,
                        ),
                    ],
                ),
                manage_cli.Command(
                    name="explain",
                    description="say in plain words what the SSH config does for a host",
                    fn=explain.explain,
                    args=[
                        cmd_args.PositionalArgument(
                            param_name="alias",
                            description="host to explain, e.g. cluster",
                            input_value_type=InputValueTypes.ALIAS,
                        ),
                    ],
                ),
                manage_cli.Command(
                    name="trust-host",
                    description=
                    "add a host key to ~/.ssh/known_hosts once its fingerprint matches the one given",
                    fn=trust_host.trust_host,
                    args=[
                        cmd_args.NamedArgument(
                            long_arg_name="host",
                            description="alias or full address, e.g. cluster or github.com",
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
                        cmd_args.FlagArgument(
                            long_arg_name="replace",
                            description="stop trusting every other key of the host, for one that was rebuilt",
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
