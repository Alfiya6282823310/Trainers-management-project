from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers
from rest_framework.validators import UniqueTogetherValidator

from .models import PendingStudent, Report, Session, Trainer

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "email", "is_staff", "is_superuser"]


class SessionSerializer(serializers.ModelSerializer):
    trainer_name = serializers.CharField(source="trainer.name", read_only=True)

    class Meta:
        model = Session
        fields = [
            "id",
            "trainer",
            "trainer_name",
            "time_slot",
            "batch_name",
            "start_date",
            "end_date",
            "remarks",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]
        validators = [
            UniqueTogetherValidator(
                queryset=Session.objects.all(),
                fields=["trainer", "time_slot", "start_date"],
                message="This trainer already has a session in that time slot starting on this date.",
            )
        ]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError(
                {"end_date": "End date cannot be before start date."}
            )
        return attrs


class NestedSessionSerializer(serializers.ModelSerializer):
    """Used inside TrainerSerializer when saving sessions together with a trainer."""

    class Meta:
        model = Session
        fields = ["id", "time_slot", "batch_name", "start_date", "end_date", "remarks"]

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError(
                {"end_date": "End date cannot be before start date."}
            )
        return attrs


class TrainerSerializer(serializers.ModelSerializer):
    sessions = NestedSessionSerializer(many=True, required=False)
    batch_count = serializers.IntegerField(source="sessions.count", read_only=True)

    class Meta:
        model = Trainer
        fields = [
            "id",
            "name",
            "skills",
            "email",
            "phone",
            "status",
            "batch_count",
            "sessions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    @transaction.atomic
    def create(self, validated_data):
        sessions_data = validated_data.pop("sessions", [])
        trainer = Trainer.objects.create(**validated_data)
        for item in sessions_data:
            Session.objects.create(trainer=trainer, **item)
        return trainer

    @transaction.atomic
    def update(self, instance, validated_data):
        sessions_data = validated_data.pop("sessions", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if sessions_data is not None:
            instance.sessions.all().delete()
            for item in sessions_data:
                Session.objects.create(trainer=instance, **item)
        return instance



class ReportSerializer(serializers.ModelSerializer):
    trainer_name = serializers.CharField(
        source="trainer.name", read_only=True
    )

    created_by_username = serializers.CharField(
        source="created_by.username",
        read_only=True,
        default=None
    )

    # Frontend sends pending student names through this field.
    fee_pending_students = serializers.ListField(
        child=serializers.CharField(max_length=120),
        required=False
    )

    # Automatically calculated fields.
    pending_student_count = serializers.SerializerMethodField()
    completed_student_count = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = [
            "id",
            "month",
            "trainer",
            "trainer_name",
            "batch_name",
            "coordinator",
            "student_count",
            "completed_student_count",
            "pending_student_count",
            "total_hours",
            "fee_status",
            "fee_remarks",
            "fee_pending_students",
            "task_status",
            "module_status",
            "drop_out_count",
            "expected_closure_date",
            "placement_count",
            "sheet_link",
            "remarks",
            "created_by",
            "created_by_username",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "fee_status",
            "created_by",
            "created_at",
            "updated_at",
        ]

        validators = [
            UniqueTogetherValidator(
                queryset=Report.objects.all(),
                fields=["month", "trainer", "batch_name"],
                message="A report for this month, trainer, and batch already exists."
            )
        ]

    def get_pending_student_count(self, obj):
        return obj.pending_students.filter(
            kind=PendingStudent.Kind.FEE
        ).count()

    def get_completed_student_count(self, obj):
        pending_count = self.get_pending_student_count(obj)
        return max(obj.student_count - pending_count, 0)

    def validate(self, attrs):
        student_count = attrs.get(
            "student_count",
            self.instance.student_count if self.instance else 0
        )

        if "fee_pending_students" in attrs:
            pending_names = attrs["fee_pending_students"]
        elif self.instance:
            pending_names = list(
                self.instance.pending_students.filter(
                    kind=PendingStudent.Kind.FEE
                ).values_list("name", flat=True)
            )
        else:
            pending_names = []

        clean_names = [
            name.strip() for name in pending_names if name.strip()
        ]

        if len(clean_names) > student_count:
            raise serializers.ValidationError({
                "fee_pending_students":
                "Pending student count cannot exceed total student count."
            })

        attrs["fee_pending_students"] = clean_names
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)

        data["fee_pending_students"] = list(
            instance.pending_students.filter(
                kind=PendingStudent.Kind.FEE
            ).values_list("name", flat=True)
        )

        return data

    def sync_pending_students(self, report, names):
        report.pending_students.filter(
            kind=PendingStudent.Kind.FEE
        ).delete()

        PendingStudent.objects.bulk_create([
            PendingStudent(
                report=report,
                kind=PendingStudent.Kind.FEE,
                name=name
            )
            for name in names
        ])

    @transaction.atomic
    def create(self, validated_data):
        pending_names = validated_data.pop(
            "fee_pending_students", []
        )

        # Automatically determine fee status.
        validated_data["fee_status"] = (
            Report.BinaryStatus.PENDING
            if pending_names
            else Report.BinaryStatus.COMPLETED
        )

        report = Report.objects.create(**validated_data)

        self.sync_pending_students(report, pending_names)

        return report

    @transaction.atomic
    def update(self, instance, validated_data):
        pending_names = validated_data.pop(
            "fee_pending_students", None
        )

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.save()

        # Update names only if the frontend sends the field.
        if pending_names is not None:
            self.sync_pending_students(instance, pending_names)

        # Check the actual pending student records.
        has_pending = instance.pending_students.filter(
            kind=PendingStudent.Kind.FEE
        ).exists()

        instance.fee_status = (
            Report.BinaryStatus.PENDING
            if has_pending
            else Report.BinaryStatus.COMPLETED
        )

        instance.save(update_fields=["fee_status", "updated_at"])

        return instance

