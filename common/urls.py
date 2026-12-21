from django.urls import include, path

from accounts.views import DataExportView, MeView, TermsConsentView, VerificationSessionView
from connections.views import (
    ConnectionCloseView,
    ConnectionListView,
    ConnectionMessageListCreateView,
    ConnectionRequestDecisionView,
    ConnectionRequestListCreateView,
)
from profiles.views import DiscoveryView, ProfileView
from safety.views import BlockCreateView, ReportCreateView

urlpatterns = [
    path("me", MeView.as_view(), name="me"),
    path("me/export", DataExportView.as_view(), name="me-export"),
    path("me/terms-consent", TermsConsentView.as_view(), name="terms-consent"),
    path("me/verification-session", VerificationSessionView.as_view(), name="verification-session"),
    path("me/profile", ProfileView.as_view(), name="profile"),
    path("discovery", DiscoveryView.as_view(), name="discovery"),
    path("connection-requests", ConnectionRequestListCreateView.as_view(), name="connection-requests"),
    path(
        "connection-requests/<uuid:request_id>/decision",
        ConnectionRequestDecisionView.as_view(),
        name="connection-request-decision",
    ),
    path("connections", ConnectionListView.as_view(), name="connections"),
    path(
        "connections/<uuid:connection_id>/close",
        ConnectionCloseView.as_view(),
        name="connection-close",
    ),
    path(
        "connections/<uuid:connection_id>/messages",
        ConnectionMessageListCreateView.as_view(),
        name="connection-messages",
    ),
    path("safety/blocks", BlockCreateView.as_view(), name="safety-blocks"),
    path("safety/reports", ReportCreateView.as_view(), name="safety-reports"),
]
