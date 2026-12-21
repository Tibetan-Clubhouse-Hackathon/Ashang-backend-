from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.authentication import AccountAwareTokenRefreshSerializer


class AccountAwareTokenRefreshView(TokenRefreshView):
    serializer_class = AccountAwareTokenRefreshSerializer

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", AccountAwareTokenRefreshView.as_view(), name="token_refresh"),
    path("api/v1/", include("common.urls")),
]
