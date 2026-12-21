from django.db.models import Q

from accounts.models import User, VerificationRecord
from profiles.models import Profile
from safety.models import AuditEvent, Block


def lock_account_pair(first_account_id, second_account_id):
    account_ids = sorted((first_account_id, second_account_id), key=str)
    list(
        User.objects.select_for_update()
        .filter(pk__in=account_ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    list(
        Profile.objects.select_for_update()
        .filter(account_id__in=account_ids)
        .order_by("account_id")
        .values_list("pk", flat=True)
    )
    list(
        VerificationRecord.objects.select_for_update()
        .filter(account_id__in=account_ids)
        .order_by("account_id")
        .values_list("pk", flat=True)
    )
    return User.objects.filter(pk__in=account_ids).select_related(
        "profile", "verification_record"
    ).in_bulk()


def record_audit(actor, action, subject, request=None, metadata=None):
    AuditEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        subject_type=subject._meta.label_lower,
        subject_id=str(subject.pk),
        request_id=getattr(request, "request_id", ""),
        metadata=metadata or {},
    )


def accounts_are_blocked(first_account_id, second_account_id):
    return Block.objects.filter(
        Q(blocker_id=first_account_id, blocked_id=second_account_id)
        | Q(blocker_id=second_account_id, blocked_id=first_account_id)
    ).exists()
