import json

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import StreamingHttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ConsentRecord
from accounts.serializers import MeSerializer, ProfileInputSerializer, TermsConsentInputSerializer
from common.api import AccountUnavailable, ActionConflict
from common.permissions import ActiveAccountPermission
from common.services import record_audit
from common.throttles import DataExportThrottle, NetworkRateThrottle
from connections.models import Connection, ConnectionRequest, Message
from profiles.models import Profile
from safety.models import Report


class VerificationProviderUnavailable(APIException):
    status_code = 503
    default_detail = "Adult verification is not configured."
    default_code = "VERIFICATION_PROVIDER_UNAVAILABLE"


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(MeSerializer(request.user).data)

    def delete(self, request):
        user = request.user
        if user.status == user.Status.DELETION_PENDING:
            return Response({"status": user.status}, status=status.HTTP_202_ACCEPTED)

        with transaction.atomic():
            user.status = user.Status.DELETION_PENDING
            user.is_active = False
            user.save(update_fields=("status", "is_active"))
            profile = Profile.objects.filter(account=user).first()
            if profile and profile.discoverable:
                profile.discoverable = False
                profile.save(update_fields=("discoverable", "updated_at"))
            ConsentRecord.objects.filter(
                account=user, purpose=ConsentRecord.Purpose.DISCOVERY, withdrawn_at__isnull=True
            ).update(withdrawn_at=timezone.now())
            record_audit(user, "account.deletion_requested", user, request)
        return Response({"status": user.status}, status=status.HTTP_202_ACCEPTED)


class VerificationSessionView(APIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]

    def post(self, request):
        raise VerificationProviderUnavailable()


class TermsConsentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = TermsConsentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        terms_version = serializer.validated_data["terms_version"]
        if terms_version != settings.TERMS_VERSION:
            raise ActionConflict("Accept the current version of the service terms.")

        with transaction.atomic():
            consent, created = ConsentRecord.objects.get_or_create(
                account=request.user,
                purpose=ConsentRecord.Purpose.TERMS,
                terms_version=terms_version,
                withdrawn_at=None,
                defaults={"accepted_at": timezone.now()},
            )
            if created:
                record_audit(
                    request.user,
                    "consent.terms_accepted",
                    consent,
                    request,
                    metadata={"termsVersion": terms_version},
                )
        return Response(
            {
                "termsAccepted": True,
                "termsVersion": consent.terms_version,
                "acceptedAt": consent.accepted_at.isoformat(),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class DataExportView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [DataExportThrottle, NetworkRateThrottle]

    def get(self, request):
        user = request.user
        record_audit(user, "privacy.export_requested", user, request)
        account = {
            "accountId": str(user.pk),
            "username": user.username,
            "email": user.email,
            "status": user.status,
            "verificationStatus": user.adult_verification_status,
            "adultVerifiedAt": user.adult_verified_at.isoformat() if user.adult_verified_at else None,
            "createdAt": user.date_joined.isoformat(),
        }
        try:
            profile = user.profile
        except Profile.DoesNotExist:
            profile_data = None
        else:
            profile_data = {
                "ageYears": profile.age_years,
                "heightCm": profile.height_cm,
                "weightKg": profile.weight_kg,
                "discoverable": profile.discoverable,
                "moderationState": profile.moderation_state,
                "createdAt": profile.created_at.isoformat(),
                "updatedAt": profile.updated_at.isoformat(),
            }

        collections = (
            ("consents", ConsentRecord.objects.filter(account_id=user.pk).order_by("accepted_at").iterator()),
            (
                "connectionRequests",
                ConnectionRequest.objects.filter(
                    Q(requester_id=user.pk) | Q(recipient_id=user.pk)
                ).order_by("created_at", "id").iterator(),
            ),
            (
                "connections",
                Connection.objects.filter(
                    Q(member_a_id=user.pk) | Q(member_b_id=user.pk)
                ).order_by("created_at", "id").iterator(),
            ),
            (
                "sentMessages",
                Message.objects.filter(sender_id=user.pk).order_by("created_at", "id").iterator(),
            ),
            (
                "reportsFiled",
                Report.objects.filter(reporter_id=user.pk).order_by("created_at", "id").iterator(),
            ),
        )

        def stream_export():
            yield '{"account":'
            yield json.dumps(account, separators=(",", ":"), ensure_ascii=False)
            yield ',"profile":'
            yield json.dumps(profile_data, separators=(",", ":"), ensure_ascii=False)
            for key, records in collections:
                yield f',"{key}":['
                first = True
                for record in records:
                    if not first:
                        yield ","
                    first = False
                    yield json.dumps(_export_record(key, record, user.pk), separators=(",", ":"), ensure_ascii=False)
                yield "]"
            yield "}"

        response = StreamingHttpResponse(
            stream_export(),
            content_type="application/json; charset=utf-8",
        )
        response["Content-Disposition"] = 'attachment; filename="account-export.json"'
        response["Cache-Control"] = "no-store"
        return response


def _export_record(collection, record, account_id):
    if collection == "consents":
        return {
            "purpose": record.purpose,
            "termsVersion": record.terms_version,
            "acceptedAt": record.accepted_at.isoformat(),
            "withdrawnAt": record.withdrawn_at.isoformat() if record.withdrawn_at else None,
        }
    if collection == "connectionRequests":
        return {
            "direction": "OUTBOUND" if record.requester_id == account_id else "INBOUND",
            "status": record.status,
            "createdAt": record.created_at.isoformat(),
            "expiresAt": record.expires_at.isoformat(),
        }
    if collection == "connections":
        return {
            "status": record.status,
            "createdAt": record.created_at.isoformat(),
            "closedAt": record.closed_at.isoformat() if record.closed_at else None,
        }
    if collection == "sentMessages":
        return {
            "clientMessageId": str(record.client_message_id),
            "body": record.body,
            "createdAt": record.created_at.isoformat(),
        }
    return {
        "reason": record.reason,
        "details": record.details,
        "status": record.status,
        "createdAt": record.created_at.isoformat(),
        "updatedAt": record.updated_at.isoformat(),
    }
