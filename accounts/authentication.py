from django.contrib.auth import get_user_model
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken


class AccountAwareTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        try:
            refresh = RefreshToken(attrs["refresh"])
            user = get_user_model().objects.get(pk=refresh["user_id"])
        except (TokenError, get_user_model().DoesNotExist, KeyError) as exc:
            raise InvalidToken("The refresh token is invalid.") from exc

        if not user.is_active or user.status in (
            user.Status.SUSPENDED,
            user.Status.DELETION_PENDING,
        ):
            raise AuthenticationFailed("This account cannot refresh its credentials.")
        return super().validate(attrs)
