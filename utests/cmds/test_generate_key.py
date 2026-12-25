## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import os
import subprocess
import sys
from pathlib import Path

##
## === TEST SUITE
##


class TestGenerateKey:

    def test_dry_run_creates_nothing_and_ends_well(
        self,
        tmp_path: Path,
    ) -> None:
        ## a process of its own, since huginn keeps the dry-run flag for as long as the process runs
        cmd_dry_run = [
            sys.executable,
            "-c",
            "from ssh_helper import user_interface; user_interface.main()",
            "--dry-run",
            "generate-key",
            "--name",
            "some-key",
            "--purpose",
            "some purpose",
            "--device",
            "some-device",
            "--no-passphrase",
        ]
        result = subprocess.run(
            cmd_dry_run,
            capture_output=True,
            text=True,
            env={**os.environ, "HOME": str(tmp_path)},
        )
        assert result.returncode == 0, result.stderr
        assert not (tmp_path / ".ssh").exists()


## } U-TEST
