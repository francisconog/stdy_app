"""Read-mostly admin screens for inspecting study data. Records come from study.services, not from here."""
from django.contrib import admin

from study.models import Attempt, Card, FsrsProfile, QuestionRecord, ReviewLog, StudySession


@admin.register(FsrsProfile)
class FsrsProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "desired_retention", "maximum_interval_days", "optimized_at"]


@admin.register(StudySession)
class StudySessionAdmin(admin.ModelAdmin):
    list_display = ["user", "mode", "edition", "started_at", "ended_at"]
    list_filter = ["mode"]


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    list_display = ["user", "question", "mode", "response", "is_correct", "time_spent_ms", "subject", "created_at"]
    list_filter = ["mode", "is_correct", "question__edition__exam"]
    search_fields = ["question__uid", "user__username"]
    raw_id_fields = ["question", "session"]
    readonly_fields = [f.name for f in Attempt._meta.fields]


@admin.register(QuestionRecord)
class QuestionRecordAdmin(admin.ModelAdmin):
    list_display = ["user", "question", "times_seen", "times_correct", "last_seen_at", "last_correct", "flagged"]
    list_filter = ["flagged", "last_correct"]
    search_fields = ["question__uid", "user__username"]
    raw_id_fields = ["question"]


@admin.register(Card)
class CardAdmin(admin.ModelAdmin):
    list_display = ["user", "subject", "question", "state", "stability", "difficulty", "due", "reps", "lapses",
                    "suspended"]
    list_filter = ["state", "suspended", "subject__course__field"]
    search_fields = ["subject__id", "question__uid", "user__username"]
    raw_id_fields = ["question"]


@admin.register(ReviewLog)
class ReviewLogAdmin(admin.ModelAdmin):
    list_display = ["user", "card", "rating", "state_before", "reviewed_at", "due_after"]
    list_filter = ["rating"]
    readonly_fields = [f.name for f in ReviewLog._meta.fields]
