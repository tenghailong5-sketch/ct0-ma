from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from ct0_ma.data.diagnostics import diagnose_provider


class FakeProvider:
    def get_universe(self):
        return pd.DataFrame({
            "symbol": ["110001", "110002"],
            "name": ["A", "B"],
            "trade": [100.0, 101.0],
            "amount": [2000000, 1000000],
        })

    def get_minute_bars(self, symbol):
        return pd.DataFrame({
            "时间": pd.to_datetime(["2026-11-27 14:59"]),
            "成交量": [100],
        })


def test_diagnose_reports_snapshot_and_marks_old_minute_data():
    now = datetime(2026, 11, 28, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    report = diagnose_provider(FakeProvider(), sample_size=1, now=now)
    assert report["snapshot_rows"] == 2
    assert len(report["minute_probes"]) == 1
    assert report["minute_probes"][0]["symbol"] == "110001"
    assert report["minute_probes"][0]["fresh_for_today"] is False
    assert "非当日" in report["minute_probes"][0]["minute_status"]


def test_diagnose_does_not_hide_minute_api_errors():
    class BrokenProvider(FakeProvider):
        def get_minute_bars(self, symbol):
            raise ConnectionError("provider unavailable")

    now = datetime(2026, 11, 28, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    report = diagnose_provider(BrokenProvider(), sample_size=1, now=now)
    assert "ConnectionError" in report["minute_probes"][0]["minute_error"]



def test_minute_timestamp_is_normalized_to_shanghai_timezone():
    from ct0_ma.data.diagnostics import _latest_bar_time

    frame = pd.DataFrame({"trade_time": ["2026-11-28T01:30:00+00:00"]})
    latest = _latest_bar_time(frame)
    assert str(latest) == "2026-11-28 09:30:00+08:00"


def test_naive_now_is_interpreted_as_shanghai_local_time():
    now = datetime(2026, 11, 28, 10, 0)
    report = diagnose_provider(FakeProvider(), sample_size=1, now=now)
    assert report["market_date"] == "2026-11-28"
    assert report["fetched_at"].endswith("+08:00")
