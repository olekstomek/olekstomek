"""Offline tests for activity_graph.py. Run: python3 -m unittest discover .github/scripts"""
import datetime as dt
import io
import json
import unittest
import urllib.error
from unittest import mock
from zoneinfo import ZoneInfo

import activity_graph as ag

WARSAW = ZoneInfo("Europe/Warsaw")


def api_answer(payload):
    resp = mock.MagicMock()
    resp.__enter__.return_value = io.BytesIO(json.dumps(payload).encode())
    return resp


class DayRangeTest(unittest.TestCase):
    def test_ends_yesterday_in_local_time(self):
        # 23:30 UTC on Dec 21 is already Dec 22 in Warsaw, so the range ends on Dec 21.
        now = dt.datetime(2026, 12, 21, 23, 30, tzinfo=dt.timezone.utc)
        first, start, end = ag.day_range(30, WARSAW, now)
        self.assertEqual(first, dt.date(2026, 11, 22))
        self.assertEqual(start.isoformat(), "2026-11-22T00:00:00+01:00")
        self.assertEqual(end.isoformat(), "2026-12-21T23:59:59+01:00")

    def test_offset_follows_daylight_saving(self):
        now = dt.datetime(2026, 7, 15, 5, 0, tzinfo=dt.timezone.utc)
        _, start, end = ag.day_range(30, WARSAW, now)
        self.assertTrue(start.isoformat().endswith("+02:00"))
        self.assertEqual(end.date(), dt.date(2026, 7, 14))


class PointsTest(unittest.TestCase):
    def test_missing_days_count_as_zero(self):
        weeks = [{"contributionDays": [{"date": "2026-12-02", "contributionCount": 7}]}]
        points = ag.to_points(weeks, dt.date(2026, 12, 1), 3)
        self.assertEqual([n for _, n in points], [0, 7, 0])


class NiceMaxTest(unittest.TestCase):
    def test_values(self):
        self.assertEqual(ag.nice_max(0), 4)
        self.assertEqual(ag.nice_max(4), 4)
        self.assertEqual(ag.nice_max(5), 8)
        self.assertEqual(ag.nice_max(13), 20)
        self.assertEqual(ag.nice_max(170), 200)


class RenderTest(unittest.TestCase):
    def test_all_zero_days_render(self):
        points = [(dt.date(2026, 12, 1) + dt.timedelta(days=i), 0) for i in range(30)]
        for theme in ag.THEMES:
            svg = ag.render(points, theme, "Contributions in the last 30 days")
            self.assertTrue(svg.startswith("<svg"))
            self.assertEqual(svg.count("<circle"), 30)

    def test_title_is_escaped(self):
        svg = ag.render([(dt.date(2026, 12, 1), 1)], "light", "<b>&")
        self.assertIn("&lt;b&gt;&amp;", svg)
        self.assertNotIn("<b>", svg)


class QueryTest(unittest.TestCase):
    start = dt.datetime(2026, 12, 1, tzinfo=WARSAW)

    def query(self):
        return ag.query_calendar("someone", self.start, self.start, "token")

    def test_unknown_user_gives_clear_message(self):
        with mock.patch("urllib.request.urlopen", return_value=api_answer({"data": {"user": None}})):
            with self.assertRaisesRegex(SystemExit, "not found"):
                self.query()

    def test_graphql_errors_stop_the_run(self):
        answer = api_answer({"errors": [{"message": "bad"}]})
        with mock.patch("urllib.request.urlopen", return_value=answer):
            with self.assertRaisesRegex(SystemExit, "GraphQL error"):
                self.query()

    def test_http_error_gives_clear_message(self):
        err = urllib.error.HTTPError("u", 502, "Bad Gateway", {}, io.BytesIO(b"oops"))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaisesRegex(SystemExit, "HTTP 502"):
                self.query()

    def test_sends_local_offset(self):
        weeks = [{"contributionDays": []}]
        answer = api_answer({"data": {"user": {"contributionsCollection": {
            "contributionCalendar": {"weeks": weeks}}}}})
        with mock.patch("urllib.request.urlopen", return_value=answer) as urlopen:
            self.assertEqual(self.query(), weeks)
        sent = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(sent["variables"]["from"], "2026-12-01T00:00:00+01:00")


if __name__ == "__main__":
    unittest.main()
