import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.serializers import (
    CandidateTokenInputSerializer,
    ConnectionDecisionSerializer,
    MessageInputSerializer,
    ProfileSummarySerializer,
)
from common.api import ActionConflict, AccountUnavailable
from common.pagination import ApiCursorPagination
from common.permissions import (
    ActiveAccountPermission,
    can_use_interactive_features,
    has_discovery_consent,
    require_interactive_account,
)
from common.services import accounts_are_blocked, lock_account_pair, record_audit
from common.throttles import ConnectionRequestThrottle, MessageThrottle, NetworkRateThrottle
from connections.models import Connection, ConnectionRequest, Message
from profiles.models import CandidateToken, Profile
from safety.models import Block


def profile_summary(account):
    try:
        return ProfileSummarySerializer(account.profile).data
    except Profile.DoesNotExist:
        return None


def connection_data(connection, viewer):
    other = connection.other_member(viewer.pk)
    return {
        "connectionId": str(connection.pk),
        "status": connection.status,
        "createdAt": connection.created_at.isoformat(),
        "profile": profile_summary(other),
    }


def request_data(connection_request, viewer):
    inbound = connection_request.recipient_id == viewer.pk
    other = connection_request.requester if inbound else connection_request.recipient
    return {
        "requestId": str(connection_request.pk),
        "direction": "INBOUND" if inbound else "OUTBOUND",
        "status": connection_request.status,
        "createdAt": connection_request.created_at.isoformat(),
        "expiresAt": connection_request.expires_at.isoformat(),
        "profile": profile_summary(other),
    }


class ConnectionRequestListCreateView(GenericAPIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]
    throttle_classes = [ConnectionRequestThrottle, NetworkRateThrottle]

    def get(self, request):
        ConnectionRequest.objects.filter(
            Q(requester_id=request.user.pk) | Q(recipient_id=request.user.pk),
            status=ConnectionRequest.Status.PENDING,
            expires_at__lte=timezone.now(),
        ).update(status=ConnectionRequest.Status.EXPIRED, updated_at=timezone.now())
        blocked_by_viewer = Block.objects.filter(blocker=request.user).values("blocked_id")
        blocked_viewer = Block.objects.filter(blocked=request.user).values("blocker_id")
        queryset = ConnectionRequest.objects.filter(
            Q(requester_id=request.user.pk) | Q(recipient_id=request.user.pk)
        ).exclude(
            Q(requester_id__in=blocked_by_viewer)
            | Q(requester_id__in=blocked_viewer)
            | Q(recipient_id__in=blocked_by_viewer)
            | Q(recipient_id__in=blocked_viewer)
        ).select_related("requester", "recipient").order_by("-created_at", "-id")
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response([request_data(item, request.user) for item in page])

    def post(self, request):
        serializer = CandidateTokenInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        candidate_token = serializer.validated_data["candidateToken"]
        require_interactive_account(request.user)

        digest = hashlib.sha256(candidate_token.encode("utf-8")).hexdigest()
        with transaction.atomic():
            token = CandidateToken.objects.select_for_update().filter(
                viewer=request.user,
                token_digest=digest,
                expires_at__gt=timezone.now(),
                used_at__isnull=True,
            ).first()
            if token is None:
                raise Http404

            locked_accounts = lock_account_pair(request.user.pk, token.candidate_id)
            requester = locked_accounts[request.user.pk]
            recipient = locked_accounts[token.candidate_id]
            require_interactive_account(requester)
            if (
                recipient.status != User.Status.ACTIVE
                or not can_use_interactive_features(recipient)
                or not recipient.profile.discoverable
                or not has_discovery_consent(recipient)
                or accounts_are_blocked(request.user.pk, recipient.pk)
            ):
                raise Http404
            already_connected = Connection.objects.filter(
                member_a_id=request.user.pk,
                member_b_id=recipient.pk,
                status=Connection.Status.ACTIVE,
            ).exists() or Connection.objects.filter(
                member_a_id=recipient.pk,
                member_b_id=request.user.pk,
                status=Connection.Status.ACTIVE,
            ).exists()
            if already_connected:
                raise ActionConflict("These accounts are already connected.")

            ConnectionRequest.objects.filter(
                requester_id=request.user.pk,
                recipient_id=recipient.pk,
                status=ConnectionRequest.Status.PENDING,
                expires_at__lte=timezone.now(),
            ).update(status=ConnectionRequest.Status.EXPIRED, updated_at=timezone.now())
            connection_request, created = ConnectionRequest.objects.get_or_create(
                requester=request.user,
                recipient=recipient,
                status=ConnectionRequest.Status.PENDING,
                defaults={
                    "expires_at": timezone.now() + timedelta(days=7),
                },
            )
            token.used_at = timezone.now()
            token.save(update_fields=("used_at",))
            if created:
                record_audit(
                    request.user,
                    "connection_request.created",
                    connection_request,
                    request,
                )
        return Response(
            {
                "requestId": str(connection_request.pk),
                "status": connection_request.status,
                "expiresAt": connection_request.expires_at.isoformat(),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ConnectionRequestDecisionView(APIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]

    def post(self, request, request_id):
        serializer = ConnectionDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        decision = serializer.validated_data["decision"]
        connection = None
        expired = False

        with transaction.atomic():
            requester_id = ConnectionRequest.objects.filter(
                pk=request_id,
                recipient_id=request.user.pk,
            ).values_list("requester_id", flat=True).first()
            if requester_id is None:
                raise Http404
            locked_accounts = lock_account_pair(request.user.pk, requester_id)
            recipient = locked_accounts[request.user.pk]
            requester = locked_accounts[requester_id]
            connection_request = get_object_or_404(
                ConnectionRequest.objects.select_for_update().select_related("requester", "recipient"),
                pk=request_id,
                recipient_id=recipient.pk,
            )
            if connection_request.status != ConnectionRequest.Status.PENDING:
                if (
                    decision == "ACCEPT"
                    and connection_request.status == ConnectionRequest.Status.ACCEPTED
                ):
                    connection = Connection.objects.filter(
                        member_a_id=min(str(requester.pk), str(recipient.pk)),
                        member_b_id=max(str(requester.pk), str(recipient.pk)),
                        status=Connection.Status.ACTIVE,
                    ).first()
                    if connection:
                        return Response(connection_data(connection, recipient))
                if decision == "DECLINE" and connection_request.status in (
                    ConnectionRequest.Status.DECLINED,
                    ConnectionRequest.Status.EXPIRED,
                ):
                    return Response({"requestId": str(connection_request.pk), "status": connection_request.status})
                raise ActionConflict("This request has already been decided.")

            if connection_request.expires_at <= timezone.now():
                connection_request.status = ConnectionRequest.Status.EXPIRED
                connection_request.save(update_fields=("status", "updated_at"))
                expired = True
            elif decision == "DECLINE":
                connection_request.status = ConnectionRequest.Status.DECLINED
                connection_request.save(update_fields=("status", "updated_at"))
                record_audit(recipient, "connection_request.declined", connection_request, request)
            else:
                require_interactive_account(recipient)
                if (
                    not can_use_interactive_features(requester)
                    or not requester.profile.discoverable
                    or not has_discovery_consent(requester)
                    or accounts_are_blocked(request.user.pk, requester.pk)
                ):
                    connection_request.status = ConnectionRequest.Status.DECLINED
                    connection_request.save(update_fields=("status", "updated_at"))
                    expired = True
                else:
                    first, second = sorted(
                        (requester, recipient),
                        key=lambda account: str(account.pk),
                    )
                    connection, _ = Connection.objects.get_or_create(
                        member_a=first,
                        member_b=second,
                        status=Connection.Status.ACTIVE,
                    )
                    connection_request.status = ConnectionRequest.Status.ACCEPTED
                    connection_request.save(update_fields=("status", "updated_at"))
                    record_audit(recipient, "connection_request.accepted", connection_request, request)
                    record_audit(recipient, "connection.created", connection, request)

        if expired:
            raise ActionConflict("This request is expired or no longer eligible.")
        if decision == "DECLINE":
            return Response({"requestId": str(connection_request.pk), "status": connection_request.status})
        return Response(connection_data(connection, recipient))


class ConnectionListView(GenericAPIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]
    pagination_class = ApiCursorPagination

    def get(self, request):
        blocked_by_viewer = Block.objects.filter(blocker=request.user).values("blocked_id")
        blocked_viewer = Block.objects.filter(blocked=request.user).values("blocker_id")
        queryset = Connection.objects.filter(
            Q(member_a_id=request.user.pk) | Q(member_b_id=request.user.pk)
        ).exclude(
            Q(member_a_id__in=blocked_by_viewer)
            | Q(member_a_id__in=blocked_viewer)
            | Q(member_b_id__in=blocked_by_viewer)
            | Q(member_b_id__in=blocked_viewer)
        ).select_related("member_a__profile", "member_b__profile").order_by("-created_at", "-id")
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response([connection_data(item, request.user) for item in page])


class ConnectionCloseView(APIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]

    def post(self, request, connection_id):
        with transaction.atomic():
            connection = get_object_or_404(
                Connection.objects.select_for_update().filter(
                    Q(member_a=request.user) | Q(member_b=request.user)
                ),
                pk=connection_id,
            )
            if connection.status == Connection.Status.ACTIVE:
                connection.status = Connection.Status.CLOSED
                connection.closed_at = timezone.now()
                connection.save(update_fields=("status", "closed_at"))
                record_audit(request.user, "connection.closed", connection, request)
        return Response({"connectionId": str(connection.pk), "status": connection.status})


class ConnectionMessageListCreateView(GenericAPIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]
    throttle_classes = [MessageThrottle, NetworkRateThrottle]
    pagination_class = ApiCursorPagination
    serializer_class = MessageInputSerializer

    def get(self, request, connection_id):
        connection = self._authorized_connection(connection_id, request.user)
        queryset = Message.objects.filter(connection=connection).select_related("sender").order_by(
            "-created_at", "-id"
        )
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response([self._message_data(item, request.user) for item in page])

    def post(self, request, connection_id):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            connection = self._authorized_connection(
                connection_id, request.user, require_active=True, lock=True
            )
            other = connection.other_member(request.user.pk)
            if not can_use_interactive_features(other) or accounts_are_blocked(request.user.pk, other.pk):
                raise AccountUnavailable("This connection is no longer available.")
            message, created = Message.objects.get_or_create(
                connection=connection,
                sender=request.user,
                client_message_id=serializer.validated_data["client_message_id"],
                defaults={"body": serializer.validated_data["body"]},
            )
            if not created and message.body != serializer.validated_data["body"]:
                raise ActionConflict("The client message ID was already used for a different message.")
            if created:
                record_audit(request.user, "message.created", message, request)
        return Response(
            self._message_data(message, request.user),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @staticmethod
    def _authorized_connection(connection_id, viewer, require_active=False, lock=False):
        queryset = Connection.objects.select_related("member_a", "member_b").filter(
            Q(member_a=viewer) | Q(member_b=viewer)
        )
        if require_active:
            queryset = queryset.filter(status=Connection.Status.ACTIVE)
        if lock:
            queryset = queryset.select_for_update(of=("self",))
        connection = get_object_or_404(queryset, pk=connection_id)
        if accounts_are_blocked(viewer.pk, connection.other_member(viewer.pk).pk):
            raise Http404
        other = connection.other_member(viewer.pk)
        if not can_use_interactive_features(viewer) or not can_use_interactive_features(other):
            raise Http404
        return connection

    @staticmethod
    def _message_data(message, viewer):
        return {
            "messageId": str(message.pk),
            "clientMessageId": str(message.client_message_id),
            "senderIsViewer": message.sender_id == viewer.pk,
            "body": message.body,
            "createdAt": message.created_at.isoformat(),
        }
