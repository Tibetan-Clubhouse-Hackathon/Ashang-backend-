import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ConsentRecord, User
from accounts.serializers import ProfileInputSerializer, ProfileSummarySerializer
from common.pagination import ApiCursorPagination
from common.permissions import (
    ActiveAccountPermission,
    ProfileDraftPermission,
    require_interactive_account,
)
from common.services import record_audit
from common.throttles import DiscoveryThrottle, NetworkRateThrottle
from connections.models import Connection
from profiles.models import CandidateToken, Profile
from safety.models import Block


class DiscoveryPagination(ApiCursorPagination):
    ordering = "id"
    page_size = settings.DISCOVERY_PAGE_SIZE


class ProfileView(APIView):
    permission_classes = [IsAuthenticated, ProfileDraftPermission]

    def put(self, request):
        serializer = ProfileInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        with transaction.atomic():
            profile, created = Profile.objects.get_or_create(
                account=request.user,
                defaults={
                    "age_years": values["age_years"],
                    "height_cm": values.get("height_cm"),
                    "weight_kg": values.get("weight_kg"),
                    "discoverable": values["discoverable"],
                },
            )
            if not created:
                profile = Profile.objects.select_for_update().get(pk=profile.pk)
                previous_discoverable = profile.discoverable
                profile.age_years = values["age_years"]
                profile.height_cm = values.get("height_cm")
                profile.weight_kg = values.get("weight_kg")
                profile.discoverable = values["discoverable"]
                profile.save()
            else:
                previous_discoverable = False

            if profile.discoverable and not previous_discoverable:
                ConsentRecord.objects.create(
                    account=request.user,
                    purpose=ConsentRecord.Purpose.DISCOVERY,
                    terms_version=settings.TERMS_VERSION,
                    accepted_at=timezone.now(),
                )
                record_audit(request.user, "consent.discovery_granted", profile, request)
            elif previous_discoverable and not profile.discoverable:
                ConsentRecord.objects.filter(
                    account=request.user,
                    purpose=ConsentRecord.Purpose.DISCOVERY,
                    withdrawn_at__isnull=True,
                ).update(withdrawn_at=timezone.now())
                record_audit(request.user, "consent.discovery_withdrawn", profile, request)

            record_audit(
                request.user,
                "profile.created" if created else "profile.updated",
                profile,
                request,
            )
        return Response({
            "ageYears": profile.age_years,
            "heightCm": profile.height_cm,
            "weightKg": profile.weight_kg,
            "discoverable": profile.discoverable,
            "moderationState": profile.moderation_state,
        })


class DiscoveryView(GenericAPIView):
    permission_classes = [IsAuthenticated, ActiveAccountPermission]
    pagination_class = DiscoveryPagination
    throttle_classes = [DiscoveryThrottle, NetworkRateThrottle]

    def get(self, request):
        require_interactive_account(request.user)

        age_min = self._age_bound(request.query_params.get("ageMin"), 18)
        age_max = self._age_bound(request.query_params.get("ageMax"), 120)
        if age_min > age_max or (age_min != 18 or age_max != 120) and age_max - age_min < 10:
            raise serializers.ValidationError("Discovery age filters must span at least 10 years.")

        blocked_by_viewer = Block.objects.filter(blocker=request.user).values("blocked_id")
        blocked_viewer = Block.objects.filter(blocked=request.user).values("blocker_id")
        connected_as_a = Connection.objects.filter(
            member_a=request.user, status=Connection.Status.ACTIVE
        ).values("member_b_id")
        connected_as_b = Connection.objects.filter(
            member_b=request.user, status=Connection.Status.ACTIVE
        ).values("member_a_id")

        queryset = Profile.objects.filter(
            account__status=User.Status.ACTIVE,
            account__adult_verification_status=User.AdultVerificationStatus.VERIFIED_ADULT,
            account__adult_verified_at__isnull=False,
            account__verification_record__status="VERIFIED_ADULT",
        ).filter(
            Q(account__verification_record__expires_at__isnull=True)
            | Q(account__verification_record__expires_at__gt=timezone.now())
        ).filter(
            moderation_state=Profile.ModerationState.APPROVED,
            discoverable=True,
            age_years__gte=age_min,
            age_years__lte=age_max,
        ).exclude(account=request.user)
        active_discovery_consent = ConsentRecord.objects.filter(
            account_id=OuterRef("account_id"),
            purpose=ConsentRecord.Purpose.DISCOVERY,
            withdrawn_at__isnull=True,
        )
        queryset = queryset.annotate(
            has_discovery_consent=Exists(active_discovery_consent)
        ).filter(has_discovery_consent=True)
        queryset = queryset.exclude(
            Q(account_id__in=blocked_by_viewer) | Q(account_id__in=blocked_viewer)
        )
        queryset = queryset.exclude(
            Q(account_id__in=connected_as_a) | Q(account_id__in=connected_as_b)
        )

        minimum = settings.DISCOVERY_MIN_COHORT
        if len(list(queryset.values_list("pk", flat=True)[:minimum])) < minimum:
            return Response({"results": [], "nextCursor": None})

        page = self.paginate_queryset(queryset)
        expires_at = timezone.now() + timedelta(seconds=settings.DISCOVERY_CANDIDATE_TTL_SECONDS)
        cards = []
        with transaction.atomic():
            for profile in page:
                raw_token = secrets.token_urlsafe(32)
                CandidateToken.objects.create(
                    viewer=request.user,
                    candidate=profile.account,
                    token_digest=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
                    expires_at=expires_at,
                )
                card = ProfileSummarySerializer(profile).data
                cards.append({
                    **card,
                    "candidateToken": raw_token,
                    "candidateTokenExpiresAt": expires_at.isoformat(),
                })
        return self.get_paginated_response(cards)

    @staticmethod
    def _age_bound(value, default):
        if value is None:
            return default
        try:
            result = int(value)
        except ValueError as exc:
            raise serializers.ValidationError("Age filters must be whole numbers.") from exc
        if result < 18 or result > 120:
            raise serializers.ValidationError("Age filters must be between 18 and 120.")
        return result
