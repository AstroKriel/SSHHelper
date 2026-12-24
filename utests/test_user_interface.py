## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import inspect
import os
import subprocess
import sys
from pathlib import Path

## local
from ssh_helper import user_interface

##
## === TEST SUITE
##


class TestCommandTable_Signatures:

    def test_every_cmd_fn_takes_exactly_its_args_by_keyword(
        self,
    ) -> None:
        for cmd in user_interface.COMMAND_LINE_TOOL.all_cmds:
            fn_params = inspect.signature(cmd.fn).parameters.values()
            fn_param_names = {_fn_param.name for _fn_param in fn_params}
            arg_param_names = {_arg.param_name for _arg in cmd.args}
            assert fn_param_names == arg_param_names, cmd.name
            for fn_param in fn_params:
                assert fn_param.kind is inspect.Parameter.KEYWORD_ONLY, f"{cmd.name}: {fn_param.name}"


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
