"""Календарные сетки с понедельника по воскресенье."""

from calendar import Calendar
from datetime import date


def month_weeks(month):
    return [
        [month.replace(day=day) if day else None for day in week]
        for week in Calendar().monthdayscalendar(month.year, month.month)
    ]


def week_containing(day):
    monday = day.toordinal() - day.weekday()
    return [
        date.fromordinal(ordinal) if ordinal <= date.max.toordinal() else None
        for ordinal in range(monday, monday + 7)
    ]


def shift_day(day, days):
    ordinal = day.toordinal() + days
    return date.fromordinal(ordinal) if 1 <= ordinal <= date.max.toordinal() else None
