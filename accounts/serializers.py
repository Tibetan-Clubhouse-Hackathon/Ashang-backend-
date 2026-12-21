from rest_framework import serializers

from accounts.models import User
from common.permissions import (
    can_use_interactive_features,
    has_accepted_current_terms,
    has_discovery_consent,
)


class ProfileSummarySerializer(serializers.Serializer):
    ageYears = serializers.IntegerField(source="age_years")
    heightCm = serializers.IntegerField(source="height_cm", allow_null=True)
    weightKg = serializers.IntegerField(source="weight_kg", allow_null=True)


class OwnProfileSerializer(ProfileSummarySerializer):
    discoverable = serializers.BooleanField()
    moderationState = serializers.CharField(source="moderation_state")


class MeSerializer(serializers.ModelSerializer):
    accountId = serializers.UUIDField(source="id")
    verificationStatus = serializers.CharField(source="adult_verification_status")
    discoveryEligible = serializers.SerializerMethodField()
    canConnect = serializers.SerializerMethodField()
    termsAccepted = serializers.SerializerMethodField()
    profile = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "accountId",
            "status",
            "verificationStatus",
            "discoveryEligible",
            "canConnect",
            "termsAccepted",
            "profile",
        )

    def get_discoveryEligible(self, user):
        return (
            can_use_interactive_features(user)
            and user.profile.discoverable
            and has_discovery_consent(user)
        )

    def get_canConnect(self, user):
        return can_use_interactive_features(user)

    def get_termsAccepted(self, user):
        return has_accepted_current_terms(user)

    def get_profile(self, user):
        if not hasattr(user, "profile"):
            return None
        return OwnProfileSerializer(user.profile).data


class ProfileInputSerializer(serializers.Serializer):
    ageYears = serializers.IntegerField(source="age_years", min_value=18, max_value=120)
    heightCm = serializers.IntegerField(
        source="height_cm", min_value=50, max_value=260, required=False, allow_null=True
    )
    weightKg = serializers.IntegerField(
        source="weight_kg", min_value=20, max_value=500, required=False, allow_null=True
    )
    discoverable = serializers.BooleanField()


class TermsConsentInputSerializer(serializers.Serializer):
    termsVersion = serializers.CharField(source="terms_version", max_length=32)


class ConnectionDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("ACCEPT", "DECLINE"))


class CandidateTokenInputSerializer(serializers.Serializer):
    candidateToken = serializers.CharField(max_length=128, trim_whitespace=True)


class MessageInputSerializer(serializers.Serializer):
    clientMessageId = serializers.UUIDField(source="client_message_id")
    body = serializers.CharField(max_length=2000, trim_whitespace=True)

    def validate_body(self, value):
        if not value:
            raise serializers.ValidationError("Message cannot be blank.")
        return value


class ContextInputSerializer(serializers.Serializer):
    targetCandidateToken = serializers.CharField(required=False, max_length=128)
    connectionId = serializers.UUIDField(required=False)
    requestId = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if sum(key in attrs for key in ("targetCandidateToken", "connectionId", "requestId")) != 1:
            raise serializers.ValidationError("Provide exactly one authorized interaction context.")
        return attrs


class ReportInputSerializer(ContextInputSerializer):
    reason = serializers.ChoiceField(choices=(
        "MINOR_SAFETY", "COERCION", "HARASSMENT", "IMPERSONATION", "DOXXING", "OTHER"
    ))
    details = serializers.CharField(max_length=2000, required=False, allow_blank=True)
