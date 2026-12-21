from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle


class NetworkRateThrottle(SimpleRateThrottle):
    scope = "network"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class DiscoveryThrottle(ScopedRateThrottle):
    scope = "discovery"


class MessageThrottle(ScopedRateThrottle):
    scope = "messages"


class DataExportThrottle(ScopedRateThrottle):
    scope = "exports"


class ConnectionRequestThrottle(ScopedRateThrottle):
    scope = "connection_requests"


class SafetyReportThrottle(ScopedRateThrottle):
    scope = "safety_reports"


class BlockThrottle(ScopedRateThrottle):
    scope = "blocks"
