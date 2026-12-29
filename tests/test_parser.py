"""Tests pour le parser des horaires de collecte."""

from datetime import datetime, timezone

from custom_components.mel_collecte.parser import (
    parse_schedule,
    _parse_time,
    _week_matches,
)


class TestParseSchedule:
    """Tests de parse_schedule()."""

    def test_basic_thursday_schedule(self):
        """Parse un horaire simple le jeudi."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 1, 31, tzinfo=timezone.utc)
        schedule = "Th 13:15-20:15"
        result = parse_schedule(schedule, start, end)
        assert len(result) >= 1
        assert all(evt["start"].weekday() == 3 for evt in result)

    def test_empty_string_returns_empty_list(self):
        """Une chaîne vide retourne une liste vide."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 1, 31, tzinfo=timezone.utc)
        assert parse_schedule("", start, end) == []

    def test_whitespace_only_returns_empty_list(self):
        """Une chaîne avec seulement des espaces retourne une liste vide."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 1, 31, tzinfo=timezone.utc)
        assert parse_schedule("   ", start, end) == []

    def test_invalid_day_returns_empty_list(self):
        """Un jour invalide retourne une liste vide."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 1, 31, tzinfo=timezone.utc)
        assert parse_schedule("week 1-52/2 XX 09:00-12:00", start, end) == []

    def test_no_time_range_returns_empty_list(self):
        """Sans plage horaire, retourne une liste vide."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 1, 31, tzinfo=timezone.utc)
        assert parse_schedule("Th", start, end) == []

    def test_week_pattern_simple(self):
        """Parse un horaire avec semaine simple."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 12, 31, tzinfo=timezone.utc)
        schedule = "week 1-52/2 Th 05:50-12:50"
        result = parse_schedule(schedule, start, end)
        for evt in result:
            week_num = evt["start"].isocalendar()[1]
            assert (week_num - 1) % 2 == 0

    def test_week_pattern_boundary_week_53(self):
        """Parse un horaire avec semaine 53."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 12, 31, tzinfo=timezone.utc)
        schedule = "week 1-53 Th 05:50-12:50"
        result = parse_schedule(schedule, start, end)
        assert len(result) >= 1

    def test_overnight_collection(self):
        """Parse une collecte de nuit (fin < début)."""
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        end = datetime(2025, 1, 31, tzinfo=timezone.utc)
        schedule = "Th 22:00-05:00"
        result = parse_schedule(schedule, start, end)
        for evt in result:
            assert evt["end"] > evt["start"]

    def test_occurrence_filter_before_start(self):
        """Les occurrences qui finissent avant le début sont filtrées."""
        start = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)
        end = datetime(2025, 1, 31, tzinfo=timezone.utc)
        schedule = "We 05:00-12:00"
        result = parse_schedule(schedule, start, end)
        for evt in result:
            assert evt["end"] >= start


class TestParseTime:
    """Tests de _parse_time()."""

    def test_midnight(self):
        """Parse 00:00."""
        result = _parse_time("00:00")
        assert result.hour == 0
        assert result.minute == 0

    def test_end_of_day(self):
        """Parse 23:59."""
        result = _parse_time("23:59")
        assert result.hour == 23
        assert result.minute == 59

    def test_single_digit_hour(self):
        """Parse 9:00."""
        result = _parse_time("9:00")
        assert result.hour == 9
        assert result.minute == 0


class TestWeekMatches:
    """Tests de _week_matches()."""

    def test_none_weeks_returns_true(self):
        """Si weeks est None, retourne toujours True."""
        assert _week_matches(1, None) is True
        assert _week_matches(25, None) is True
        assert _week_matches(52, None) is True

    def test_week_outside_range_returns_false(self):
        """Une semaine en dehors de l'intervalle retourne False."""
        weeks = (10, 20, 1)
        assert _week_matches(5, weeks) is False
        assert _week_matches(25, weeks) is False

    def test_week_inside_interval_matches(self):
        """Une semaine dans l'intervalle avec interval correct."""
        weeks = (1, 52, 2)
        assert _week_matches(1, weeks) is True
        assert _week_matches(3, weeks) is True
        assert _week_matches(5, weeks) is True

    def test_week_inside_interval_no_match(self):
        """Une semaine dans l'intervalle mais interval ne match pas."""
        weeks = (1, 52, 3)
        assert _week_matches(2, weeks) is False
        assert _week_matches(5, weeks) is False

    def test_week_at_start_boundary(self):
        """Semaine exactement au début de l'intervalle."""
        weeks = (10, 20, 2)
        assert _week_matches(10, weeks) is True
        assert _week_matches(12, weeks) is True

    def test_week_at_end_boundary(self):
        """Semaine exactement à la fin de l'intervalle."""
        weeks = (10, 20, 2)
        assert _week_matches(20, weeks) is True


class TestRealSchedules:
    """Formats réellement publiés par la MEL."""

    START = datetime(2026, 12, 28, tzinfo=timezone.utc)  # un lundi
    END = datetime(2027, 1, 10, tzinfo=timezone.utc)

    def _days(self, schedule, start=None, end=None):
        result = parse_schedule(schedule, start or self.START, end or self.END)
        return [evt["start"].strftime("%a %d/%m") for evt in result]

    def test_weekday_list_keeps_every_day(self):
        """« Tu,Fr » : le mardi et le vendredi, pas seulement le mardi."""
        assert self._days("Tu,Fr 18:30-23:59") == [
            "Tue 29/12",
            "Fri 01/01",
            "Tue 05/01",
            "Fri 08/01",
        ]

    def test_weekday_range(self):
        """« Mo-We » couvre lundi, mardi et mercredi."""
        days = self._days(
            "Mo-We 06:00-13:00", end=datetime(2027, 1, 3, tzinfo=timezone.utc)
        )
        assert days == ["Mon 28/12", "Tue 29/12", "Wed 30/12"]

    def test_month_range_limits_the_season(self):
        """« Apr-Oct » : aucune collecte en hiver."""
        assert self._days("Apr-Oct We 06:00-13:00") == []
        summer = self._days(
            "Apr-Oct We 06:00-13:00",
            start=datetime(2026, 4, 1, tzinfo=timezone.utc),
            end=datetime(2026, 4, 8, tzinfo=timezone.utc),
        )
        assert summer == ["Wed 01/04", "Wed 08/04"]

    def test_several_rules(self):
        """Plusieurs règles séparées par « ; » s'additionnent."""
        days = self._days(
            "We 06:00-13:00; Sa 06:00-13:00",
            end=datetime(2027, 1, 3, tzinfo=timezone.utc),
        )
        assert days == ["Wed 30/12", "Sat 02/01"]

    def test_off_rule_removes_a_day(self):
        """Une règle « off » écrite plus loin annule le jour qu'elle couvre."""
        days = self._days("Tu,Fr 18:30-23:59; Jan 01 Fr off")
        assert "Fri 01/01" not in days
        assert "Fri 08/01" in days

    def test_several_slots_the_same_day(self):
        result = parse_schedule("Tu 06:00-09:00,14:00-17:00", self.START, self.END)
        assert [evt["start"].hour for evt in result[:2]] == [6, 14]

    def test_week_rhythm_with_weekday_list(self):
        days = self._days("week 1-53/2 Tu,Fr 05:00-13:00")
        assert days == ["Tue 29/12", "Fri 01/01", "Tue 05/01", "Fri 08/01"]

    def test_impossible_hour_is_ignored(self):
        """Une heure impossible ne fait pas échouer la lecture."""
        assert self._days("Mo 25:00-26:00") == []
        assert self._days("Mo 25:00-26:00; Tu 06:00-13:00")[0] == "Tue 29/12"

    def test_midnight_end(self):
        result = parse_schedule("Tu 18:30-24:00", self.START, self.END)
        assert result[0]["end"].strftime("%a %H:%M") == "Wed 00:00"

    def test_single_dated_collection(self):
        """« 2026 Dec 31 » : une collecte exceptionnelle, un seul jour."""
        assert self._days("2026 Dec 31 05:50-12:50") == ["Thu 31/12"]

    def test_year_limits_a_weekly_rhythm(self):
        """Chaque année a son propre rythme : celui de 2027 ne vaut pas en 2026."""
        assert self._days("2027 week 1-53/2 Th 05:50-12:50") == ["Thu 07/01"]
        assert self._days("2026 week 1-52/2 Th 05:50-12:50") == []

    def test_no_day_and_no_date_is_ignored(self):
        assert self._days("2026 05:50-12:50") == []
        assert self._days("05:50-12:50") == []
