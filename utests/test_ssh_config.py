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
    host_settings,
    ssh_config,
    ssh_keys,
)
from ssh_helper.host_config import (
    config_blocks,
    host_options,
    login_methods,
)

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


def create_some_key() -> ssh_keys.SSHKey:
    ssh_key = ssh_keys.SSHKey(key_name="some-key")
    ssh_keys.create_key(
        ssh_key=ssh_key,
        purpose="some purpose",
        device="some-device",
        no_passphrase=True,
    )
    return ssh_key


def make_host(
    *,
    alias: str,
    ssh_key: ssh_keys.SSHKey | None = None,
    options: tuple[host_options.HostOption, ...] = (),
) -> config_blocks.SSHHost:
    if ssh_key is None:
        login = None
    else:
        login = login_methods.KeyLogin(ssh_key=ssh_key)
    return config_blocks.SSHHost(
        alias=alias,
        hostname=f"{alias}.example.org",
        user="some-user",
        login=login,
        options=options,
    )


##
## === TEST SUITE
##


class TestGetAliases:

    def test_patterns_are_left_out_and_includes_are_read(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Include extra/*.conf\nHost one two *.org !not\nHost=three # comment\nHost *\n",
        )
        (some_ssh_dir / "extra").mkdir()
        (some_ssh_dir / "extra" / "a.conf").write_text("Host included\n")
        assert ssh_config.get_aliases() == ["included", "one", "two", "three"]

    def test_config_that_includes_itself_ends(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Host one\nInclude config\n",
        )
        assert ssh_config.get_aliases() == ["one"]


class TestAddHost:

    def test_ssh_uses_the_new_hosts(
        self,
        some_ssh_dir: Path,
    ) -> None:
        ssh_key = create_some_key()
        ssh_config.add_host(make_host(alias="gateway", ssh_key=ssh_key))
        ssh_config.add_host(
            make_host(
                alias="inner",
                ssh_key=ssh_key,
                options=(host_options.Jump(via="gateway"),),
            ),
        )
        settings = host_settings.query_host_settings(alias="inner")
        assert settings.hostname == "inner.example.org"
        assert settings.user == "some-user"
        assert settings.changed_values["proxyjump"] == ["gateway"]
        assert settings.changed_values["identitiesonly"] == ["yes"]
        assert settings.changed_values["identityfile"] == [str(ssh_key.private_key_path)]
        config_text = (some_ssh_dir / "config").read_text()
        assert config_text.count("Include") == 1

    def test_host_is_added_to_the_key_record(
        self,
        some_ssh_dir: Path,
    ) -> None:
        ssh_host = make_host(
            alias="some-host",
            ssh_key=create_some_key(),
        )
        ssh_config.add_host(ssh_host)
        record_paths = list((some_ssh_dir / "records").glob("*.txt"))
        assert len(record_paths) == 1
        assert ssh_host.config_text in record_paths[0].read_text()

    def test_folder_for_shared_logins_is_created(
        self,
        some_ssh_dir: Path,
    ) -> None:
        ssh_config.add_host(
            make_host(
                alias="some-host",
                options=(host_options.SharedLogin(keep_for="8h"),),
            ),
        )
        assert (some_ssh_dir / "ctrl").is_dir()

    def test_existing_config_is_kept_and_backed_up(
        self,
        some_ssh_dir: Path,
    ) -> None:
        config_text = "## my notes\nHost old\n    User me\n\nHost *\n    User fallback\n"
        write_config(
            ssh_dir=some_ssh_dir,
            config_text=config_text,
        )
        ssh_config.add_host(make_host(alias="some-host"))
        assert (some_ssh_dir / "config").read_text().endswith(config_text)
        assert (some_ssh_dir / "config.before-ssh_helper").read_text() == config_text
        assert ((some_ssh_dir / "config").stat().st_mode & 0o777) == 0o600
        assert host_settings.query_host_settings(alias="some-host").user == "some-user"
        assert host_settings.query_host_settings(alias="old").user == "me"

    def test_include_inside_a_host_block_does_not_count(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Host old\n    Include config.d/*.conf\n",
        )
        ssh_config.add_host(make_host(alias="some-host"))
        assert host_settings.query_host_settings(alias="some-host").user == "some-user"

    def test_linked_config_is_never_rewritten(
        self,
        some_ssh_dir: Path,
        tmp_path: Path,
    ) -> None:
        linked_path = tmp_path / "tracked-config"
        linked_path.write_text("Host old\n")
        some_ssh_dir.mkdir()
        (some_ssh_dir / "config").symlink_to(linked_path)
        with pytest.raises(ValueError, match="is a link"):
            ssh_config.add_host(make_host(alias="some-host"))
        assert linked_path.read_text() == "Host old\n"
        assert not (some_ssh_dir / "config.d").exists()

    def test_known_alias_is_refused(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_config(
            ssh_dir=some_ssh_dir,
            config_text="Host some-host\n",
        )
        with pytest.raises(FileExistsError):
            ssh_config.add_host(make_host(alias="some-host"))

    @pytest.mark.usefixtures("some_ssh_dir")
    def test_missing_key_and_jump_host_are_refused(
        self,
    ) -> None:
        with pytest.raises(FileNotFoundError):
            ssh_config.add_host(
                make_host(
                    alias="some-host",
                    ssh_key=ssh_keys.SSHKey(key_name="missing"),
                ),
            )
        with pytest.raises(ValueError, match="no host named `missing`"):
            ssh_config.add_host(
                make_host(
                    alias="some-host",
                    options=(host_options.Jump(via="missing"),),
                ),
            )


class TestReadHost:

    @pytest.mark.usefixtures("some_ssh_dir")
    def test_added_host_is_read_back(
        self,
    ) -> None:
        ssh_host = make_host(
            alias="some-host",
            ssh_key=create_some_key(),
        )
        assert ssh_config.read_host(alias="some-host") is None
        ssh_config.add_host(ssh_host)
        assert ssh_config.read_host(alias="some-host") == ssh_host

    def test_file_of_another_host_is_refused(
        self,
        some_ssh_dir: Path,
    ) -> None:
        (some_ssh_dir / "config.d").mkdir(parents=True)
        (some_ssh_dir / "config.d" / "one.conf").write_text("Host two\n")
        with pytest.raises(ValueError, match="describes `two`"):
            ssh_config.read_host(alias="one")


## } U-TEST
