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


if __name__ == "__main__":
    unittest.main()
