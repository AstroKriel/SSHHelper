## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import base64
import hashlib
from collections.abc import Sequence

## personal
from huginn import manage_log, manage_shell

## local
from ssh_helper import (
    host_settings,
    known_hosts,
)

##
## === HOST KEYS
## a host is trusted by adding its public key to ~/.ssh/known_hosts, once its fingerprint matches one the caller
## already knows from a source other than the connection itself, such as the documentation of the host.
##

HOST_KEY_TYPE = "ed25519"


def compute_fingerprint(
    *,
    public_key_text: str,
) -> str:
    """The SHA256 fingerprint of an OpenSSH public key line, as `ssh-keygen -l` prints it."""
    key_fields = public_key_text.split()
    key_blob_text = key_fields[1]
    key_blob = base64.b64decode(key_blob_text)
    key_digest = hashlib.sha256(key_blob).digest()
    key_digest_text = base64.b64encode(key_digest).decode()
    return "SHA256:" + key_digest_text.rstrip("=")


##
## === ASKING THE HOST
##


def _ensure_host_can_be_scanned(
    settings: host_settings.HostSettings,
) -> None:
    if len(settings.jump_names) > 0:
        route_text = f"`{settings.jump_names[-1]}`"
    elif "proxycommand" in settings.changed_values:
        route_text = "a `ProxyCommand`"
    else:
        return
    raise ValueError(
        f"`{settings.alias}` is reached through {route_text}, and `ssh-keyscan` can only ask a host directly; "
        "connect with `ssh` instead, and compare the fingerprint it shows before saying yes.",
    )


def _scan_public_key_text(
    *,
    hostname: str,
    port: int,
) -> str:
    """Return the type and the key the host offers, without any name."""
    cmd_scan_host = [
        "ssh-keyscan",
        "-p",
        str(port),
        "-t",
        HOST_KEY_TYPE,
        hostname,
    ]
    cmd_outcome = manage_shell.query_cmd_and_capture_outcome(cmd_parts=cmd_scan_host)
    key_lines = [
        _line for _line in cmd_outcome.stdout.splitlines()
        if (_line.strip() != "") and (not _line.startswith("#"))
    ]
    if len(key_lines) == 0:
        raise ValueError(f"`{hostname}` offered no {HOST_KEY_TYPE} host key on port {port}; is it reachable?")
    return " ".join(key_lines[0].split()[1:3])


##
## === TRUSTING A HOST
##


def _warn_about_patterns(
    *,
    known_name: str,
    pattern_keys: Sequence[known_hosts.KnownHostKey],
) -> None:
    for pattern_key in pattern_keys:
        manage_log.log_outcome(
            f"another key of `{known_name}` is still trusted, on a line that also covers other hosts",
            status=manage_log.OutcomeStatus.WARNING,
            items={
                "line": f"{pattern_key.line_index + 1} of {pattern_key.file_path}",
                "covers": pattern_key.names_text,
            },
        )


def ensure_host_trusted(
    *,
    host: str,
    expected_fingerprint: str,
    replace_old_keys: bool = False,
) -> None:
    """
    Add the host key to known_hosts if its fingerprint matches `expected_fingerprint`; safe to repeat.

    Params
    ---
    - `host`:
        An alias from the SSH config, or an address.

    - `replace_old_keys`:
        Stop trusting every other key of the host, of any type; for a host that was rebuilt.
    """
    settings = host_settings.query_address_settings(alias=host)
    _ensure_host_can_be_scanned(settings)
    file_paths = known_hosts.get_file_paths(settings)
    if len(file_paths) == 0:
        raise ValueError(f"the SSH config tells `ssh` to keep no host keys for `{host}`.")
    public_key_text = _scan_public_key_text(
        hostname=settings.hostname,
        port=settings.port,
    )
    host_fingerprint = compute_fingerprint(public_key_text=public_key_text)
    if host_fingerprint != expected_fingerprint:
        raise ValueError(
            f"the {HOST_KEY_TYPE} host key of `{host}` has fingerprint {host_fingerprint}, not the expected "
            f"{expected_fingerprint}; it is not trusted",
        )
    known_name = known_hosts.get_known_name(settings)
    host_key_type, host_key_blob_text = public_key_text.split()
    known_keys = known_hosts.find_known_host_keys(settings)
    same_keys = [_known_key for _known_key in known_keys if _known_key.key_blob_text == host_key_blob_text]
    host_key_is_revoked = any(_known_key.is_revoked for _known_key in same_keys)
    if host_key_is_revoked:
        raise ValueError(
            f"the host key of `{host}` is marked as revoked in {same_keys[0].file_path}; it is not trusted",
        )
    host_is_known = len(same_keys) > 0
    other_keys = [
        _known_key for _known_key in known_keys if (_known_key not in same_keys) and (not _known_key.is_revoked)
    ]
    removable_keys = [_other_key for _other_key in other_keys if _other_key.get_other_names(known_name) is not None]
    pattern_keys = [_other_key for _other_key in other_keys if _other_key not in removable_keys]
    old_keys = [_other_key for _other_key in other_keys if _other_key.key_type == host_key_type]
    host_key_line = f"{known_name} {public_key_text}"
    if replace_old_keys and (len(removable_keys) > 0):
        backup_paths = known_hosts.replace_keys(
            known_name=known_name,
            old_keys=[*removable_keys, *[_key for _key in same_keys if _key.get_other_names(known_name) is not None]],
            file_path=file_paths[0],
            host_key_line=host_key_line,
        )
        manage_log.log_outcome(
            f"trusted `{host}`, and stopped trusting its old keys",
            status=manage_log.OutcomeStatus.SUCCESS,
            items={
                "fingerprint": host_fingerprint,
                "old keys": ", ".join(_old_key.key_type for _old_key in removable_keys),
                "file as it was": ", ".join(str(_backup_path) for _backup_path in backup_paths),
            },
        )
    elif host_is_known:
        manage_log.log_note(f"`{host}` is already trusted, with fingerprint {host_fingerprint}")
    else:
        known_hosts.add_key(
            file_path=file_paths[0],
            host_key_line=host_key_line,
        )
        manage_log.log_outcome(
            f"trusted `{host}`",
            status=manage_log.OutcomeStatus.SUCCESS,
            items={"fingerprint": host_fingerprint},
        )
    if replace_old_keys:
        _warn_about_patterns(
            known_name=known_name,
            pattern_keys=pattern_keys,
        )
    elif len(old_keys) > 0:
        manage_log.log_outcome(
            f"an older {HOST_KEY_TYPE} key of `{host}` is still trusted too",
            status=manage_log.OutcomeStatus.WARNING,
            items={"stop trusting it": "run this again with --replace"},
        )


## } MODULE
