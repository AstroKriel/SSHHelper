## { U-TEST

##
## === DEPENDENCIES
##

## third-party
import pytest

## local
from ssh_helper.host_config import config_sections, host_options

##
## === EXAMPLES
##

SOME_CONFIG_TEXT = """\
# the whole file

ServerAliveInterval 60

# =======
# the big machine
Host big big-alias # needs the VPN
    User some-user
    # ForwardX11 yes
    ProxyJump gateway

# --- general ---

Match host *.org
\tUser other-user
Host *
  AddKeysToAgent yes"""

##
## === TEST SUITE
##


class TestSplitConfigText:

    @pytest.mark.parametrize(
        "config_text",
        [
            "",
            "\n\n",
            "# only a comment\n",
            "Host one\nHost two\n\n\nHost=three\n",
            SOME_CONFIG_TEXT,
        ],
    )
    def test_sections_join_into_the_same_text(
        self,
        config_text: str,
    ) -> None:
        sections = config_sections.split_config_text(config_text)
        assert "".join(_section.text for _section in sections) == config_text

    def test_block_has_its_own_comments_and_no_others(
        self,
    ) -> None:
        sections = config_sections.split_config_text(SOME_CONFIG_TEXT)
        block_texts = [_section.text for _section in sections if _section.header_line is not None]
        assert len(block_texts) == 3
        assert block_texts[0].startswith("# =======\n# the big machine\nHost big")
        assert block_texts[0].endswith("ProxyJump gateway\n\n")
        assert "# --- general ---\n\n" in [_section.text for _section in sections]


class TestReadHosts:

    def test_each_name_becomes_a_host_and_comments_become_notes(
        self,
    ) -> None:
        section = config_sections.split_config_text(SOME_CONFIG_TEXT)[1]
        ssh_hosts = config_sections.read_hosts(section)
        assert [_ssh_host.alias for _ssh_host in ssh_hosts] == ["big", "big-alias"]
        for ssh_host in ssh_hosts:
            assert ssh_host.user == "some-user"
            assert ssh_host.options == (host_options.Jump(via="gateway"),)
            assert ssh_host.notes == ("the big machine", "needs the VPN", "ForwardX11 yes")

    @pytest.mark.parametrize(
        ("config_text", "expected_reason"),
        [
            ("Host *\n", "pattern"),
            ("Host one !two\n", "pattern"),
            ("Host one\nInclude other\n", "Include"),
            ("Host one\nUser\n", "not an SSH setting"),
            ("Match host one\n", "only a `Host` block"),
        ],
    )
    def test_anything_else_is_refused_with_a_reason(
        self,
        config_text: str,
        expected_reason: str,
    ) -> None:
        section = config_sections.split_config_text(config_text)[0]
        with pytest.raises(ValueError, match=expected_reason):
            config_sections.read_hosts(section)


## } U-TEST
