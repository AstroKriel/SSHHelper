## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## third-party
import pytest

## local
from ssh_helper import (
    host_inventory,
    ssh_config,
    ssh_keys,
)
from ssh_helper.host_config import config_blocks

##
## === HELPERS
##


def write_config(
    *,
    ssh_dir: Path,
    config_text: str,
) -> None:
    ssh_dir.mkdir(exist_ok=True)
    (ssh_dir / "config").write_text(config_text)


def host_from_text(
    config_text: str,
) -> config_blocks.SSHHost:
    config_block = config_blocks.parse_config_block(config_text)
    assert isinstance(config_block, config_blocks.SSHHost)
    return config_block


def collect_problems() -> dict[str, tuple[str, ...]]:
    return {
        _host_entry.settings.alias: _host_entry.problems
        for _host_entry in host_inventory.collect_host_entries()
    }


##
## === TEST SUITE
##


class TestProblems:

    def test_working_hosts_have_none(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=(
                f"Host gateway\n    IdentityFile {some_ssh_dir}/id_ed25519_some-key\n"
                "Host inner\n    ProxyJump some-user@gateway:2222,other.example.org\n"
                "Host node*\n    User some-user\n"
                "Host behind-node\n    ProxyJump node7\n    IdentityFile ~/.ssh/%r\n"
            ),
        )
        (some_ssh_dir / "id_ed25519_some-key").touch()
        assert collect_problems() == {
            "gateway": (),
            "inner": (),
            "behind-node": (),
        }

    def test_missing_key_and_missing_jump_are_both_named(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=f"Host one\n    IdentityFile {some_ssh_dir}/missing\n    ProxyJump nowhere\nHost *\n",
        )
        problems = collect_problems()["one"]
        assert len(problems) == 2
        assert "missing does not exist" in problems[0]
        assert "`nowhere`" in problems[1]

    def test_file_that_an_earlier_line_overrides(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=f"User general\nInclude {some_ssh_dir}/config.d/*.conf\n",
        )
        (some_ssh_dir / "config.d").mkdir()
        (some_ssh_dir / "config.d" / "one.conf").write_text("Host one\n    User own\n")
        (some_ssh_dir / "config.d" / "two.conf").write_text("Host two\n    Port 2222\n")
        problems = collect_problems()
        assert len(problems["one"]) == 1
        assert "general@one" in problems["one"][0]
        assert problems["two"] == ()


class TestIsTrusted:

    def test_follows_known_hosts_under_the_name_ssh_looks_up(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=(
                "Host known\n    HostName some.example.org\n    Port 2222\n"
                "Host unknown\n    HostName some.example.org\n"
                "Host revoked\n"
                f"Host elsewhere\n    UserKnownHostsFile {some_ssh_dir}/other_hosts\n"
                "Host unrecorded\n    HostName some.example.org\n    Port 2222\n    UserKnownHostsFile /dev/null\n"
            ),
        )
        ssh_key = ssh_keys.SSHKey(key_name="standing-in-for-a-host-key")
        ssh_keys.create_key(
            ssh_key=ssh_key,
            purpose="some purpose",
            device="some-device",
            no_passphrase=True,
        )
        public_key_text = " ".join(ssh_keys.read_public_key(ssh_key=ssh_key).split()[:2])
        (some_ssh_dir / "known_hosts").write_text(
            f"[some.example.org]:2222 {public_key_text}\n@revoked revoked {public_key_text}\n",
        )
        (some_ssh_dir / "other_hosts").write_text(f"elsewhere {public_key_text}\n")
        trusted_aliases = [
            _host_entry.settings.alias for _host_entry in host_inventory.collect_host_entries()
            if _host_entry.is_trusted
        ]
        assert trusted_aliases == ["known", "elsewhere"]


class TestCollectHostEntries:

    def test_no_config_gives_no_hosts(
        self,
        some_ssh_dir: Path,
    ) -> None:
        assert not some_ssh_dir.exists()
        assert host_inventory.collect_host_entries() == []

    def test_file_with_more_than_the_host_is_still_listed(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=f"Include {some_ssh_dir}/config.d/*.conf\n",
        )
        (some_ssh_dir / "config.d").mkdir()
        (some_ssh_dir / "config.d" / "one.conf").write_text("Host one\nHost two\n")
        host_entries = host_inventory.collect_host_entries()
        assert [_host_entry.settings.alias for _host_entry in host_entries] == ["one", "two"]
        assert host_entries[0].ssh_host is None
        assert host_entries[0].unread_reason is not None


class TestSameAnswerEverywhere:

    def test_adding_a_host_and_listing_it_name_the_same_missing_key(
        self,
        some_ssh_dir: Path,
    ) -> None:
        key_problem = ssh_keys.find_key_problem(some_ssh_dir / "id_ed25519_gone")
        assert key_problem is not None
        host_text = f"Host one\n    IdentityFile {some_ssh_dir}/id_ed25519_gone\n    IdentitiesOnly yes\n"
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=host_text,
        )
        assert collect_problems()["one"] == (key_problem,)
        ssh_host = host_from_text(host_text.replace("Host one", "Host two"))
        with pytest.raises(FileNotFoundError, match="does not exist") as error_info:
            ssh_config.add_host(ssh_host)
        assert str(error_info.value) == f"{key_problem}."


class TestUnreadHostFiles:

    def test_files_are_found_until_the_config_includes_them(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="",
        )
        (some_ssh_dir / "config.d").mkdir()
        host_path = some_ssh_dir / "config.d" / "one.conf"
        host_path.write_text("Host one\n")
        assert ssh_config.find_unread_host_paths() == [host_path]
        (some_ssh_dir / "config").write_text(f"{ssh_config.get_include_line()}\n")
        assert ssh_config.find_unread_host_paths() == []


## } U-TEST
