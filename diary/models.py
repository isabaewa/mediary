"""Модели и ограничения целостности: препараты, отдельные приёмы и дневник."""

from datetime import datetime, time
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Medication(models.Model):
    """Модель лекарственного препарата/курса"""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='medications',
        verbose_name=_('Владелец'),
    )
    name = models.CharField(max_length=100, verbose_name=_('Название препарата'))
    release_form = models.CharField(max_length=100, blank=True, verbose_name=_('Форма выпуска'))
    strength = models.CharField(
        max_length=100, blank=True, verbose_name=_('Содержание действующего вещества')
    )
    purpose = models.CharField(max_length=200, blank=True, verbose_name=_('Назначение'))
    as_needed = models.BooleanField(default=False, verbose_name=_('По необходимости'))
    daily_doses = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        verbose_name=_('Приёмов в день'),
    )
    scheduled_times = models.JSONField(
        default=list, blank=True, verbose_name=_('Необязательное время приёмов')
    )
    dosage = models.CharField(max_length=100, verbose_name=_('Дозировка / Форма приёма'))
    frequency = models.CharField(max_length=100, blank=True, verbose_name=_('Примечание к приёму'))
    start_date = models.DateField(null=True, blank=True, verbose_name=_('Дата начала курса'))
    end_date = models.DateField(null=True, blank=True, verbose_name=_('Дата окончания курса'))

    stopped_on = models.DateField(null=True, blank=True, verbose_name=_('Курс завершён досрочно'))

    # Ограничения БД действуют и при записи вне ModelForm.
    class Meta:
        verbose_name = _('Препарат')
        verbose_name_plural = _('Препараты')
        constraints = [
            models.CheckConstraint(
                condition=models.Q(as_needed=True)
                | (
                    models.Q(start_date__isnull=False, end_date__isnull=False)
                    & models.Q(end_date__gte=models.F('start_date'))
                ),
                name='medication_valid_dates',
            ),
            models.CheckConstraint(
                condition=models.Q(daily_doses__gte=1, daily_doses__lte=12),
                name='medication_doses_range',
            ),
        ]

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError(
                {'end_date': _('Дата окончания курса не может быть раньше даты начала!')}
            )

        values = self.scheduled_times
        if not isinstance(values, list) or len(values) > (self.daily_doses or 0):
            raise ValidationError(
                {'scheduled_times': _('Количество времён не должно превышать количество приёмов.')}
            )
        nonempty = []
        for value in values:
            if value is not None:
                try:
                    parsed = time.fromisoformat(value)
                except (ValueError, TypeError):
                    raise ValidationError({'scheduled_times': _('Укажите корректное время.')})
                if parsed.second or parsed.microsecond or parsed.tzinfo:
                    raise ValidationError(
                        {'scheduled_times': _('Время указывается в часах и минутах.')}
                    )
                nonempty.append(parsed)
        if len(nonempty) != len(set(nonempty)):
            raise ValidationError({'scheduled_times': _('Время приёмов не должно повторяться.')})

    @property
    def is_active_course(self):
        today = timezone.localdate()
        return (
            not self.as_needed
            and self.stopped_on is None
            and self.start_date <= today <= self.end_date
        )

    @property
    def can_repeat_course(self):
        return not self.as_needed and (
            self.stopped_on is not None or self.end_date < timezone.localdate()
        )

    @property
    def course_status(self):
        if self.as_needed:
            return _('По необходимости')
        if self.stopped_on:
            return _('Курс завершён досрочно')
        today = timezone.localdate()
        if today < self.start_date:
            return _('Курс ещё не начался')
        if today > self.end_date:
            return _('Курс завершён')
        return _('Активный курс')

    def __str__(self):
        return self.name


class MedicationIntake(models.Model):
    """Модель конкретного запланированного приёма лекарства"""

    medication = models.ForeignKey(
        Medication, on_delete=models.CASCADE, related_name='intakes', verbose_name=_('Препарат')
    )
    date = models.DateField(verbose_name=_('Дата приёма'))
    slot = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1)], verbose_name=_('Номер приёма')
    )
    reason = models.CharField(max_length=300, blank=True, verbose_name=_('Причина приёма'))
    is_extra = models.BooleanField(default=False, verbose_name=_('Дополнительный приём'))
    taken_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_('Фактическое время приёма')
    )
    scheduled_time = models.TimeField(
        null=True, blank=True, verbose_name=_('Запланированное время приёма')
    )
    marked_at = models.DateTimeField(null=True, editable=False)
    taken = models.BooleanField(default=False, verbose_name=_('Статус приёма (Выполнен)'))

    # Ограничения БД действуют и при записи вне ModelForm.
    class Meta:
        verbose_name = _('Запланированный приём')
        verbose_name_plural = _('Запланированные приёмы')
        ordering = ['date', 'slot']
        constraints = [
            models.UniqueConstraint(
                fields=['medication', 'date', 'scheduled_time'], name='unique_medication_intake'
            ),
            models.UniqueConstraint(
                fields=['medication', 'date', 'slot'], name='unique_daily_intake_slot'
            ),
            models.CheckConstraint(condition=models.Q(slot__gte=1), name='intake_positive_slot'),
            models.CheckConstraint(
                condition=models.Q(taken=True) | models.Q(taken_at__isnull=True),
                name='intake_time_requires_taken',
            ),
        ]

    @property
    def is_overdue(self):
        if self.taken or self.medication.as_needed or self.is_extra:
            return False
        now = timezone.localtime()
        if self.date < now.date():
            return True
        if self.scheduled_time:
            scheduled = timezone.make_aware(datetime.combine(self.date, self.scheduled_time))
            return scheduled < now
        return False

    def __str__(self):
        status = _('Принято') if self.taken else _('Ожидает')
        return _('%(value1)s — %(value2)s, приём %(value3)s (%(value4)s)') % {
            'value1': self.medication.name,
            'value2': self.date,
            'value3': self.slot,
            'value4': status,
        }


class HealthEntry(models.Model):
    """Модель записи в дневнике самочувствия"""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='health_entries',
        verbose_name=_('Владелец'),
    )
    date = models.DateField(verbose_name=_('Дата записи'))
    recorded_at = models.DateTimeField(null=True, editable=False)
    mood = models.CharField(
        choices=[
            (v, _(v)) for v in ['Отличное', 'Хорошее', 'Нормальное', 'Плохое', 'Очень плохое']
        ],
        max_length=20,
        verbose_name=_('Настроение'),
    )
    condition = models.CharField(
        choices=[(v, _(v)) for v in ['Отличное', 'Нормальное', 'Плохое']],
        max_length=20,
        verbose_name=_('Общее состояние'),
    )
    symptoms = models.TextField(default='Нет симптомов', verbose_name=_('Симптомы'))
    pain_intensity = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(10)],
        verbose_name=_('Интенсивность боли (0-10)'),
    )
    note = models.TextField(blank=True, null=True, verbose_name=_('Заметка'))
    bowel_absent = models.BooleanField(default=False, verbose_name=_('Стула не было'))
    sleep_duration = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MaxValueValidator(1440)],
        verbose_name=_('Длительность сна'),
    )
    sleep_quality = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        choices=[
            (1, _('Очень плохое (1)')),
            (2, _('Плохое (2)')),
            (3, _('Среднее (3)')),
            (4, _('Хорошее (4)')),
            (5, _('Отличное (5)')),
        ],
        verbose_name=_('Качество сна'),
    )
    sleep_bedtime = models.TimeField(null=True, blank=True, verbose_name=_('Время засыпания'))
    sleep_wake_time = models.TimeField(null=True, blank=True, verbose_name=_('Время пробуждения'))

    @property
    def sleep_duration_display(self):
        if self.sleep_duration is None:
            return ''
        hours, minutes = divmod(self.sleep_duration, 60)
        return _('%(hours)s ч %(minutes)s мин') % {'hours': hours, 'minutes': minutes}

    @property
    def has_sleep_observation(self):
        return any(
            value is not None
            for value in (
                self.sleep_duration,
                self.sleep_quality,
                self.sleep_bedtime,
                self.sleep_wake_time,
            )
        )

    # Ограничения БД действуют и при записи вне ModelForm.
    class Meta:
        verbose_name = _('Запись самочувствия')
        verbose_name_plural = _('Записи самочувствия')
        ordering = ['-date']
        constraints = [
            models.UniqueConstraint(fields=['owner', 'date'], name='unique_owner_health_date'),
            models.CheckConstraint(
                condition=models.Q(pain_intensity__gte=0, pain_intensity__lte=10),
                name='health_pain_range',
            ),
        ]

    def __str__(self):
        return _('Состояние за %(value1)s (%(value2)s)') % {
            'value1': self.date,
            'value2': self.get_condition_display(),
        }


class DiaryPreferences(models.Model):
    """Настройки видимости полей для одного пользователя."""

    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='diary_preferences'
    )
    show_note = models.BooleanField(default=True, verbose_name=_('Дополнительная заметка'))
    show_sleep = models.BooleanField(default=False, verbose_name=_('Сон'))
    show_bowel = models.BooleanField(default=False, verbose_name=_('Наблюдение за стулом'))


class EmailVerification(models.Model):
    """Адрес восстановления и данные последней ссылки подтверждения."""

    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_verification'
    )
    confirmed_email = models.EmailField(blank=True)
    pending_email = models.EmailField(blank=True)
    token_digest = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    def clear_request(self):
        self.pending_email = ''
        self.token_digest = ''
        self.expires_at = None


class BowelEvent(models.Model):
    entry = models.ForeignKey(HealthEntry, on_delete=models.CASCADE, related_name='bowel_events')
    time = models.TimeField(null=True, blank=True, verbose_name=_('Время события'))
    bristol_type = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        choices=[(value, str(value)) for value in range(1, 8)],
        verbose_name=_('Тип по Бристольской шкале'),
    )
    note = models.CharField(max_length=300, blank=True, verbose_name=_('Примечания'))

    class Meta:
        ordering = ['pk']


class BodyMeasurement(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='body_measurements'
    )
    date = models.DateField(verbose_name=_('Дата'))
    recorded_at = models.DateTimeField(null=True, editable=False)
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name=_('Вес, кг'),
    )
    height_cm = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name=_('Рост, см'),
    )

    class Meta:
        ordering = ['-date', '-pk']
        indexes = [models.Index(fields=['owner', '-date'], name='body_measurement_owner_date')]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(weight_kg__isnull=False) | models.Q(height_cm__isnull=False),
                name='body_measurement_has_value',
            ),
            models.CheckConstraint(
                condition=(models.Q(weight_kg__isnull=True) | models.Q(weight_kg__gt=0))
                & (models.Q(height_cm__isnull=True) | models.Q(height_cm__gt=0)),
                name='body_measurement_positive',
            ),
        ]


class ReportExport(models.Model):
    """Метаданные сформированного отчёта для личного журнала."""

    class Kind(models.TextChoices):
        INTAKES = 'intakes', _('Приёмы препаратов')
        ENTRIES = 'entries', _('Дневник самочувствия')
        BOTH = 'both', _('Приёмы и самочувствие')

    class Layout(models.TextChoices):
        DETAILED = 'detailed', _('Подробное')
        TABLE = 'table', _('Таблица')

    class FileFormat(models.TextChoices):
        PDF = 'pdf', 'PDF'
        XLSX = 'xlsx', 'Excel'

    class Observation(models.TextChoices):
        SLEEP = 'sleep', _('Сон')
        BOWEL = 'bowel', _('Стул')
        WEIGHT = 'weight', _('Вес')
        HEIGHT = 'height', _('Рост')

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='report_exports'
    )
    generated_at = models.DateTimeField()
    kind = models.CharField(max_length=7, choices=Kind.choices)
    layout = models.CharField(max_length=8, choices=Layout.choices)
    file_format = models.CharField(max_length=4, choices=FileFormat.choices, default=FileFormat.PDF)
    date_from = models.DateField(null=True, blank=True)
    date_to = models.DateField(null=True, blank=True)
    query = models.CharField(max_length=200, blank=True)
    record_count = models.PositiveIntegerField()
    measurement_count = models.PositiveIntegerField(default=0)
    observations = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['-generated_at', '-pk']
        indexes = [models.Index(fields=['owner', '-generated_at'], name='report_export_owner_time')]

    @property
    def observation_labels(self):
        return [label for value, label in self.Observation.choices if value in self.observations]


class ReportSnapshot(models.Model):
    """Файл отчёта в том виде, в каком он был сформирован."""

    report = models.OneToOneField(
        ReportExport, on_delete=models.CASCADE, primary_key=True, related_name='snapshot'
    )
    filename = models.CharField(max_length=255)
    content = models.BinaryField()


class CatalogMedication(models.Model):
    """Справочные данные о препарате и статус их проверки."""

    class Status(models.TextChoices):
        PENDING = 'pending', _('На проверке')
        PUBLISHED = 'published', _('Опубликовано')
        REJECTED = 'rejected', _('Отклонено')

    name = models.CharField(max_length=100, verbose_name=_('Название препарата'))
    release_form = models.CharField(max_length=100, verbose_name=_('Форма выпуска'))
    strength = models.CharField(
        max_length=100, blank=True, verbose_name=_('Содержание действующего вещества')
    )
    source_url = models.URLField(
        max_length=500,
        validators=[URLValidator(schemes=['http', 'https'])],
        verbose_name=_('Ссылка на источник'),
    )
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.PENDING)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='catalog_suggestions',
    )

    class Meta:
        ordering = ['name', 'pk']
        indexes = [models.Index(fields=['status', 'name'], name='catalog_status_name')]

    def __str__(self):
        return self.name
