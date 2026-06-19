import datetime as dt
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import git_pusher


class SchedulerTests(unittest.TestCase):
    def test_schedule_respects_min_interval(self) -> None:
        timezone = git_pusher.ZoneInfo("Europe/Moscow")
        now = dt.datetime.now(timezone)
        config = git_pusher.Config(
            workdir=Path("/tmp/git-pusher-test"),
            active_from=(now - dt.timedelta(hours=1)).time().replace(microsecond=0),
            active_to=(now + dt.timedelta(hours=5)).time().replace(microsecond=0),
            timezone=timezone,
            min_interval=dt.timedelta(minutes=20),
            notify_url=git_pusher.DEFAULT_NOTIFY_URL,
            notify_token_env="NOTIFY_API_TOKEN",
            notify_source="git-pusher",
            author_name=None,
            author_email=None,
            repos=[],
        )

        times = git_pusher.schedule_times(config, 10)

        self.assertEqual(len(times), 10)
        for previous, current in zip(times, times[1:]):
            self.assertGreaterEqual(current - previous, dt.timedelta(minutes=20))

    def test_load_config_reads_interval_and_timezone(self) -> None:
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                """
                {
                  "workdir": "/tmp/git-pusher",
                  "timezone": "Europe/Moscow",
                  "active_from": "10:00",
                  "active_to": "20:00",
                  "min_interval_minutes": 15,
                  "repos": [
                    {
                      "name": "example",
                      "url": "git@github.com:example/example.git"
                    }
                  ]
                }
                """,
                encoding="utf-8",
            )

            config = git_pusher.load_config(config_path)

        self.assertEqual(config.active_from, dt.time(10, 0))
        self.assertEqual(config.active_to, dt.time(20, 0))
        self.assertEqual(config.min_interval, dt.timedelta(minutes=15))
        self.assertEqual(str(config.timezone), "Europe/Moscow")

    def test_notification_payload_contains_commit_counts(self) -> None:
        config = git_pusher.Config(
            workdir=Path("/tmp/git-pusher-test"),
            active_from=dt.time(9, 0),
            active_to=dt.time(23, 0),
            timezone=git_pusher.ZoneInfo("Europe/Moscow"),
            min_interval=dt.timedelta(minutes=20),
            notify_url=git_pusher.DEFAULT_NOTIFY_URL,
            notify_token_env="NOTIFY_API_TOKEN",
            notify_source="git-pusher",
            author_name=None,
            author_email=None,
            repos=[],
        )
        summary = git_pusher.RunSummary(
            planned={"ITR_Alerts": 3, "SystemOKR_PTZ": 2},
            completed={"ITR_Alerts": 3, "SystemOKR_PTZ": 1},
            errors=[],
        )

        payload = git_pusher.notification_payload(config, summary)

        self.assertEqual(payload["type"], "info")
        self.assertEqual(payload["title"], "Git commits done")
        self.assertEqual(payload["source"], "git-pusher")
        self.assertIn("Completed 4 of 5 planned commit pushes", payload["message"])
        self.assertIn("ITR_Alerts: 3", payload["message"])
        self.assertIn("SystemOKR_PTZ: 1", payload["message"])

    def test_plan_notification_payload_contains_expected_final_report_time(self) -> None:
        config = git_pusher.Config(
            workdir=Path("/tmp/git-pusher-test"),
            active_from=dt.time(9, 0),
            active_to=dt.time(23, 0),
            timezone=git_pusher.ZoneInfo("Europe/Moscow"),
            min_interval=dt.timedelta(minutes=20),
            notify_url=git_pusher.DEFAULT_NOTIFY_URL,
            notify_token_env="NOTIFY_API_TOKEN",
            notify_source="git-pusher",
            author_name=None,
            author_email=None,
            repos=[],
        )
        summary = git_pusher.RunSummary(
            planned={"ITR_Alerts": 5, "SystemOKR_PTZ": 0},
            completed={"ITR_Alerts": 0, "SystemOKR_PTZ": 0},
            errors=[],
            final_report_at=dt.datetime(2026, 6, 19, 22, 30, tzinfo=config.timezone),
        )

        payload = git_pusher.plan_notification_payload(config, summary)

        self.assertEqual(payload["type"], "info")
        self.assertEqual(payload["title"], "Git pusher plan")
        self.assertEqual(payload["source"], "git-pusher")
        self.assertIn("Planned commit pushes: 5", payload["message"])
        self.assertIn("ITR_Alerts: 5", payload["message"])
        self.assertIn("SystemOKR_PTZ: 0", payload["message"])
        self.assertIn("Final report expected at: 2026-06-19T22:30+03:00", payload["message"])


if __name__ == "__main__":
    unittest.main()
