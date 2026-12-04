from django.contrib.auth import get_user_model
from django.utils.crypto import constant_time_compare

from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.utils import get_md5_hash_password
from rest_framework_simplejwt.exceptions import InvalidToken


class PowerFitTokenRefreshSerializer(TokenRefreshSerializer):

    def validate(self, attrs):
        refresh = self.token_class(attrs["refresh"])

        usuario_id = refresh.payload.get(
            api_settings.USER_ID_CLAIM
        )

        Usuario = get_user_model()

        try:
            usuario = Usuario.objects.get(
                **{api_settings.USER_ID_FIELD: usuario_id},
                is_active=True
            )
        except Usuario.DoesNotExist:
            raise InvalidToken("La sesión ya no es válida.")

        hash_token = refresh.payload.get(
            api_settings.REVOKE_TOKEN_CLAIM
        )

        hash_actual = get_md5_hash_password(usuario.password)

        if not isinstance(hash_token, str) or not constant_time_compare(
            hash_token,
            hash_actual
        ):
            raise InvalidToken(
                "Tu sesión ha expirado. Inicia sesión nuevamente."
            )

        return super().validate(attrs)
