from django.conf import settings
from django.utils import timezone
from rest_framework.permissions import BasePermission

from accounts.models import ConsentRecord, VerificationRecord
from common.api import AccountUnavailable, AdultVerificationRequired, TermsConsentRequired


def has_adult_verification(user):
    if (
        not user.is_authenticated
        or user.status != user.Status.ACTIVE
        or user.adult_verification_status != user.AdultVerificationStatus.VERIFIED_ADULT
        or user.adult_verified_at is None
        or user.adult_verified_at > timezone.now()
    ):
        return False
    try:
        evidence = user.verification_record
    except VerificationRecord.DoesNotExist:
        return False
    return (
        evidence.status == VerificationRecord.Status.VERIFIED_ADULT
        and (evidence.expires_at is None or evidence.expires_at > timezone.now())
    )


def has_accepted_current_terms(user):
    return ConsentRecord.objects.filter(
        account_id=user.pk,
        purpose=ConsentRecord.Purpose.TERMS,
        terms_version=settings.TERMS_VERSION,
        withdrawn_at__isnull=True,
    ).exists()


def has_discovery_consent(user):
    return ConsentRecord.objects.filter(
        account_id=user.pk,
        purpose=ConsentRecord.Purpose.DISCOVERY,
        withdrawn_at__isnull=True,
    ).exists()


def has_approved_profile(user):
    return bool(
        hasattr(user, "profile")
        and user.profile.moderation_state == user.profile.ModerationState.APPROVED
    )


def can_use_interactive_features(user):
    return (
        has_adult_verification(user)
        and has_approved_profile(user)
        and has_accepted_current_terms(user)
    )


def require_interactive_account(user):
    if not has_adult_verification(user):
        raise AdultVerificationRequired()
    if not has_accepted_current_terms(user):
        raise TermsConsentRequired()
    if not has_approved_profile(user):
        raise AccountUnavailable("An approved profile is required for this action.")


class ActiveAccountPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.user.status != request.user.Status.ACTIVE:
            raise AccountUnavailable()
        return True


class ProfileDraftPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.user.status in (
            request.user.Status.SUSPENDED,
            request.user.Status.DELETION_PENDING,
        ):
            raise AccountUnavailable()
        return True


class VerifiedAdultPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if not has_adult_verification(request.user):
            raise AdultVerificationRequired()
        return True
