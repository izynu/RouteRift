"""RouteRift — interactive Tor network and circuit controller.

Shift Circuits. Control Routes.
"""

__version__ = "1.0.0"
__app_name__ = "RouteRift"
__tagline__ = "Shift Circuits. Control Routes."

DEFAULT_PATHS = {
    "config_dir": "/etc/routerift",
    "data_dir": "/var/lib/routerift",
    "log_dir": "/var/log/routerift",
    "backup_dir": "/var/backups/routerift",
    "bin": "/usr/local/bin/routerift",
    "torrc_dropin": "/etc/tor/torrc.d/routerift.conf",
}

DEFAULT_ENDPOINTS = {
    "control_port": 9051,
    "socks_port": 9050,
    "trans_port": 9040,
    "dns_port": 5353,
}
