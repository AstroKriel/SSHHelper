## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import subprocess
from pathlib import Path

## third-party
import pytest

## local
from ssh_helper import (
    host_keys,
    host_settings,
    known_hosts,
    ssh_keys,
)

##
## === TEST DATA
##


def _make_some_host_key(
    *,
    key_name: str = "some-host",
) -> tuple[str, str]:
    """Create a key to stand in for a host key; return its type and key, and its fingerprint from ssh-keygen."""
    ssh_key = ssh_keys.SSHKey(key_name=key_name)
    ssh_keys.create_key(
        ssh_key=ssh_key,
        purpose="standing in for a host key",
        device="tests",
        no_passphrase=True,
    )
    public_key_fields = ssh_keys.read_public_key(ssh_key=ssh_key).split()
    fingerprint_output = subprocess.run(
        ["ssh-keygen", "-lf", str(ssh_key.public_key_path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return " ".join(public_key_fields[:2]), fingerprint_output.split()[1]


def _scan_host_offline(
    *,
    monkeypatch: pytest.MonkeyPatch,
    public_key_text: str,
    expected_hostname: str = "some.host",
    expected_port: int = 22,
) -> None:
    """Replace the ssh-keyscan call, so tests never reach the network."""

    def _scan_public_key_text(
        *,
        hostname: str,
        port: int,
    ) -> str:
        assert (hostname, port) == (expected_hostname, expected_port)
        return public_key_text

    monkeypatch.setattr(host_keys, "_scan_public_key_text", _scan_public_key_text)


def _write_known_hosts(
    known_hosts_text: str,
) -> None:
    known_hosts.get_known_hosts_path().write_text(known_hosts_text)


def _read_known_hosts() -> list[str]:
    return known_hosts.get_known_hosts_path().read_text().splitlines()


##
## === TEST SUITE
##


@pytest.mark.usefixtures("some_ssh_dir")
class TestComputeFingerprint:

    def test_matches_ssh_keygen(
        self,
    ) -> None:
        public_key_text, fingerprint = _make_some_host_key()
        assert host_keys.compute_fingerprint(public_key_text=public_key_text) == fingerprint


@pytest.mark.usefixtures("some_ssh_dir")
class TestEnsureHostTrusted:

    def test_matching_host_is_added_once(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        public_key_text, fingerprint = _make_some_host_key()
        _scan_host_offline(
            monkeypatch=monkeypatch,
            public_key_text=public_key_text,
        )
        for _ in range(2):
            host_keys.ensure_host_trusted(
                host="some.host",
                expected_fingerprint=fingerprint,
            )
        assert _read_known_hosts() == [f"some.host {public_key_text}"]

    def test_mismatching_host_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        public_key_text, _fingerprint = _make_some_host_key()
        _scan_host_offline(
            monkeypatch=monkeypatch,
            public_key_text=public_key_text,
        )
        with pytest.raises(ValueError, match="not trusted"):
            host_keys.ensure_host_trusted(
                host="some.host",
                expected_fingerprint="SHA256:not-the-fingerprint",
                replace_old_keys=True,
            )
        assert not known_hosts.get_known_hosts_path().exists()

    def test_revoked_key_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        public_key_text, fingerprint = _make_some_host_key()
        _scan_host_offline(
            monkeypatch=monkeypatch,
            public_key_text=public_key_text,
        )
        _write_known_hosts(f"@revoked some.host {public_key_text}\n")
        with pytest.raises(ValueError, match="revoked"):
            host_keys.ensure_host_trusted(
                host="some.host",
                expected_fingerprint=fingerprint,
            )

    def test_alias_is_kept_under_the_name_ssh_looks_up(
        self,
        some_ssh_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        public_key_text, fingerprint = _make_some_host_key()
        (some_ssh_dir / "config").write_text("Host big\n    HostName some.host\n    Port 2222\n")
        _scan_host_offline(
            monkeypatch=monkeypatch,
            public_key_text=public_key_text,
            expected_port=2222,
        )
        ## without a line break at its end, the new line must not join the last one
        _write_known_hosts(f"other.host {public_key_text}")
        host_keys.ensure_host_trusted(
            host="big",
            expected_fingerprint=fingerprint,
        )
        assert _read_known_hosts() == [f"other.host {public_key_text}", f"[some.host]:2222 {public_key_text}"]

    def test_host_behind_another_is_refused_before_it_is_scanned(
        self,
        some_ssh_dir: Path,
    ) -> None:
        some_ssh_dir.mkdir()
        (some_ssh_dir / "config").write_text("Host inner\n    ProxyJump gateway\nHost gateway\n")
        with pytest.raises(ValueError, match="reached through `gateway`"):
            host_keys.ensure_host_trusted(
                host="inner",
                expected_fingerprint="SHA256:anything",
            )


@pytest.mark.usefixtures("some_ssh_dir")
class TestEnsureHostTrusted_Replacing:

    def test_only_the_old_keys_of_this_host_go(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        new_key_text, fingerprint = _make_some_host_key()
        old_key_text, _ = _make_some_host_key(key_name="old")
        old_rsa_text = f"ssh-rsa {old_key_text.split()[1]}"
        _scan_host_offline(
            monkeypatch=monkeypatch,
            public_key_text=new_key_text,
        )
        known_hosts_text = (
            "# a comment\n"
            f"some.host {old_key_text}\n"
            f"other.host,some.host,192.0.2.1 {old_rsa_text}\n"
            f"other.host {old_key_text}\n"
            f"*.host {old_key_text}\n"
            f"@revoked some.host {old_key_text}\n"
            f"[some.host]:2222 {old_key_text}\n"
        )
        _write_known_hosts(known_hosts_text)
        for _ in range(2):
            host_keys.ensure_host_trusted(
                host="some.host",
                expected_fingerprint=fingerprint,
                replace_old_keys=True,
            )
        assert _read_known_hosts() == [
            "# a comment",
            f"other.host,192.0.2.1 {old_rsa_text}",
            f"other.host {old_key_text}",
            f"*.host {old_key_text}",
            f"@revoked some.host {old_key_text}",
            f"[some.host]:2222 {old_key_text}",
            f"some.host {new_key_text}",
        ]
        backup_paths = list(ssh_keys.SSH_DIR.glob("known_hosts.before-replace-*"))
        assert [_backup_path.read_text() for _backup_path in backup_paths] == [known_hosts_text]

    def test_scrambled_names_are_found(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        new_key_text, fingerprint = _make_some_host_key()
        old_key_text, _ = _make_some_host_key(key_name="old")
        _scan_host_offline(
            monkeypatch=monkeypatch,
            public_key_text=new_key_text,
        )
        _write_known_hosts(f"some.host {old_key_text}\nother.host {old_key_text}\n")
        subprocess.run(
            ["ssh-keygen", "-H", "-f", str(known_hosts.get_known_hosts_path())],
            capture_output=True,
            check=True,
        )
        other_host_line = _read_known_hosts()[1]
        host_keys.ensure_host_trusted(
            host="some.host",
            expected_fingerprint=fingerprint,
            replace_old_keys=True,
        )
        assert _read_known_hosts() == [other_host_line, f"some.host {new_key_text}"]

    def test_old_key_stays_unless_asked(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        new_key_text, fingerprint = _make_some_host_key()
        old_key_text, _ = _make_some_host_key(key_name="old")
        _scan_host_offline(
            monkeypatch=monkeypatch,
            public_key_text=new_key_text,
        )
        _write_known_hosts(f"some.host {old_key_text}\n")
        host_keys.ensure_host_trusted(
            host="some.host",
            expected_fingerprint=fingerprint,
        )
        assert _read_known_hosts() == [f"some.host {old_key_text}", f"some.host {new_key_text}"]


class TestGetKnownName:

    @pytest.mark.parametrize(
        ("config_text", "expected_name"),
        [
            ("Host big\n", "big"),
            ("Host big\n    HostName Some.Host\n", "some.host"),
            ("Host big\n    HostName some.host\n    Port 2222\n", "[some.host]:2222"),
            ("Host big\n    HostKeyAlias shared\n    Port 2222\n", "shared"),
        ],
    )
    def test_follows_the_ssh_config(
        self,
        some_ssh_dir: Path,
        config_text: str,
        expected_name: str,
    ) -> None:
        some_ssh_dir.mkdir()
        (some_ssh_dir / "config").write_text(config_text)
        settings = host_settings.query_host_settings(alias="big")
        assert known_hosts.get_known_name(settings) == expected_name


## } U-TEST
