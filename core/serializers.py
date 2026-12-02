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
    trainer_name = serializers.CharField(
        source="trainer.name",
        read_only=True
    )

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
                message=(
                    "This trainer already has a session in that "
                    "time slot starting on this date."
                ),
            )
        ]

    def validate(self, attrs):
        start = attrs.get(
            "start_date",
            getattr(self.instance, "start_date", None)
        )

        end = attrs.get(
            "end_date",
            getattr(self.instance, "end_date", None)
        )

        trainer = attrs.get(
            "trainer",
            getattr(self.instance, "trainer", None)
        )

        time_slot = attrs.get(
            "time_slot",
            getattr(self.instance, "time_slot", None)
        )

        if start and end and end < start:
            raise serializers.ValidationError({
                "end_date": "End date cannot be before start date."
            })

        if trainer and time_slot and start and end:
            overlapping_sessions = Session.objects.filter(
                trainer=trainer,
                time_slot=time_slot,
                start_date__lte=end,
                end_date__gte=start,
            )

            if self.instance:
                overlapping_sessions = overlapping_sessions.exclude(
                    pk=self.instance.pk
                )

            if overlapping_sessions.exists():
                raise serializers.ValidationError({
                    "time_slot": (
                        "This trainer already has another batch assigned "
                        "to this time slot during the selected date range."
                    )
                })

        return attrs


class NestedSessionSerializer(serializers.ModelSerializer):
    """Used inside TrainerSerializer when saving sessions with a trainer."""

    class Meta:
        model = Session
        fields = [
            "id",
            "time_slot",
            "batch_name",
            "start_date",
            "end_date",
            "remarks",
        ]

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({
                "end_date": "End date cannot be before start date."
            })

        return attrs


class TrainerSerializer(serializers.ModelSerializer):
    sessions = NestedSessionSerializer(many=True, required=False)
    batch_count = serializers.IntegerField(
        source="sessions.count",
        read_only=True
    )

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
            Session.objects.create(
                trainer=trainer,
                **item
            )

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
                Session.objects.create(
                    trainer=instance,
                    **item
                )

        return instance

    def validate(self, attrs):
        sessions = attrs.get("sessions", [])

        for index, session in enumerate(sessions):
            for other in sessions[index + 1:]:
                same_slot = (
                    session["time_slot"] == other["time_slot"]
                )

                overlapping_dates = (
                    session["start_date"] <= other["end_date"]
                    and session["end_date"] >= other["start_date"]
                )

                if same_slot and overlapping_dates:
                    raise serializers.ValidationError({
                        "sessions": (
                            "A trainer cannot have two batches in the "
                            "same time slot during overlapping dates."
                        )
                    })

        return attrs


class ReportSerializer(serializers.ModelSerializer):
    trainer_name = serializers.CharField(
        source="trainer.name",
        read_only=True
    )

    created_by_username = serializers.CharField(
        source="created_by.username",
        read_only=True,
        default=None
    )

    # Names of students whose fees are pending.
    fee_pending_students = serializers.ListField(
        child=serializers.CharField(max_length=120),
        required=False
    )

    # Names of students who dropped out.
    dropout_students = serializers.ListField(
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
            "dropout_students",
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
                message=(
                    "A report for this month, trainer, and batch "
                    "already exists."
                ),
            )
        ]

    def get_pending_student_count(self, obj):
        return obj.pending_students.filter(
            kind=PendingStudent.Kind.FEE
        ).count()

    def get_completed_student_count(self, obj):
        pending_count = self.get_pending_student_count(obj)

        return max(
            obj.student_count - pending_count,
            0
        )

    def validate(self, attrs):
        student_count = attrs.get(
            "student_count",
            self.instance.student_count if self.instance else 0
        )

        # Validate fee-pending student names.
        fee_field_was_sent = "fee_pending_students" in attrs

        if fee_field_was_sent:
            pending_names = attrs["fee_pending_students"]

        elif self.instance:
            pending_names = list(
                self.instance.pending_students.filter(
                    kind=PendingStudent.Kind.FEE
                ).values_list("name", flat=True)
            )

        else:
            pending_names = []

        clean_fee_names = [
            name.strip()
            for name in pending_names
            if name.strip()
        ]

        if len(clean_fee_names) > student_count:
            raise serializers.ValidationError({
                "fee_pending_students": (
                    "Pending student count cannot exceed "
                    "total student count."
                )
            })

        # Only add this field when the frontend actually sends it.
        # This prevents existing names from being erased during updates.
        if fee_field_was_sent:
            attrs["fee_pending_students"] = clean_fee_names

        # Validate dropout student names.
        if "dropout_students" in attrs:
            clean_dropout_names = [
                name.strip()
                for name in attrs["dropout_students"]
                if name.strip()
            ]

            attrs["dropout_students"] = clean_dropout_names

            # Automatically calculate dropout count from names.
            attrs["drop_out_count"] = len(clean_dropout_names)

        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)

        # Return fee-pending student names.
        data["fee_pending_students"] = list(
            instance.pending_students.filter(
                kind=PendingStudent.Kind.FEE
            ).values_list("name", flat=True)
        )

        # Return dropout student names.
        data["dropout_students"] = list(
            instance.pending_students.filter(
                kind=PendingStudent.Kind.DROPOUT
            ).values_list("name", flat=True)
        )

        return data

    def sync_pending_students(self, report, names, kind):
        # Delete existing records only for the specified category.
        report.pending_students.filter(
            kind=kind
        ).delete()

        # Create the updated student records.
        PendingStudent.objects.bulk_create([
            PendingStudent(
                report=report,
                kind=kind,
                name=name
            )
            for name in names
        ])

    @transaction.atomic
    def create(self, validated_data):
        fee_names = validated_data.pop(
            "fee_pending_students",
            []
        )

        dropout_names = validated_data.pop(
            "dropout_students",
            None
        )

        # Automatically determine fee status.
        validated_data["fee_status"] = (
            Report.BinaryStatus.PENDING
            if fee_names
            else Report.BinaryStatus.COMPLETED
        )

        # Create report.
        report = Report.objects.create(**validated_data)

        # Save fee-pending students.
        self.sync_pending_students(
            report,
            fee_names,
            PendingStudent.Kind.FEE
        )

        # Save dropout students only if the field was provided.
        if dropout_names is not None:
            self.sync_pending_students(
                report,
                dropout_names,
                PendingStudent.Kind.DROPOUT
            )

        return report

    @transaction.atomic
    def update(self, instance, validated_data):
        fee_names = validated_data.pop(
            "fee_pending_students",
            None
        )

        dropout_names = validated_data.pop(
            "dropout_students",
            None
        )

        # Update normal report fields.
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        # If dropout names are provided, calculate the count.
        if dropout_names is not None:
            instance.drop_out_count = len(dropout_names)

        instance.save()

        # Update fee-pending students only if the field was provided.
        if fee_names is not None:
            self.sync_pending_students(
                instance,
                fee_names,
                PendingStudent.Kind.FEE
            )

        # Update dropout students only if the field was provided.
        if dropout_names is not None:
            self.sync_pending_students(
                instance,
                dropout_names,
                PendingStudent.Kind.DROPOUT
            )

        # Recalculate fee status using actual pending records.
        has_pending = instance.pending_students.filter(
            kind=PendingStudent.Kind.FEE
        ).exists()

        instance.fee_status = (
            Report.BinaryStatus.PENDING
            if has_pending
            else Report.BinaryStatus.COMPLETED
        )

        instance.save(
            update_fields=["fee_status", "updated_at"]
        )

        return instance