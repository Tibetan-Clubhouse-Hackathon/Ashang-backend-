import hashlib

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.serializers import ContextInputSerializer, ReportInputSerializer
from common.api import AccountUnavailable
from common.permissions import ActiveAccountPermission
from common.services import lock_account_pair, record_audit
from common.throttles import BlockThrottle, NetworkRateThrottle, SafetyReportThrottle
from connections.models import Connection, ConnectionRequest
from profiles.models import CandidateToken
from safety.models import Block, Report


def interaction_target(viewer, context):
    if "targetCandidateToken" in context:
        digest = hashlib.sha256(context["targetCandidateToken"].encode("utf-8")).hexdigest()
        token = CandidateToken.objects.filter(
            viewer=viewer,
            token_digest=digest,
            expires_at__gt=timezone.now(),
        ).select_related("candidate").first()
        if token is None:
            raise Http404
        return token.candidate

    if "connectionId" in context:
        connection = Connection.objects.filter(
            Q(member_a=viewer) | Q(member_b=viewer),
            pk=context["connectionId"],
        ).first()
        target = connection.other_member(viewer.pk) if connection else None
        if target is None:
            raise Http404
        return target

    connection_request = ConnectionRequest.objects.filter(
        Q(requester=viewer) | Q(recipient=viewer),
        pk=context["requestId"],
    ).first()
    if connection_request is None:
        raise Http404
    return connection_request.recipient if connection_request.requester_id == viewer.pk else connection_request.requester


class BlockCreateView(APIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]
    throttle_classes = [BlockThrottle, NetworkRateThrottle]

    def post(self, request):
        serializer = ContextInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = interaction_target(request.user, serializer.validated_data)
        if target.pk == request.user.pk:
            raise serializers.ValidationError("An account cannot block itself.")

        with transaction.atomic():
            locked_accounts = lock_account_pair(request.user.pk, target.pk)
            blocker = locked_accounts[request.user.pk]
            target = locked_accounts[target.pk]
            if blocker.status != blocker.Status.ACTIVE:
                raise AccountUnavailable()
            block, created = Block.objects.get_or_create(blocker=blocker, blocked=target)
            Connection.objects.filter(
                member_a_id=request.user.pk,
                member_b_id=target.pk,
                status=Connection.Status.ACTIVE,
            ).update(status=Connection.Status.CLOSED, closed_at=timezone.now())
            Connection.objects.filter(
                member_a_id=target.pk,
                member_b_id=request.user.pk,
                status=Connection.Status.ACTIVE,
            ).update(status=Connection.Status.CLOSED, closed_at=timezone.now())
            ConnectionRequest.objects.filter(
                requester_id=request.user.pk,
                recipient_id=target.pk,
                status=ConnectionRequest.Status.PENDING,
            ).update(status=ConnectionRequest.Status.DECLINED, updated_at=timezone.now())
            ConnectionRequest.objects.filter(
                requester_id=target.pk,
                recipient_id=request.user.pk,
                status=ConnectionRequest.Status.PENDING,
            ).update(status=ConnectionRequest.Status.DECLINED, updated_at=timezone.now())
            if created:
                record_audit(blocker, "safety.block_created", block, request)
        return Response({"status": "BLOCKED"}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ReportCreateView(APIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]
    throttle_classes = [SafetyReportThrottle, NetworkRateThrottle]

    def post(self, request):
        serializer = ReportInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        target = interaction_target(request.user, values)
        if target.pk == request.user.pk:
            raise serializers.ValidationError("An account cannot report itself.")
        with transaction.atomic():
            report = Report.objects.create(
                reporter=request.user,
                subject=target,
                reason=values["reason"],
                details=values.get("details", ""),
            )
            record_audit(
                request.user,
                "safety.report_created",
                report,
                request,
                metadata={"reason": report.reason},
            )
        return Response({"reportId": str(report.pk), "status": report.status}, status=status.HTTP_201_CREATED)
