import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACTIVE = "ACTIVE", "Active"
        SUSPENDED = "SUSPENDED", "Suspended"
        DELETION_PENDING = "DELETION_PENDING", "Deletion pending"

    class AdultVerificationStatus(models.TextChoices):
        NOT_STARTED = "NOT_STARTED", "Not started"
        PENDING = "PENDING", "Pending"
        VERIFIED_ADULT = "VERIFIED_ADULT", "Verified adult"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    identity_provider_subject = models.CharField(max_length=255, unique=True, null=True, blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PENDING)
    adult_verification_status = models.CharField(
        max_length=24,
        choices=AdultVerificationStatus.choices,
        default=AdultVerificationStatus.NOT_STARTED,
    )
    adult_verified_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        self.is_active = self.status not in (
            self.Status.SUSPENDED,
            self.Status.DELETION_PENDING,
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "status" in update_fields:
            kwargs["update_fields"] = set(update_fields) | {"is_active"}
        super().save(*args, **kwargs)

    def __str__(self):
        return str(self.pk)


class VerificationRecord(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        VERIFIED_ADULT = "VERIFIED_ADULT", "Verified adult"
        FAILED = "FAILED", "Failed"
        EXPIRED = "EXPIRED", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.OneToOneField(User, on_delete=models.PROTECT, related_name="verification_record")
    provider_name = models.CharField(max_length=100)
    provider_reference = models.CharField(max_length=255, unique=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.account_id}: {self.status}"


class ConsentRecord(models.Model):
    class Purpose(models.TextChoices):
        TERMS = "TERMS", "Service terms"
        DISCOVERY = "DISCOVERY", "Discovery"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(User, on_delete=models.PROTECT, related_name="consent_records")
    purpose = models.CharField(max_length=32, choices=Purpose.choices)
    terms_version = models.CharField(max_length=32)
    accepted_at = models.DateTimeField()
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("account", "purpose", "terms_version"),
                condition=models.Q(purpose="TERMS", withdrawn_at__isnull=True),
                name="unique_active_terms_consent",
            ),
            models.UniqueConstraint(
                fields=("account", "purpose"),
                condition=models.Q(purpose="DISCOVERY", withdrawn_at__isnull=True),
                name="unique_active_discovery_consent",
            ),
        ]
        ordering = ("-accepted_at",)

    def __str__(self):
        return f"{self.account_id}: {self.purpose} {self.terms_version}"
