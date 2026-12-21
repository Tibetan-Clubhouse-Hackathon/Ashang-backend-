from django.contrib import admin

from connections.models import Connection, ConnectionRequest, Message


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ConnectionRequest)
class ConnectionRequestAdmin(ReadOnlyAdmin):
    list_display = ("id", "requester", "recipient", "status", "created_at", "expires_at")
    list_filter = ("status", "created_at")
    search_fields = ("requester__email", "recipient__email")


@admin.register(Connection)
class ConnectionAdmin(ReadOnlyAdmin):
    list_display = ("id", "member_a", "member_b", "status", "created_at", "closed_at")
    list_filter = ("status", "created_at")


@admin.register(Message)
class MessageAdmin(ReadOnlyAdmin):
    list_display = ("id", "connection", "sender", "created_at")
    search_fields = ("sender__email", "connection__id")
    list_filter = ("created_at",)

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        if response.status_code == 200:
            from common.services import record_audit

            record_audit(
                request.user,
                "messages.list_viewed",
                request.user,
                metadata={"recordType": "message"},
            )
        return response

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, object_id)
        response = super().change_view(request, object_id, form_url, extra_context)
        if obj is not None and response.status_code == 200:
            from common.services import record_audit

            record_audit(request.user, "message.viewed", obj, request)
        return response
