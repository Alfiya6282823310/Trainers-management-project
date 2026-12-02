from rest_framework.permissions import BasePermission


class IsTrainerHead(BasePermission):
    """
    Only active Django superusers can access the application.
    """

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and request.user.is_superuser
        )