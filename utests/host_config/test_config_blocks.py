## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import subprocess
from collections.abc import Callable
from pathlib import Path

## third-party
import pytest

## local
from ssh_helper import ssh_keys
from ssh_helper.host_config import (
    config_blocks,
    config_settings,
    host_options,
    login_methods,
)

##
## === HELPERS
##

FULL_HOST = config_blocks.SSHHost(
    alias="cluster",
    hostname="login.cluster.example.org",
    user="some-user",
    login=login_methods.KeyLogin(ssh_key=ssh_keys.SSHKey(key_name="cluster")),
    options=(
        host_options.Jump(via="gateway"),
        host_options.PortForward(
            local_port=8888,
            remote_port=8888,
        ),
        host_options.PortForward(
            local_port=9000,
            remote_port=80,
            remote_host="node-1",
        ),
        host_options.SharedLogin(keep_for="8h"),
        host_options.KeepAlive(
            interval_seconds=60,
            max_missed=3,
        ),
        host_options.AgentForwarding(),
        host_options.RawSetting(
            keyword="SetEnv",
            value_text='GREETING="hello # there"',
        ),
    ),
    purpose="runs the big simulations",
    notes=("needs the VPN", "purpose: not a label here"),
)

## hosts as written by hand, each with something that is easy to lose
HAND_WRITTEN_TEXTS = [
    "Host github.com\n    User git\n    IdentityFile ~/.ssh/id_ed25519_github\n    IdentitiesOnly yes\n",
    "Host one\n    PreferredAuthentications keyboard-interactive\n    ControlMaster auto\n"
    "    ControlPath ~/.ssh/ctrl/%r@%h:%p\n    ControlPersist 8h\n",
    "Host one\n    PreferredAuthentications keyboard-interactive,password\n    ProxyJump two\n",
    "Host one\n    PreferredAuthentications publickey,password\n",
    "Host one\n    IdentityFile ~/.ssh/id_ed25519_one\n",
    "Host one\n    IdentityFile ~/.ssh/id_rsa\n    IdentitiesOnly yes\n",
    "Host one\n    IdentityFile ~/.ssh/a\n    IdentityFile ~/.ssh/b\n    IdentitiesOnly yes\n",
    "Host one\n    ProxyCommand nc %h %p\n    ProxyJump two\n",
    "Host one\n    ProxyJump two,three\n",
    "Host one\n    ProxyJump none\n",
    "Host one\n    ForwardAgent no\n    ForwardAgent yes\n",
    "Host one\n    ControlMaster auto\n    ControlPath /tmp/%C\n    ControlPersist 8h\n",
    "Host one\n    ServerAliveInterval 1m\n    ServerAliveCountMax 2\n",
    "Host one\n    ServerAliveCountMax 2\n",
    "Host one\n    ServerAliveInterval 0\n",
    "Host one\n    ServerAliveInterval 60\n    ServerAliveCountMax 0\n",
    "Host one\n    LocalForward 127.0.0.1:8888 localhost:8888\n    LocalForward 99 localhost:99\n",
    "Host one\n    HostName %h.example.org\n    port=2222\n    Port 22\n",
    "Host one\n    User=me  # not root\n",
    "Host *\n    AddKeysToAgent yes\n    HashKnownHosts yes\n    ServerAliveInterval 60\n",
]


def query_settings(
    *,
    config_text: str,
    config_path: Path,
) -> list[str]:
    """Return every setting `ssh` would use, in order; only forwarded ports are sorted, since their order means nothing."""
    config_path.write_text(config_text)
    result = subprocess.run(
        ["ssh", "-F", str(config_path), "-G", config_text.split()[1].replace("*", "any")],
        capture_output=True,
        text=True,
        check=True,
    )
    setting_lines = result.stdout.splitlines()
    port_lines = [_line for _line in setting_lines if _line.startswith("localforward ")]
    other_lines = [_line for _line in setting_lines if not _line.startswith("localforward ")]
    return [*other_lines, *sorted(port_lines)]


##
## === TEST SUITE
##


class TestParseConfigBlock:

    def test_full_host_is_read_back_equal(
        self,
    ) -> None:
        assert config_blocks.parse_config_block(FULL_HOST.config_text) == FULL_HOST

    @pytest.mark.parametrize("config_text", HAND_WRITTEN_TEXTS)
    def test_ssh_does_the_same_after_rewriting(
        self,
        config_text: str,
        tmp_path: Path,
    ) -> None:
        config_block = config_blocks.parse_config_block(config_text)
        settings_before = query_settings(
            config_text=config_text,
            config_path=tmp_path / "before",
        )
        settings_after = query_settings(
            config_text=config_block.config_text,
            config_path=tmp_path / "after",
        )
        assert settings_after == settings_before
        assert config_blocks.parse_config_block(config_block.config_text) == config_block

    def test_known_settings_get_their_class(
        self,
    ) -> None:
        github_host = config_blocks.parse_config_block(HAND_WRITTEN_TEXTS[0])
        assert github_host == config_blocks.SSHHost(
            alias="github.com",
            user="git",
            login=login_methods.KeyLogin(ssh_key=ssh_keys.SSHKey(key_name="github")),
        )
        gateway_host = config_blocks.parse_config_block(HAND_WRITTEN_TEXTS[1])
        assert gateway_host == config_blocks.SSHHost(
            alias="one",
            login=login_methods.InteractiveLogin(methods=(login_methods.InteractiveMethod.TWO_FACTOR,)),
            options=(host_options.SharedLogin(keep_for="8h"),),
        )

    def test_comments_written_by_hand_become_notes(
        self,
    ) -> None:
        config_block = config_blocks.parse_config_block("# ask Sam for access\nHost one\n    ## purpose: tests\n")
        assert config_block == config_blocks.SSHHost(
            alias="one",
            purpose="tests",
            notes=("ask Sam for access",),
        )

    @pytest.mark.parametrize(
        "config_text",
        [
            "",
            "User me\n",
            "User me\nHost one\n",
            "Host one two\n",
            "Host one\nHost two\n",
            "Match host one\n",
            "Host one\n    Include more\n",
            "Host one\n    Compression\n",
        ],
    )
    def test_anything_but_one_block_is_refused(
        self,
        config_text: str,
    ) -> None:
        with pytest.raises(ValueError):
            config_blocks.parse_config_block(config_text)


class TestSSHHost_Validation:

    @pytest.mark.parametrize("alias", ["", "-Fbad", "two words", "star*", "a\nb", "../up"])
    def test_invalid_alias_is_refused(
        self,
        alias: str,
    ) -> None:
        with pytest.raises(ValueError, match="alias"):
            config_blocks.SSHHost(alias=alias)

    @pytest.mark.parametrize("param_name", ["hostname", "user", "purpose"])
    def test_value_cannot_add_a_config_line(
        self,
        param_name: str,
    ) -> None:
        with pytest.raises(ValueError, match=param_name):
            config_blocks.SSHHost(
                alias="one",
                **{param_name: "value\n    ForwardAgent yes"},  # pyright: ignore[reportArgumentType]
            )
        with pytest.raises(ValueError, match="notes"):
            config_blocks.SSHHost(
                alias="one",
                notes=("value\n    ForwardAgent yes",),
            )
        with pytest.raises(ValueError, match="value_text"):
            host_options.RawSetting(
                keyword="Port",
                value_text="22\n    ForwardAgent yes",
            )

    def test_second_jump_is_refused(
        self,
    ) -> None:
        with pytest.raises(ValueError, match="at most one `Jump`"):
            config_blocks.SSHHost(
                alias="one",
                options=(host_options.Jump(via="two"), host_options.Jump(via="three")),
            )

    @pytest.mark.parametrize(
        ("param_name", "wrong_value"),
        [
            ("alias", 1),
            ("hostname", 1),
            ("user", 1),
            ("login", "some-key"),
            ("purpose", 1),
            ("options", [host_options.Jump(via="two")]),
            ("options", ("two",)),
            ("notes", "needs the VPN"),
            ("notes", (1,)),
        ],
    )
    def test_wrong_type_is_refused_by_name(
        self,
        param_name: str,
        wrong_value: object,
    ) -> None:
        with pytest.raises(TypeError, match=f"SSHHost.{param_name}"):
            config_blocks.SSHHost(**{"alias": "one", param_name: wrong_value})  # pyright: ignore[reportArgumentType]


class TestConfigSetting_Validation:

    @pytest.mark.parametrize(
        ("setting_type", "params", "param_name"),
        [
            (host_options.Jump, {"via": 1}, "via"),
            (host_options.SharedLogin, {"keep_for": 8}, "keep_for"),
            (host_options.KeepAlive, {"interval_seconds": 1.5}, "interval_seconds"),
            (host_options.KeepAlive, {"interval_seconds": True}, "interval_seconds"),
            (host_options.KeepAlive, {"interval_seconds": 60, "max_missed": "3"}, "max_missed"),
            (host_options.PortForward, {"local_port": 8080.0, "remote_port": 80}, "local_port"),
            (host_options.PortForward, {"local_port": 8080, "remote_port": "80"}, "remote_port"),
            (host_options.PortForward, {"local_port": 8080, "remote_port": 80, "remote_host": 1}, "remote_host"),
            (host_options.RawSetting, {"keyword": 1, "value_text": "22"}, "keyword"),
            (host_options.RawSetting, {"keyword": "Port", "value_text": 22}, "value_text"),
            (login_methods.KeyLogin, {"ssh_key": "some-key"}, "ssh_key"),
            (login_methods.InteractiveLogin, {"methods": ("password",)}, "methods"),
        ],
    )
    def test_wrong_type_is_refused_by_name(
        self,
        setting_type: Callable[..., config_settings.ConfigSetting],
        params: dict[str, object],
        param_name: str,
    ) -> None:
        with pytest.raises(TypeError, match=param_name):
            setting_type(**params)

    @pytest.mark.parametrize(
        ("setting_type", "params", "param_name"),
        [
            (host_options.KeepAlive, {"interval_seconds": 0}, "interval_seconds"),
            (host_options.KeepAlive, {"interval_seconds": 60, "max_missed": 0}, "max_missed"),
            (host_options.PortForward, {"local_port": 0, "remote_port": 80}, "port"),
            (host_options.PortForward, {"local_port": 8080, "remote_port": 65536}, "port"),
            (host_options.RawSetting, {"keyword": "Port", "value_text": " "}, "value_text"),
        ],
    )
    def test_value_out_of_range_is_refused(
        self,
        setting_type: Callable[..., config_settings.ConfigSetting],
        params: dict[str, object],
        param_name: str,
    ) -> None:
        with pytest.raises(ValueError, match=param_name):
            setting_type(**params)

    @pytest.mark.parametrize(
        "setting_text",
        [
            "ServerAliveInterval 0",
            "ServerAliveInterval 1.5",
            "LocalForward 0 localhost:80",
            f"LocalForward {10**400} localhost:80",
        ],
    )
    def test_unusable_value_in_a_file_is_kept_as_written(
        self,
        setting_text: str,
    ) -> None:
        keyword, value_text = setting_text.split(maxsplit=1)
        config_block = config_blocks.parse_config_block(f"Host one\n    {setting_text}\n")
        assert config_block.options == (
            host_options.RawSetting(
                keyword=keyword,
                value_text=value_text,
            ),
        )


## } U-TEST
