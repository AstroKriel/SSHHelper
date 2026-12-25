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
    host_import,
    host_settings,
    ssh_config,
)

##
## === EXAMPLES
##

## the kinds of hosts one config mixes: a gateway, hosts behind it, a 2FA login, and general settings at the end
SOME_CONFIG_TEXT = """\
# institute
Host portal
    HostName portal.example.org
    User some-user
    IdentityFile ~/.ssh/id_ed25519_portal
    IdentitiesOnly yes

Host inner inner-2
    User some-user
    IdentityFile ~/.ssh/id_ed25519_portal
    ProxyJump portal
    ForwardAgent yes
    LocalForward 8888 localhost:8888
    RemoteForward 9000 localhost:9000

# asks for a password and a code
Host cluster
    HostName cluster.example.org
    PreferredAuthentications keyboard-interactive,password
    ControlMaster auto
    ControlPath /tmp/%r@%h:%p
    ControlPersist 8h

Host *.example.org
    ForwardX11 yes

Host *
    ServerAliveInterval 60
    AddKeysToAgent yes
"""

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


def query_all_values() -> dict[str, host_settings.SettingValues]:
    return {
        _alias: host_settings.query_setting_values(
            alias=_alias,
            config_path=ssh_config.get_config_path(),
        )
        for _alias in [*sorted(ssh_config.get_aliases()), "some.example.org", "unnamed"]
    }


def import_all_hosts() -> Path:
    return host_import.apply_import_plan(host_import.make_import_plan())


def get_moved_aliases(
    import_plan: host_import.ImportPlan,
) -> list[str]:
    return [_ssh_host.alias for _ssh_host in import_plan.ssh_hosts]


##
## === TEST SUITE
##


class TestImport:

    def test_ssh_does_the_same_before_and_after(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=SOME_CONFIG_TEXT,
        )
        values_before = query_all_values()
        backup_path = import_all_hosts()
        assert query_all_values() == values_before
        assert backup_path.read_text() == SOME_CONFIG_TEXT
        host_file_names = sorted(_path.name for _path in (some_ssh_dir / "config.d").iterdir())
        assert host_file_names == ["cluster.conf", "inner-2.conf", "inner.conf", "portal.conf"]
        config_text = (some_ssh_dir / "config").read_text()
        assert config_text == (
            f"Include {some_ssh_dir}/config.d/*.conf\n\n"
            "Host *.example.org\n    ForwardX11 yes\n\n"
            "Host *\n    ServerAliveInterval 60\n    AddKeysToAgent yes\n"
        )

    def test_importing_again_finds_nothing(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=SOME_CONFIG_TEXT,
        )
        import_all_hosts()
        assert host_import.make_import_plan().ssh_hosts == ()

    def test_planning_changes_nothing(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=SOME_CONFIG_TEXT,
        )
        host_import.make_import_plan()
        assert [_path.name for _path in some_ssh_dir.iterdir()] == ["config"]
        assert (some_ssh_dir / "config").read_text() == SOME_CONFIG_TEXT

    def test_interrupted_import_can_be_finished(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=SOME_CONFIG_TEXT,
        )
        values_before = query_all_values()
        import_all_hosts()
        (some_ssh_dir / "config").write_text(SOME_CONFIG_TEXT)
        import_all_hosts()
        assert query_all_values() == values_before


class TestImport_HostsThatStay:

    def test_host_that_an_earlier_line_overrides(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Host *\n    User general\n\nHost one\n    User own\n\nHost two\n    Port 2222\n",
        )
        import_plan = host_import.make_import_plan()
        assert get_moved_aliases(import_plan) == ["two"]
        assert "`user`" in import_plan.kept_blocks[-1].reason

    def test_host_named_twice(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Host one\n    User own\n\nHost one two\n    Port 2222\n",
        )
        import_plan = host_import.make_import_plan()
        assert get_moved_aliases(import_plan) == []
        assert len(import_plan.kept_blocks) == 2

    def test_host_with_a_different_file_already(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Host one\n    User own\n",
        )
        (some_ssh_dir / "config.d").mkdir()
        (some_ssh_dir / "config.d" / "one.conf").write_text("Host one\n    User other\n")
        import_plan = host_import.make_import_plan()
        assert get_moved_aliases(import_plan) == []
        assert "already exists" in import_plan.kept_blocks[0].reason


class TestImport_Refusals:

    def test_unread_host_file_that_would_change_other_hosts(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Host one\n    User own\n",
        )
        (some_ssh_dir / "config.d").mkdir()
        (some_ssh_dir / "config.d" / "defaults.conf").write_text("Host *\n    Port 2222\n")
        assert get_moved_aliases(host_import.make_import_plan()) == []

    def test_linked_config(
        self,
        some_ssh_dir: Path,
        tmp_path: Path,
    ) -> None:
        some_ssh_dir.mkdir()
        (tmp_path / "tracked").write_text(SOME_CONFIG_TEXT)
        (some_ssh_dir / "config").symlink_to(tmp_path / "tracked")
        with pytest.raises(ValueError, match="is a link"):
            host_import.make_import_plan()

    def test_config_edited_after_the_plan(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=SOME_CONFIG_TEXT,
        )
        import_plan = host_import.make_import_plan()
        (some_ssh_dir / "config").write_text("Host new\n")
        with pytest.raises(ValueError, match="changed in the meantime"):
            host_import.apply_import_plan(import_plan)
        assert not (some_ssh_dir / "config.d").exists()


## } U-TEST
