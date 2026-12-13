"""Network package facade."""

from routerift.network.dns import DnsProbe, probe as dns_probe, summarize as dns_summary
from routerift.network.firewall import (
    Firewall,
    FirewallError,
    FirewallUnavailable,
    RoutingProfile,
    nft_available,
    table_exists,
)
from routerift.network.ipv6 import Ipv6Probe, probe_egress as ipv6_probe, summarize as ipv6_summary
from routerift.network.routing import (
    NetworkManager,
    RoutingError,
    RoutingState,
    RoutingStatus,
    build_profile,
    read_sysctl,
)

__all__ = [
    "DnsProbe",
    "dns_probe",
    "dns_summary",
    "Firewall",
    "FirewallError",
    "FirewallUnavailable",
    "RoutingProfile",
    "nft_available",
    "table_exists",
    "Ipv6Probe",
    "ipv6_probe",
    "ipv6_summary",
    "NetworkManager",
    "RoutingError",
    "RoutingState",
    "RoutingStatus",
    "build_profile",
    "read_sysctl",
]
