import csv
from datetime import date

from django.db.models import ProtectedError, Sum
from django.http import HttpResponse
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
# 1. AUTH PAGES (Current User & Logout)
#    Login & Refresh use SimpleJWT's built-in views in urls.py
# ---------------------------------------------------------
class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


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
        return Response({"detail": "Logged out successfully."})


# ---------------------------------------------------------
# 2. DASHBOARD PAGE
# ---------------------------------------------------------


    

       
class DashboardView(APIView):
    def get(self, request):
        # Get selected month; use current month if not provided.
        month = request.query_params.get("month") or date.today().strftime("%Y-%m")

        reports = (
            Report.objects.filter(month=month)
            .select_related("trainer", "created_by")
            .prefetch_related("pending_students")
        )

        report_data = ReportSerializer(reports, many=True).data

        # Calculate monthly totals from all batch reports.
        total_students = sum(
            r["student_count"] for r in report_data
        )

        fee_completed = sum(
            r["completed_student_count"] for r in report_data
        )

        fee_pending = sum(
            r["pending_student_count"] for r in report_data
        )

        drop_count = sum(
            r["drop_out_count"] for r in report_data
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

            "reports": report_data
        })


        


# ---------------------------------------------------------
# 3. TRAINERS & ONGOING SESSIONS PAGE
# ---------------------------------------------------------
class TrainerViewSet(viewsets.ModelViewSet):
    queryset = Trainer.objects.prefetch_related("sessions").all()
    serializer_class = TrainerSerializer

    def destroy(self, request, *args, **kwargs):
        trainer = self.get_object()
        try:
            trainer.delete()
        except ProtectedError:
            return Response(
                {"detail": "Cannot delete a trainer who still has reports."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"])
    def export(self, request):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="trainers.csv"'
        writer = csv.writer(response)
        writer.writerow(
            ["Name", "Skills", "Email", "Phone", "Status", "Time Slot", "Batch", "Start Date", "End Date", "Remarks"]
        )
        for trainer in self.get_queryset():
            sessions = list(trainer.sessions.all())
            if not sessions:
                writer.writerow(
                    [trainer.name, trainer.skills, trainer.email, trainer.phone, trainer.status, "", "", "", "", ""]
                )
            for s in sessions:
                writer.writerow(
                    [
                        trainer.name,
                        trainer.skills,
                        trainer.email,
                        trainer.phone,
                        trainer.status,
                        s.time_slot,
                        s.batch_name,
                        s.start_date,
                        s.end_date,
                        s.remarks,
                    ]
                )
        return response


class SessionViewSet(viewsets.ModelViewSet):
    queryset = Session.objects.select_related("trainer").all()
    serializer_class = SessionSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        trainer_id = self.request.query_params.get("trainer")
        if trainer_id:
            qs = qs.filter(trainer_id=trainer_id)
        return qs


# ---------------------------------------------------------
# 4. MONTHLY BATCH REPORT PAGE
# ---------------------------------------------------------
class ReportViewSet(viewsets.ModelViewSet):
    queryset = (
        Report.objects.select_related("trainer", "created_by")
        .prefetch_related("pending_students")
        .all()
    )
    serializer_class = ReportSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        month = self.request.query_params.get("month")
        trainer_id = self.request.query_params.get("trainer")
        if month:
            qs = qs.filter(month=month)
        if trainer_id:
            qs = qs.filter(trainer_id=trainer_id)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def export(self, request):
        reports = self.get_queryset()
        month = request.query_params.get("month") or "all"
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="reports_{month}.csv"'
        writer = csv.writer(response)
        writer.writerow(
            [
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
    
                "Closure Date",
                "Placement Count",
                "Sheet Link",
                "Remarks",
            ]
        )
        for r in reports:
            pending = list(r.pending_students.all())
            fee_names = ", ".join(p.name for p in pending if p.kind == PendingStudent.Kind.FEE)
            drop_names = ", ".join(p.name for p in pending if p.kind == PendingStudent.Kind.DROPOUT)
            writer.writerow(
                [
                    r.month,
                    r.trainer.name,
                    r.batch_name,
                    r.coordinator,
                    r.student_count,
                    r.total_hours,
                   
                    r.fee_status,
                
                    r.task_status,
                    r.module_status,
                    r.drop_out_count,
                
                
                    r.expected_closure_date or "",
                    r.placement_count,
                    r.sheet_link,
                    r.remarks,
                ]
            )
        return response
