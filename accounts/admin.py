from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from accounts.models import ConsentRecord, User, VerificationRecord
from common.services import record_audit


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("id", "email", "status", "adult_verification_status", "is_staff")
    list_filter = ("status", "adult_verification_status", "is_staff")
    search_fields = ("email", "username", "identity_provider_subject")
    readonly_fields = ("id", "adult_verification_status", "adult_verified_at", "identity_provider_subject")
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("Account and verification", {
            "fields": (
                "id",
                "status",
                "adult_verification_status",
                "adult_verified_at",
                "identity_provider_subject",
            )
        }),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("Account", {"fields": ("email", "status")}),
    )

    def save_model(self, request, obj, form, change):
        previous_status = None
        if change:
            previous_status = User.objects.filter(pk=obj.pk).values_list("status", flat=True).first()
        obj.is_active = obj.status not in (
            User.Status.SUSPENDED,
            User.Status.DELETION_PENDING,
        )
        super().save_model(request, obj, form, change)
        if change and previous_status != obj.status:
            record_audit(
                request.user,
                "account.status_changed",
                obj,
                metadata={"from": previous_status, "to": obj.status},
            )
        elif not change:
            record_audit(
                request.user,
                "account.created",
                obj,
                metadata={"status": obj.status},
            )


@admin.register(VerificationRecord)
class VerificationRecordAdmin(admin.ModelAdmin):
    list_display = ("account", "provider_name", "status", "expires_at", "updated_at")
    readonly_fields = tuple(field.name for field in VerificationRecord._meta.fields)
    search_fields = ("account__email", "provider_name", "provider_reference")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        if response.status_code == 200:
            record_audit(
                request.user,
                "verification_records.list_viewed",
                request.user,
                metadata={"recordType": "verification"},
            )
        return response

    def change_view(self, request, object_id, form_url="", extra_context=None):
        record = self.get_object(request, object_id)
        response = super().change_view(request, object_id, form_url, extra_context)
        if record is not None and response.status_code == 200:
            record_audit(request.user, "verification_record.viewed", record, request)
        return response


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    list_display = ("account", "purpose", "terms_version", "accepted_at", "withdrawn_at")
    readonly_fields = tuple(field.name for field in ConsentRecord._meta.fields)
    list_filter = ("purpose", "terms_version")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser
