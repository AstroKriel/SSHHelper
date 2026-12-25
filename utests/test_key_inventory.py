## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## local
from ssh_helper import key_inventory, ssh_keys

##
## === TEST SUITE
##


class TestCollectKeyEntries:

    def test_purpose_and_hosts_are_found(
        self,
        some_ssh_dir: Path,
    ) -> None:
        for key_name in ("used", "unused"):
            ssh_keys.create_key(
                ssh_key=ssh_keys.SSHKey(key_name=key_name),
                purpose="work from home",
                device="some-device",
                no_passphrase=True,
            )
        used_key_path = some_ssh_dir / "id_ed25519_used"
        missing_key_path = some_ssh_dir / "id_ed25519_missing"
        (some_ssh_dir / "config").write_text(
            f"Host one two\n    IdentityFile {used_key_path}\nHost three\n    IdentityFile {missing_key_path}\n",
        )
        key_entries = {
            _key_entry.private_key_path.name: _key_entry
            for _key_entry in key_inventory.collect_key_entries()
        }
        assert set(key_entries) == {"id_ed25519_used", "id_ed25519_unused", "id_ed25519_missing"}
        key_comment = key_entries["id_ed25519_used"].key_comment
        assert key_comment is not None
        assert key_comment.purpose == "work from home"
        assert key_comment.device == "some-device"
        assert key_entries["id_ed25519_used"].aliases == ["one", "two"]
        assert key_entries["id_ed25519_unused"].aliases == []
        missing_key_problem = key_entries["id_ed25519_missing"].problem
        assert missing_key_problem is not None
        assert "does not exist" in missing_key_problem

    def test_no_ssh_dir_gives_no_keys(
        self,
        some_ssh_dir: Path,
    ) -> None:
        assert not some_ssh_dir.exists()
        assert key_inventory.collect_key_entries() == []


## } U-TEST
