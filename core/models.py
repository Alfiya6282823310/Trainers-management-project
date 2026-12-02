from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models

month_validator = RegexValidator(
    regex=r"^\d{4}-(0[1-9]|1[0-2])$",
    message="Month must be in YYYY-MM format (e.g. 2026-11).",
)


class Trainer(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "Active", "Active"
        INACTIVE = "Inactive", "Inactive"

    name = models.CharField(max_length=120)
    skills = models.CharField(max_length=255, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=20, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Session(models.Model):
    class TimeSlot(models.TextChoices):
        SLOT_08_10 = "08-10", "8 AM - 10 AM"
        SLOT_10_12 = "10-12", "10 AM - 12 PM"
        SLOT_12_14 = "12-14", "12 PM - 2 PM"
        SLOT_14_16 = "14-16", "2 PM - 4 PM"
        SLOT_16_18 = "16-18", "4 PM - 6 PM"
        SLOT_19_21 = "19-21", "7 PM - 9 PM"

    trainer = models.ForeignKey(Trainer, on_delete=models.CASCADE, related_name="sessions")
    time_slot = models.CharField(max_length=5, choices=TimeSlot.choices)
    batch_name = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    remarks = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["time_slot", "start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["trainer", "time_slot", "start_date"],
                name="unique_trainer_slot_start",
            )
        ]

    def clean(self):
        # Validate date range
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({
                "end_date": "End date cannot be before start date."
            })

        # Check overlapping assignments for the same trainer and time slot
        if (
            self.trainer_id
            and self.time_slot
            and self.start_date
            and self.end_date
        ):
            overlapping_sessions = Session.objects.filter(
                trainer_id=self.trainer_id,
                time_slot=self.time_slot,
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            ).exclude(pk=self.pk)

            if overlapping_sessions.exists():
                raise ValidationError({
                    "time_slot": (
                        "This trainer already has another batch assigned "
                        "to this time slot during the selected date range."
                    )
                })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


    def __str__(self):
        return f"{self.trainer.name} | {self.time_slot} | {self.batch_name}"


class Report(models.Model):
    class BinaryStatus(models.TextChoices):
        COMPLETED = "Completed", "Completed"
        PENDING = "Pending", "Pending"

    class ProgressStatus(models.TextChoices):
        PENDING = "Pending", "Pending"
        IN_PROGRESS = "In Progress", "In Progress"
        COMPLETED = "Completed", "Completed"

    month = models.CharField(max_length=7, db_index=True, validators=[month_validator])
    trainer = models.ForeignKey(Trainer, on_delete=models.PROTECT, related_name="reports")
    batch_name = models.CharField(max_length=120)
    coordinator = models.CharField(max_length=120, blank=True, default="")

    student_count = models.PositiveIntegerField(default=0)
    total_hours = models.PositiveIntegerField(default=0)
    fee_status = models.CharField(max_length=12,choices=BinaryStatus.choices,default=BinaryStatus.PENDING)
    fee_remarks=models.CharField(max_length=120)

   

    task_status = models.CharField(
        max_length=12, choices=ProgressStatus.choices, default=ProgressStatus.PENDING
    )
    module_status = models.CharField(
        max_length=12, choices=ProgressStatus.choices, default=ProgressStatus.PENDING
    )

    drop_out_count = models.PositiveIntegerField(default=0)
   

    expected_closure_date = models.DateField(null=True, blank=True)
    placement_count = models.PositiveIntegerField(default=0)
    sheet_link = models.URLField(blank=True, default="")
    remarks = models.TextField(blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-month", "trainer__name", "batch_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["month", "trainer", "batch_name"],
                name="unique_month_trainer_batch",
            )
        ]

    def __str__(self):
        return f"{self.month} - {self.trainer.name} - {self.batch_name}"


class PendingStudent(models.Model):
    class Kind(models.TextChoices):
        FEE = "fee", "fee"
        DROPOUT = "dropout", "dropout"

    report = models.ForeignKey(
        Report, on_delete=models.CASCADE, related_name="pending_students"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.report_id} ({self.kind}): {self.name}"
