## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## third-party
import pytest

## local
from ssh_helper import host_settings

##
## === TEST SUITE
##


class TestQueryHostSettings:

    def test_only_changed_settings_are_returned(
        self,
        some_ssh_dir: Path,
    ) -> None:
        some_ssh_dir.mkdir()
        (some_ssh_dir / "config").write_text(
            "Host some-host\n    ForwardAgent no\n    LocalForward 8888 localhost:8888\n"
            "    LocalForward 9999 localhost:9999\nHost *\n    ServerAliveInterval 60\n",
        )
        settings = host_settings.query_host_settings(alias="some-host")
        assert settings.changed_values == {
            "serveraliveinterval": ["60"],
            "localforward": ["8888 [localhost]:8888", "9999 [localhost]:9999"],
        }

    def test_broken_config_is_reported(
        self,
        some_ssh_dir: Path,
    ) -> None:
        some_ssh_dir.mkdir()
        (some_ssh_dir / "config").write_text("NotASetting yes\n")
        with pytest.raises(ValueError, match="(?i)notasetting"):
            host_settings.query_host_settings(alias="some-host")


class TestQueryValuesFromElsewhere:

    def test_general_and_overridden_settings_are_returned(
        self,
        some_ssh_dir: Path,
    ) -> None:
        some_ssh_dir.mkdir()
        host_path = some_ssh_dir / "some-host.conf"
        host_path.write_text("Host some-host\n    ProxyJump gateway\n    ServerAliveInterval 60\n")
        (some_ssh_dir / "config").write_text(
            f"Host *\n    ServerAliveInterval 30\nHost *\n    Include {host_path}\n    AddKeysToAgent yes\n",
        )
        other_values = host_settings.query_values_from_elsewhere(
            settings=host_settings.query_host_settings(alias="some-host"),
            host_path=host_path,
        )
        assert set(other_values) == {"serveraliveinterval", "addkeystoagent"}
        assert other_values["serveraliveinterval"] == ["30"]


## } U-TEST
