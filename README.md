# SSH Helper

`ssh_helper` looks after your SSH keys and hosts, so you do not have to edit `~/.ssh/config` by hand or remember what each setting does. Keys get a standard name (`~/.ssh/id_ed25519_<name>`), a comment saying what they are for, where they were made and when, and a record in `~/.ssh/records/`. Host keys are only trusted once their fingerprint matches one you got from a trusted source.

It works as a command line tool and as a library for other tools.

---

## Getting setup

Before you start, you will need [uv](https://docs.astral.sh/uv/).

Clone this repo and install `ssh_helper` as a globally accessible tool:

```bash
git clone git@github.com:AstroKriel/SSHHelper.git
cd SSHHelper
uv tool install .
```

Verify everything is working:

```bash
ssh_helper --help
```

If `ssh_helper` is not found, add `~/.local/bin` to your `PATH`.

---

## Available commands

```bash
ssh_helper generate-key --name <name> --purpose <purpose> --device <device> [--no-passphrase]
ssh_helper list-keys
ssh_helper add-host --alias <alias> --user <user> [--hostname <hostname>] [--key <name>] [--jump <alias>] [--purpose <text>] [--notes <text> ...]
ssh_helper list-hosts
ssh_helper import-hosts
ssh_helper remove-host --aliases <alias> [<alias> ...] --reason <text>
ssh_helper explain <alias>
ssh_helper trust-host --host <host> --fingerprint <fingerprint> [--replace]
```

`generate-key` refuses to overwrite an existing key. Use `--no-passphrase` only for keys that must work unattended, such as from cron.

`list-keys` shows what each key is for, when and where it was made, and which hosts use it. It also points out keys that the SSH config names but that do not exist.

`add-host` makes `ssh <alias>` connect to a host. `--key` names a key made with `generate-key`, and `--jump` names a host to connect through first, such as the gateway of an institute. `--purpose` and `--notes` keep what SSH has no setting for, such as `"needs the VPN"`. For example:

```bash
ssh_helper add-host --alias portal --hostname portal.example.org --user <user> --key portal
ssh_helper add-host --alias cluster --hostname cluster --user <user> --key portal --jump portal
```

Each host gets a file of its own, `~/.ssh/config.d/<alias>.conf`, which you can still edit by hand; the purpose and notes are comments in it. The first time, `add-host` also adds one `Include` line at the top of `~/.ssh/config`, and keeps a copy of the original as `~/.ssh/config.before-ssh_helper`. The rest of your config is left as it is.

`list-hosts` shows what each host is for, how you get in, whether its key is in `~/.ssh/known_hosts` yet, and any problem beside it: a key or a jump host that does not exist, or a host file that an earlier line of the config overrides. `explain` shows the same for one host. Neither connects, so they cannot tell whether a host still has the key you trusted.

`import-hosts` moves the hosts already written in `~/.ssh/config` into files of their own, like those `add-host` makes. It first shows every file it would write, then asks. A host only moves if `ssh` would do exactly the same for it afterwards; general settings, such as a `Host *` block, stay where they are, and any host that stays is listed with the reason. The original is kept as `~/.ssh/config.before-import-<date>-<time>`.

`remove-host` takes hosts out of your config. It shows what will change, then asks. The file of each host moves to `~/.ssh/archived/<alias>-<date>-<time>.conf`, with the date and the reason on top, where `ssh` does not read it. To bring a host back, move that file to `~/.ssh/config.d/<alias>.conf`. It refuses while something else still connects through the host, and says what; a gateway and the hosts behind it can go together:

```bash
ssh_helper remove-host --aliases portal cluster --reason "account closed"
```

Only a host with a file of its own can be removed, so run `import-hosts` first for one written in `~/.ssh/config`. Keys are never deleted, but `remove-host` names those that no other host in your config uses.

`explain` says in plain words what your config does for a host. It asks `ssh` itself, so it covers every file `~/.ssh/config` includes, and it connects to nothing.

`trust-host` scans the host, compares its ed25519 fingerprint with the one given, and adds it to `~/.ssh/known_hosts` only if they match. The host can be an alias from your config or a full address. Running it again does nothing. For GitHub, the fingerprints are listed [here](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints).

When a host was rebuilt, `ssh` stops with `REMOTE HOST IDENTIFICATION HAS CHANGED`. Get the new fingerprint from a trusted source, then run `trust-host` with `--replace`. It stops trusting every other key of that host, of any type, and keeps the original as `~/.ssh/known_hosts.before-replace-<date>-<time>`. Other hosts keep their keys.

A host behind a gateway cannot be scanned, so `trust-host` refuses it. Connect with `ssh`, and compare the fingerprint it shows before saying yes.

Put `--dry-run` before the command to see the changes without making them, e.g. `ssh_helper --dry-run add-host ...`.

---

## Use as a library

Add it as a dependency, pinned by commit:

```toml
[project]
dependencies = ["ssh_helper"]

[tool.uv.sources]
ssh_helper = { git = "https://github.com/AstroKriel/SSHHelper.git", rev = "<commit>" }
```

Then:

```python
from ssh_helper import host_keys, ssh_keys

ssh_key = ssh_keys.SSHKey(key_name="<name>")
ssh_keys.ensure_key_exists(
    ssh_key=ssh_key,
    purpose="<purpose>",
    device="<device>",
    no_passphrase=True,
)
host_keys.ensure_host_trusted(
    host="github.com",
    expected_fingerprint="SHA256:<fingerprint>",
)
```

Both functions can be called repeatedly; they only change something the first time.

A host is described by a data class, which holds how to log in, any number of options, and what the host is for:

```python
from ssh_helper import ssh_config
from ssh_helper.host_config import config_blocks, host_options, login_methods

ssh_config.add_host(
    config_blocks.SSHHost(
        alias="cluster",
        hostname="cluster.example.org",
        user="<user>",
        login=login_methods.InteractiveLogin(
            methods=(login_methods.InteractiveMethod.TWO_FACTOR,),
        ),
        options=(
            host_options.Jump(via="gateway"),
            host_options.SharedLogin(keep_for="8h"),
        ),
        purpose="runs the big simulations",
    ),
)
```

| Part | Classes |
|---|---|
| Login | `KeyLogin`, `InteractiveLogin` |
| Options | `Jump`, `PortForward`, `SharedLogin`, `KeepAlive`, `AgentForwarding`, and `RawSetting` for any other SSH setting |

`ssh_config.read_host(alias="cluster")` reads the same object back from its file.

---

## File structure

```
SSHHelper/
├── src/ssh_helper/
│   ├── cmds/                    # one file per command
│   ├── host_config/             # what a host is; changes no files and runs nothing
│   │   ├── config_blocks.py     # a host, or the defaults for every host, as a data class
│   │   ├── login_methods.py     # the ways to log in to a host
│   │   ├── host_options/        # what a connection does beyond logging in; one file per option
│   │   ├── config_settings.py   # what logins and options share: writing, reading, and explaining SSH settings
│   │   ├── setting_meanings.py  # what each SSH setting does, in plain words
│   │   ├── config_sections.py   # split a whole SSH config into blocks, and read the hosts in them
│   │   └── host_aliases.py      # which short names a host can have
│   ├── ssh_config.py            # read the SSH config, and add hosts to it
│   ├── host_import.py           # plan which hosts can move out of ~/.ssh/config, and move them
│   ├── host_removal.py          # plan what removing hosts would do, and move their files to the archive
│   ├── host_settings.py         # ask ssh what it would do for a host
│   ├── host_inventory.py        # each host, and what is wrong with it
│   ├── ssh_keys.py              # create keys with a standard name, comment, and record
│   ├── key_inventory.py         # what each key is for, and which hosts use it
│   ├── host_keys.py             # trust a host key once its fingerprint matches
│   ├── known_hosts.py           # find, add, and replace the keys in ~/.ssh/known_hosts
│   ├── private_files.py         # write files only their owner can read, and keep backups
│   └── user_interface.py        # the table of commands and their arguments
└── utests/
```
