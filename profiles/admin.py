from django.contrib import admin

from common.services import record_audit
from profiles.models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("account", "age_years", "discoverable", "moderation_state", "updated_at")
    list_filter = ("discoverable", "moderation_state")
    search_fields = ("account__email",)
    readonly_fields = ("id", "account", "discoverable", "created_at", "updated_at")
    fields = (
        "id", "account", "age_years", "height_cm", "weight_kg", "discoverable",
        "moderation_state", "created_at", "updated_at",
    )

    def save_model(self, request, obj, form, change):
        previous_state = None
        if change:
            previous_state = Profile.objects.filter(pk=obj.pk).values_list(
                "moderation_state", flat=True
            ).first()
        super().save_model(request, obj, form, change)
        if change and previous_state != obj.moderation_state:
            record_audit(
                request.user,
                "profile.moderation_changed",
                obj,
                metadata={"from": previous_state, "to": obj.moderation_state},
            )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
