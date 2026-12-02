from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .authentication import (
    TrainerHeadTokenSerializer,
    TrainerHeadRefreshSerializer,
)

from .views import (
    DashboardView,
    LogoutView,
    MeView,
    ReportViewSet,
    SessionViewSet,
    TrainerViewSet,
)

router = DefaultRouter()
router.register("trainers", TrainerViewSet, basename="trainer")
router.register("sessions", SessionViewSet, basename="session")
router.register("reports", ReportViewSet, basename="report")

class TrainerHeadLoginView(TokenObtainPairView):
    serializer_class = TrainerHeadTokenSerializer
    permission_classes = [AllowAny]


class TrainerHeadRefreshView(TokenRefreshView):
    serializer_class = TrainerHeadRefreshSerializer
    permission_classes = [AllowAny]

urlpatterns = [
    # Auth
    path("auth/login/", TrainerHeadLoginView.as_view(), name="token_obtain_pair"),
    path("auth/refresh/", TrainerHeadRefreshView.as_view(), name="token_refresh"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("auth/me/", MeView.as_view(), name="me"),
    # Dashboard
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    # CRUD Routes
    path("", include(router.urls)),
]
