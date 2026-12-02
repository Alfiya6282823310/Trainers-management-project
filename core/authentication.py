from django.contrib.auth import get_user_model
from rest_framework import serializers
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)

User = get_user_model()


class TrainerHeadTokenSerializer(TokenObtainPairSerializer):

    def validate(self, attrs):
        data = super().validate(attrs)

        if not self.user.is_superuser or not self.user.is_active:
            raise serializers.ValidationError(
                "Only the Trainer Head can log in."
            )

        return data


class TrainerHeadRefreshSerializer(TokenRefreshSerializer):

    def validate(self, attrs):
        data = super().validate(attrs)

        user_id = self.token_class(attrs["refresh"])["user_id"]

        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            raise serializers.ValidationError(
                "Invalid refresh token."
            )

        if not user.is_superuser or not user.is_active:
            raise serializers.ValidationError(
                "Only the Trainer Head can access this application."
            )

        return data