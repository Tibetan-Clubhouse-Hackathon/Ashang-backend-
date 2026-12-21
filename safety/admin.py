from django.contrib import admin

from common.services import record_audit
from safety.models import AuditEvent, Block, Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("id", "reason", "status", "created_at", "reporter", "subject")
    list_filter = ("status", "reason", "created_at")
    search_fields = ("reporter__email", "subject__email")
    readonly_fields = (
        "id", "reporter", "subject", "reason", "details", "created_at", "updated_at"
    )
    fields = readonly_fields + ("status",)

    def save_model(self, request, obj, form, change):
        previous_status = None
        if change:
            previous_status = Report.objects.filter(pk=obj.pk).values_list("status", flat=True).first()
        super().save_model(request, obj, form, change)
        if change and previous_status != obj.status:
            record_audit(
                request.user,
                "safety.report_status_changed",
                obj,
                metadata={"from": previous_status, "to": obj.status},
            )

    def has_add_permission(self, request):
        return False

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        if response.status_code == 200:
            record_audit(
                request.user,
                "safety.reports_list_viewed",
                request.user,
                metadata={"recordType": "report"},
            )
        return response

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, object_id)
        response = super().change_view(request, object_id, form_url, extra_context)
        if obj is not None and response.status_code == 200:
            record_audit(request.user, "safety.report_viewed", obj, request)
        return response


@admin.register(Block)
class BlockAdmin(admin.ModelAdmin):
    list_display = ("blocker", "blocked", "created_at")
    readonly_fields = tuple(field.name for field in Block._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("action", "actor", "subject_type", "subject_id", "created_at")
    list_filter = ("action", "subject_type", "created_at")
    search_fields = ("subject_id", "request_id")
    readonly_fields = tuple(field.name for field in AuditEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser
