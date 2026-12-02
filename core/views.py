import csv
from datetime import date

from django.db.models import ProtectedError
from django.http import HttpResponse
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from rest_framework_simplejwt.tokens import RefreshToken

from .models import PendingStudent, Report, Session, Trainer
from .serializers import (
    ReportSerializer,
    SessionSerializer,
    TrainerSerializer,
    UserSerializer,
)


# ---------------------------------------------------------
# 1. AUTHENTICATION
# ---------------------------------------------------------

class MeView(APIView):
    def get(self, request):
        return Response(
            UserSerializer(request.user).data
        )


class LogoutView(APIView):
    def post(self, request):
        refresh_token = request.data.get("refresh")

        if not refresh_token:
            return Response(
                {"detail": "Refresh token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            token = RefreshToken(refresh_token)
            token.blacklist()

        except Exception:
            return Response(
                {"detail": "Invalid or expired token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "detail": "Logged out successfully."
        })


# ---------------------------------------------------------
# 2. DASHBOARD
# ---------------------------------------------------------

class DashboardView(APIView):

    def get(self, request):

        month = (
            request.query_params.get("month")
            or timezone.localdate().strftime("%Y-%m")
        )

        reports = (
            Report.objects.filter(month=month)
            .select_related("trainer", "created_by")
            .prefetch_related("pending_students")
        )

        report_data = ReportSerializer(
            reports,
            many=True
        ).data

        total_students = sum(
            r["student_count"]
            for r in report_data
        )

        fee_completed = sum(
            r["completed_student_count"]
            for r in report_data
        )

        fee_pending = sum(
            r["pending_student_count"]
            for r in report_data
        )

        drop_count = sum(
            r["drop_out_count"]
            for r in report_data
        )

        return Response({

            "month": month,

            "summary": {

                "total_trainers": Trainer.objects.filter(
                    status=Trainer.Status.ACTIVE
                ).count(),

                "total_students": total_students,

                "fee_completed": fee_completed,

                "fee_pending": fee_pending,

                "drop_count": drop_count,
            },

            "reports": report_data,

        })


# ---------------------------------------------------------
# 3. TRAINERS
# ---------------------------------------------------------

class TrainerViewSet(viewsets.ModelViewSet):

    queryset = Trainer.objects.prefetch_related(
        "sessions"
    ).all()

    serializer_class = TrainerSerializer

    def destroy(self, request, *args, **kwargs):

        trainer = self.get_object()

        try:
            trainer.delete()

        except ProtectedError:
            return Response(
                {
                    "detail": (
                        "Cannot delete a trainer who still has reports."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )

    @action(detail=False, methods=["get"])
    def export(self, request):

        trainers = self.get_queryset()

        response = HttpResponse(
            content_type="text/csv"
        )

        response["Content-Disposition"] = (
            'attachment; filename="trainers.csv"'
        )

        writer = csv.writer(response)

        writer.writerow([
            "Name",
            "Skills",
            "Email",
            "Phone",
            "Status",
            "Time Slot",
            "Batch",
            "Start Date",
            "End Date",
            "Remarks",
        ])

        for trainer in trainers:

            sessions = trainer.sessions.all()

            # Trainer without assigned sessions.
            if not sessions.exists():

                writer.writerow([
                    trainer.name,
                    trainer.skills,
                    trainer.email,
                    trainer.phone,
                    trainer.status,
                    "",
                    "",
                    "",
                    "",
                    "",
                ])

                continue

            # Trainer with assigned sessions.
            for session in sessions:

                writer.writerow([
                    trainer.name,
                    trainer.skills,
                    trainer.email,
                    trainer.phone,
                    trainer.status,
                    session.get_time_slot_display(),
                    session.batch_name,
                    session.start_date,
                    session.end_date,
                    session.remarks,
                ])

        return response


# ---------------------------------------------------------
# 4. TRAINER SESSIONS
# ---------------------------------------------------------

class SessionViewSet(viewsets.ModelViewSet):

    queryset = Session.objects.select_related(
        "trainer"
    ).all()

    serializer_class = SessionSerializer

    def get_queryset(self):

        qs = super().get_queryset()

        trainer_id = self.request.query_params.get(
            "trainer"
        )

        if trainer_id:
            qs = qs.filter(
                trainer_id=trainer_id
            )

        return qs


# ---------------------------------------------------------
# 5. MONTHLY REPORTS
# ---------------------------------------------------------

class ReportViewSet(viewsets.ModelViewSet):

    queryset = (
        Report.objects.select_related(
            "trainer",
            "created_by"
        )
        .prefetch_related("pending_students")
        .all()
    )

    serializer_class = ReportSerializer

    def get_queryset(self):

        qs = super().get_queryset()

        month = self.request.query_params.get(
            "month"
        )

        trainer_id = self.request.query_params.get(
            "trainer"
        )

        if month:
            qs = qs.filter(
                month=month
            )

        if trainer_id:
            qs = qs.filter(
                trainer_id=trainer_id
            )

        return qs

    def perform_create(self, serializer):

        serializer.save(
            created_by=self.request.user
        )

    @action(detail=False, methods=["get"])
    def export(self, request):

        reports = self.get_queryset()

        month = request.query_params.get(
            "month"
        ) or "all"

        response = HttpResponse(
            content_type="text/csv"
        )

        response["Content-Disposition"] = (
            f'attachment; filename="reports_{month}.csv"'
        )

        writer = csv.writer(response)

        writer.writerow([
            "Month",
            "Trainer",
            "Batch",
            "Coordinator",
            "Students",
            "Hours",
            "Fee Status",
            "Fee Pending Students",
            "Task Status",
            "Module Status",
            "Drop Out Count",
            "Dropout Students",
            "Closure Date",
            "Placement Count",
            "Sheet Link",
            "Remarks",
        ])

        for report in reports:

            pending_students = report.pending_students.all()

            fee_names = ", ".join(
                student.name
                for student in pending_students
                if student.kind == PendingStudent.Kind.FEE
            )

            drop_names = ", ".join(
                student.name
                for student in pending_students
                if student.kind == PendingStudent.Kind.DROPOUT
            )

            writer.writerow([

                report.month,

                report.trainer.name,

                report.batch_name,

                report.coordinator,

                report.student_count,

                report.total_hours,

                report.fee_status,

                fee_names,

                report.task_status,

                report.module_status,

                report.drop_out_count,

                drop_names,

                report.expected_closure_date or "",

                report.placement_count,

                report.sheet_link,

                report.remarks,

            ])

        return response