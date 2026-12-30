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
    host_removal,
    ssh_config,
    ssh_keys,
)

##
## === EXAMPLES
##

GATEWAY_TEXT = "Host gateway\n    ## purpose: way into the institute\n    HostName gateway.example.org\n"
INNER_TEXT = "Host inner\n    ProxyJump some-user@gateway:2222\n"

##
## === HELPERS
##


def write_hosts(
    *,
    ssh_dir: Path,
    text_by_alias: dict[str, str],
    main_text: str = "",
) -> None:
    (ssh_dir / "config.d").mkdir(parents=True)
    (ssh_dir / "config").write_text(f"{ssh_config.get_include_line()}\n\n{main_text}")
    for alias, host_text in text_by_alias.items():
        (ssh_dir / "config.d" / f"{alias}.conf").write_text(host_text)


def remove_hosts(
    *aliases: str,
) -> host_removal.RemovalPlan:
    removal_plan = host_removal.make_removal_plan(
        aliases=aliases,
        reason="no longer used",
    )
    host_removal.apply_removal_plan(removal_plan)
    return removal_plan


def create_some_key(
    key_name: str,
) -> Path:
    ssh_key = ssh_keys.SSHKey(key_name=key_name)
    ssh_keys.create_key(
        ssh_key=ssh_key,
        purpose="some purpose",
        device="some-device",
        no_passphrase=True,
    )
    return ssh_key.private_key_path


##
## === TEST SUITE
##


class TestRemove:

    def test_settings_move_to_the_archive_with_the_date_and_reason(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={
                "gateway": GATEWAY_TEXT,
                "other": "Host other\n",
            },
        )
        config_text = (some_ssh_dir / "config").read_text()
        removal_plan = remove_hosts("gateway")
        archive_paths = list((some_ssh_dir / "archived").iterdir())
        assert archive_paths == [removal_plan.removed_hosts[0].archive_path]
        assert archive_paths[0].read_text() == (
            f"## removed: {removal_plan.removed_at:%Y-%m-%d}\n## reason: no longer used\n{GATEWAY_TEXT}"
        )
        assert (archive_paths[0].stat().st_mode & 0o777) == 0o600
        assert ((some_ssh_dir / "archived").stat().st_mode & 0o777) == 0o700
        assert ssh_config.get_aliases() == ["other"]
        assert (some_ssh_dir / "config").read_text() == config_text

    def test_archived_file_can_be_put_back(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
        )
        removed_host = remove_hosts("gateway").removed_hosts[0]
        removed_host.archive_path.rename(removed_host.host_path)
        ssh_host = ssh_config.read_host(alias="gateway")
        assert ssh_host is not None
        assert ssh_host.hostname == "gateway.example.org"
        assert ssh_host.purpose == "way into the institute"

    def test_planning_changes_nothing(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
        )
        host_removal.make_removal_plan(
            aliases=["gateway"],
            reason="no longer used",
        )
        assert not (some_ssh_dir / "archived").exists()
        assert ssh_config.get_aliases() == ["gateway"]

    def test_earlier_archive_of_the_same_alias_is_never_overwritten(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
        )
        removal_plan = host_removal.make_removal_plan(
            aliases=["gateway"],
            reason="no longer used",
        )
        archive_path = removal_plan.removed_hosts[0].archive_path
        archive_path.parent.mkdir()
        archive_path.write_text("earlier")
        with pytest.raises(FileExistsError):
            host_removal.apply_removal_plan(removal_plan)
        assert archive_path.read_text() == "earlier"
        assert ssh_config.get_aliases() == ["gateway"]


class TestRemove_Gateways:

    @pytest.mark.parametrize(
        "inner_text",
        [
            INNER_TEXT,
            "Host inner\n    ProxyJump first.example.org,gateway\n",
            "Host inner\n    ProxyCommand ssh -W %h:%p some-user@gateway\n",
        ],
    )
    def test_gateway_stays_while_a_host_connects_through_it(
        self,
        some_ssh_dir: Path,
        inner_text: str,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={
                "gateway": GATEWAY_TEXT,
                "inner": inner_text,
            },
        )
        with pytest.raises(ValueError, match="`inner` connects through `gateway`"):
            remove_hosts("gateway")
        assert ssh_config.get_aliases() == ["gateway", "inner"]
        assert not (some_ssh_dir / "archived").exists()

    @pytest.mark.parametrize("aliases", [("gateway", "inner"), ("inner", "gateway")])
    def test_both_can_go_together(
        self,
        some_ssh_dir: Path,
        aliases: tuple[str, ...],
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={
                "gateway": GATEWAY_TEXT,
                "inner": INNER_TEXT,
            },
        )
        remove_hosts(*aliases)
        assert ssh_config.get_aliases() == []
        assert len(list((some_ssh_dir / "archived").iterdir())) == 2

    def test_both_can_go_one_after_the_other(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={
                "gateway": GATEWAY_TEXT,
                "inner": INNER_TEXT,
            },
        )
        remove_hosts("inner")
        remove_hosts("gateway")
        assert ssh_config.get_aliases() == []

    @pytest.mark.parametrize("header", ["Host *.inside", "Host * !gateway", "Match host *.inside"])
    def test_gateway_of_a_pattern_stays(
        self,
        some_ssh_dir: Path,
        header: str,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
            main_text=f"{header}\n    ProxyJump gateway\n",
        )
        with pytest.raises(ValueError, match="the block `.*` in .*config connects through `gateway`"):
            remove_hosts("gateway")

    def test_similar_name_does_not_count(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={
                "gateway": GATEWAY_TEXT,
                "one": "Host one\n    ProxyJump gateway-2\n",
                "two": "Host two\n    ProxyCommand ssh -W %h:%p gateway.example.org\n",
            },
        )
        remove_hosts("gateway")
        assert ssh_config.get_aliases() == ["one", "two"]


class TestRemove_Refusals:

    def test_unknown_host(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
        )
        with pytest.raises(ValueError, match="host not found: `missing`"):
            remove_hosts("gateway", "missing")
        assert ssh_config.get_aliases() == ["gateway"]

    def test_host_in_the_main_config_is_sent_to_import_hosts(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={},
            main_text=GATEWAY_TEXT,
        )
        with pytest.raises(ValueError, match="import-hosts"):
            remove_hosts("gateway")
        assert ssh_config.get_aliases() == ["gateway"]

    def test_host_also_named_in_another_file(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={
                "gateway": GATEWAY_TEXT,
                "work": "Host gateway second\n    Port 2222\n",
            },
        )
        with pytest.raises(ValueError, match="also named in .*work.conf"):
            remove_hosts("gateway")

    def test_file_with_a_second_host(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": f"{GATEWAY_TEXT}Host second\n"},
        )
        with pytest.raises(ValueError, match="as one host"):
            remove_hosts("gateway")

    def test_archive_that_the_config_would_read(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
        )
        (some_ssh_dir / "config").write_text("Include */*.conf\n")
        with pytest.raises(ValueError, match="would stay active"):
            remove_hosts("gateway")
        assert ssh_config.get_aliases() == ["gateway"]

    def test_config_edited_after_the_plan(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
        )
        removal_plan = host_removal.make_removal_plan(
            aliases=["gateway"],
            reason="no longer used",
        )
        (some_ssh_dir / "config.d" / "inner.conf").write_text(INNER_TEXT)
        with pytest.raises(ValueError, match="`inner` connects through"):
            host_removal.apply_removal_plan(removal_plan)
        (some_ssh_dir / "config.d" / "inner.conf").unlink()
        (some_ssh_dir / "config.d" / "gateway.conf").write_text("Host gateway\n    Port 2222\n")
        with pytest.raises(ValueError, match="changed in the meantime"):
            host_removal.apply_removal_plan(removal_plan)
        assert not (some_ssh_dir / "archived").exists()

    def test_reason_over_two_lines(
        self,
        some_ssh_dir: Path,
    ) -> None:
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={"gateway": GATEWAY_TEXT},
        )
        with pytest.raises(ValueError, match="`reason` must be one line"):
            host_removal.make_removal_plan(
                aliases=["gateway"],
                reason="one\nHost two",
            )


class TestUnusedKeys:

    def test_only_keys_that_nothing_else_can_use_are_named_and_none_is_deleted(
        self,
        some_ssh_dir: Path,
    ) -> None:
        key_paths = {_key_name: create_some_key(_key_name) for _key_name in ("own", "shared", "general")}
        write_hosts(
            ssh_dir=some_ssh_dir,
            text_by_alias={
                "one": (
                    f"Host one\n    IdentityFile {key_paths['own']}\n    IdentityFile {key_paths['shared']}\n"
                    f"    IdentityFile {some_ssh_dir}/missing\n"
                ),
                "two": f"Host two\n    IdentityFile {key_paths['shared']}\n",
            },
            main_text=f"Host o* *.example.org\n    IdentityFile {key_paths['general']}\n",
        )
        removal_plan = remove_hosts("one")
        assert removal_plan.unused_key_paths == (key_paths["own"],)
        assert all(_key_path.is_file() for _key_path in key_paths.values())


## } U-TEST
