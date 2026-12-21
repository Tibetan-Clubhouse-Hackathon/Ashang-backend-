import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class ConnectionRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        DECLINED = "DECLINED", "Declined"
        EXPIRED = "EXPIRED", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_connection_requests"
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_connection_requests"
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(requester=models.F("recipient")),
                name="request_distinct_accounts",
            ),
            models.UniqueConstraint(
                fields=("requester", "recipient"),
                condition=Q(status="PENDING"),
                name="unique_pending_connection_request",
            ),
        ]
        indexes = [
            models.Index(fields=("recipient", "status", "-created_at")),
            models.Index(fields=("requester", "status", "-created_at")),
        ]


class Connection(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CLOSED = "CLOSED", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member_a = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="connections_as_a"
    )
    member_b = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="connections_as_b"
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(member_a=models.F("member_b")),
                name="connection_distinct_members",
            ),
            models.UniqueConstraint(
                fields=("member_a", "member_b"),
                condition=Q(status="ACTIVE"),
                name="unique_active_connection_pair",
            ),
        ]
        indexes = [
            models.Index(fields=("member_a", "status")),
            models.Index(fields=("member_b", "status")),
        ]

    def contains(self, account_id):
        return account_id in (self.member_a_id, self.member_b_id)

    def other_member(self, account_id):
        if self.member_a_id == account_id:
            return self.member_b
        if self.member_b_id == account_id:
            return self.member_a
        return None


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(Connection, on_delete=models.PROTECT, related_name="messages")
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_messages"
    )
    body = models.CharField(max_length=2000)
    client_message_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("connection", "sender", "client_message_id"),
                name="unique_client_message_per_sender_connection",
            ),
        ]
        indexes = [models.Index(fields=("connection", "-created_at", "-id"))]
