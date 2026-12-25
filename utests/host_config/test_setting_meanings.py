## { U-TEST

##
## === DEPENDENCIES
##

## local
from ssh_helper.host_config import setting_meanings

##
## === TEST SUITE
##


class TestGetSettingMeaning:

    def test_known_and_unknown_settings(
        self,
    ) -> None:
        assert setting_meanings.get_setting_meaning(keyword="proxyjump").name == "ProxyJump"
        assert "man ssh_config" in setting_meanings.get_setting_meaning(keyword="unheardof").meaning


## } U-TEST
