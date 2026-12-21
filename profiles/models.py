import uuid

from django.conf import settings
from django.db import models


class Profile(models.Model):
    class ModerationState(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        RESTRICTED = "RESTRICTED", "Restricted"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="profile"
    )
    age_years = models.PositiveSmallIntegerField()
    height_cm = models.PositiveSmallIntegerField(null=True, blank=True)
    weight_kg = models.PositiveSmallIntegerField(null=True, blank=True)
    discoverable = models.BooleanField(default=False)
    moderation_state = models.CharField(
        max_length=16, choices=ModerationState.choices, default=ModerationState.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=("discoverable", "moderation_state", "age_years", "id"),
                name="profile_discovery_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(age_years__gte=18, age_years__lte=120),
                name="profile_age_adult_range",
            ),
            models.CheckConstraint(
                condition=models.Q(height_cm__isnull=True)
                | models.Q(height_cm__gte=50, height_cm__lte=260),
                name="profile_height_range",
            ),
            models.CheckConstraint(
                condition=models.Q(weight_kg__isnull=True)
                | models.Q(weight_kg__gte=20, weight_kg__lte=500),
                name="profile_weight_range",
            ),
        ]

    def __str__(self):
        return str(self.account_id)


class CandidateToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="candidate_tokens"
    )
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="discovery_tokens"
    )
    token_digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=("viewer", "expires_at"))]
