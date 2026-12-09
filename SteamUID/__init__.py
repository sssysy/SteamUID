from gsuid_core.sv import Plugins

from .utils.launch import register_launch_hooks
from .utils.register import register_backup_hints

Plugins(
    name="SteamUID",
    force_prefix=["steam"],
    allow_empty_prefix=False,
)

register_backup_hints()
register_launch_hooks()
