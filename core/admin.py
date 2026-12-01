from django.contrib import admin

from .models import PendingStudent, Report, Session, Trainer


class SessionInline(admin.TabularInline):
    model = Session
    extra = 0


@admin.register(Trainer)
class TrainerAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "skills", "email", "phone", "status"]
    search_fields = ["name", "skills", "email"]
    inlines = [SessionInline]


class PendingStudentInline(admin.TabularInline):
    model = PendingStudent
    extra = 0


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["id", "month", "trainer", "batch_name", "fee_status"]
    list_filter = ["month", "fee_status"]
    inlines = [PendingStudentInline]
