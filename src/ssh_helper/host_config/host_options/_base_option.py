## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from abc import ABC

## local
from ssh_helper.host_config import config_settings

##
## === BASE OPTION
##


class HostOption(config_settings.ConfigSetting, ABC):
    """What a connection does beyond logging in; a block can have any number, in any mix."""


## } MODULE
