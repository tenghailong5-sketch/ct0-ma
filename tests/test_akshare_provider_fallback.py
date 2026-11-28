import pandas as pd
import pytest

from ct0_ma.data import akshare_provider


def _jsl_frame():
    return pd.DataFrame({
        "代码": ["110001"],
        "转债名称": ["测试转债"],
        "现价": [112.3],
        "成交额": [3000.0],
    })


def test_universe_falls_back_to_jisilu_and_normalizes_turnover(monkeypatch):
    monkeypatch.setattr(
        akshare_provider.ak, "bond_cb_realtime_sina",
        lambda: (_ for _ in ()).throw(TimeoutError("Sina timeout")),
    )
    monkeypatch.setattr(akshare_provider.ak, "bond_cb_jsl", lambda cookie="": _jsl_frame())
    monkeypatch.delenv("JISILU_COOKIE", raising=False)

    result = akshare_provider.AkshareProvider().get_universe()

    assert result["symbol"].tolist() == ["110001"]
    assert result.iloc[0]["amount"] == 30_000_000
    assert result.attrs["data_source"] == "jisilu"
    assert result.attrs["universe_complete"] is False
    assert "前30只" in result.attrs["universe_warning"]


def test_universe_fallback_uses_cookie_for_full_jisilu_snapshot(monkeypatch):
    monkeypatch.setattr(
        akshare_provider.ak, "bond_cb_realtime_sina",
        lambda: (_ for _ in ()).throw(TimeoutError("Sina timeout")),
    )
    captured = {}
    def fetch(cookie=""):
        captured["cookie"] = cookie
        return _jsl_frame()
    monkeypatch.setattr(akshare_provider.ak, "bond_cb_jsl", fetch)
    monkeypatch.setenv("JISILU_COOKIE", "test-cookie")

    result = akshare_provider.AkshareProvider().get_universe()

    assert captured["cookie"] == "test-cookie"
    assert result.attrs["universe_complete"] is True


def test_universe_fallback_does_not_hide_total_provider_failure(monkeypatch):
    def fail_sina():
        raise TimeoutError("Sina timeout")

    def fail_jisilu(cookie=""):
        raise ConnectionError("Jisilu unavailable")

    monkeypatch.setattr(akshare_provider.ak, "bond_cb_realtime_sina", fail_sina)
    monkeypatch.setattr(akshare_provider.ak, "bond_cb_jsl", fail_jisilu)

    with pytest.raises(RuntimeError, match="所有可转债实时列表来源均失败") as exc:
        akshare_provider.AkshareProvider().get_universe()

    assert "Sina timeout" in str(exc.value)
    assert "Jisilu unavailable" in str(exc.value)


def test_universe_fallback_rejects_invalid_payload_and_reports_failure(monkeypatch):
    monkeypatch.setattr(
        akshare_provider.ak, "bond_cb_realtime_sina",
        lambda: pd.DataFrame({"unexpected": [1]}),
    )
    monkeypatch.setattr(
        akshare_provider.ak, "bond_cb_jsl",
        lambda cookie="": pd.DataFrame({"unexpected": [1]}),
    )

    with pytest.raises(RuntimeError, match="所有可转债实时列表来源均失败"):
        akshare_provider.AkshareProvider().get_universe()
