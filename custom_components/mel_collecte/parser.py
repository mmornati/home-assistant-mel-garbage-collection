"""Lecture des créneaux de collecte publiés par la MEL.

Les créneaux suivent le format des horaires d'OpenStreetMap, avec en plus un
rythme en semaines :

    Th 13:15-20:15
    Tu,Fr 18:30-23:59
    week 1-53/2 We 05:00-13:00
    Apr-Oct Mo 06:00-13:00
    2027 week 1-53/2 Th 05:50-12:50
    2026 Dec 31 05:50-12:50

Comme dans le format d'origine, plusieurs règles se séparent par « ; » et une
règle écrite plus loin remplace les précédentes pour les jours qu'elle couvre.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Dict, List

from .opening_hours import DateRange, _parse_dates, _parse_weekdays, _range_covers

WEEK_PATTERN = re.compile(r"week\s+(\d+)-(\d+)(?:/(\d+))?", re.IGNORECASE)
TIME_RANGE_PATTERN = re.compile(r"(\d{1,2}:\d{2})-(\d{1,2}:\d{2})")
_YEAR = re.compile(r"^\d{4}$")


@dataclass
class _Rule:
    """Une règle : les jours couverts et les créneaux de collecte ces jours-là."""

    # jour de la semaine -> rangs dans le mois ; None : tous les jours
    weekdays: dict[int, set[int]] | None
    weeks: tuple[int, int, int] | None = None
    year: int | None = None
    date_ranges: list[DateRange] = field(default_factory=list)
    slots: list[tuple[time, time]] = field(default_factory=list)

    def covers(self, day: date) -> bool:
        if self.year is not None and day.year != self.year:
            return False
        if self.weekdays is not None:
            if day.weekday() not in self.weekdays:
                return False
            ranks = self.weekdays[day.weekday()]
            if ranks and (day.day - 1) // 7 + 1 not in ranks:
                return False
        if self.date_ranges and not any(
            _range_covers(day, date_range) for date_range in self.date_ranges
        ):
            return False
        return _week_matches(day.isocalendar()[1], self.weeks)


def _parse_rule(text: str) -> _Rule | None:
    """Lit une règle ; renvoie None si elle ne désigne aucun jour ou aucune heure."""
    weeks = None
    week_info = WEEK_PATTERN.search(text)
    if week_info:
        week_start = max(1, min(53, int(week_info.group(1))))
        week_end = max(1, min(53, int(week_info.group(2))))
        interval = max(1, int(week_info.group(3) or 1))
        if week_start > week_end:
            week_start, week_end = week_end, week_start
        weeks = (week_start, week_end, interval)
        text = text[: week_info.start()] + " " + text[week_info.end() :]

    slots = [
        (_parse_time(start), _parse_time(end))
        for start, end in TIME_RANGE_PATTERN.findall(text)
    ]
    tokens = [token for token in text.split() if not TIME_RANGE_PATTERN.search(token)]
    closed = "off" in tokens
    if not slots and not closed:
        return None
    tokens = [token for token in tokens if token != "off"]

    weekdays = None
    for index, token in enumerate(tokens):
        weekdays = _parse_weekdays(token)
        if weekdays is not None:
            del tokens[index]
            break
    rule = _Rule(weekdays=weekdays, weeks=weeks, slots=[] if closed else slots)
    if len(tokens) == 1 and _YEAR.match(tokens[0]):
        rule.year = int(tokens.pop())
    if tokens:
        dates = _parse_dates(" ".join(tokens))
        if dates is None and weekdays is None:
            return None
        # avec un jour de la semaine, une période illisible est ignorée : mieux
        # vaut une collecte de trop dans le calendrier qu'une collecte manquée
        rule.date_ranges = dates or []
    if weekdays is None and not rule.date_ranges:
        return None  # ni jour de la semaine ni date : la règle ne désigne rien
    return rule


def parse_schedule(
    schedule: str, start: datetime, end: datetime
) -> List[Dict[str, datetime]]:
    """Convertit une chaîne d'horaire Publidata en occurrences."""
    rules: list[_Rule] = []
    for chunk in schedule.split(";"):
        try:
            rule = _parse_rule(chunk)
        except ValueError:
            # heure impossible (« 25:00 ») : la règle est ignorée
            rule = None
        if rule is not None:
            rules.append(rule)
    if not rules:
        return []

    tz = start.tzinfo
    occurrences: List[Dict[str, datetime]] = []
    current = start
    while current <= end:
        day = current.date()
        rule = next((item for item in reversed(rules) if item.covers(day)), None)
        for start_time, end_time in sorted(rule.slots) if rule else []:
            occ_start = datetime.combine(day, start_time, tzinfo=tz)
            occ_end = datetime.combine(day, end_time, tzinfo=tz)
            if occ_end <= occ_start:
                occ_end += timedelta(days=1)
            if occ_end >= start:
                occurrences.append({"start": occ_start, "end": occ_end})
        current += timedelta(days=1)
    return occurrences


def _parse_time(value: str) -> time:
    hour, minute = map(int, value.split(":"))
    if hour == 24 and minute == 0:
        return time(0, 0)  # minuit : la fin tombe le lendemain
    return time(hour, minute)


def _week_matches(week_number: int, weeks: tuple[int, int, int] | None) -> bool:
    if not weeks:
        return True
    week_start, week_end, interval = weeks
    if week_number < week_start or week_number > week_end:
        return False
    return (week_number - week_start) % interval == 0
