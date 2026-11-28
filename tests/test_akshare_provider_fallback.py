import pandas as pd
import pytest

from ct0_ma.data import akshare_provider


def _spot_frame():
    return pd.DataFrame({
        "代码": ["110001"],
        "名称": ["测试转债"],
        "最新价": [112.3],
        "成交额": [30_000_000],
    })


def test_universe_falls_back_to_eastmoney_when_sina_fails(monkeypatch):
    monkeypatch.setattr(
        akshare_provider.ak, "bond_cb_realtime_sina",
        lambda: (_ for _ in ()).throw(TimeoutError("Sina timeout")),
    )
    monkeypatch.setattr(
        akshare_provider.ak, "bond_zh_hs_cov_spot", _spot_frame,
    )

    result = akshare_provider.AkshareProvider().get_universe()

    assert result["symbol"].tolist() == ["110001"]
    assert result.attrs["data_source"] == "eastmoney"


def test_universe_fallback_does_not_hide_total_provider_failure(monkeypatch):
    def fail_sina():
        raise TimeoutError("Sina timeout")

    def fail_eastmoney():
        raise ConnectionError("Eastmoney unavailable")

    monkeypatch.setattr(akshare_provider.ak, "bond_cb_realtime_sina", fail_sina)
    monkeypatch.setattr(akshare_provider.ak, "bond_zh_hs_cov_spot", fail_eastmoney)

    with pytest.raises(RuntimeError, match="所有可转债实时列表来源均失败") as exc:
        akshare_provider.AkshareProvider().get_universe()

    assert "Sina timeout" in str(exc.value)
    assert "Eastmoney unavailable" in str(exc.value)


def test_universe_fallback_rejects_invalid_nonempty_payload(monkeypatch):
    monkeypatch.setattr(
        akshare_provider.ak, "bond_cb_realtime_sina",
        lambda: pd.DataFrame({"unexpected": [1]}),
    )
    monkeypatch.setattr(
        akshare_provider.ak, "bond_zh_hs_cov_spot", _spot_frame,
    )

    result = akshare_provider.AkshareProvider().get_universe()

    assert result.attrs["data_source"] == "eastmoney"
    assert result.iloc[0]["trade"] == 112.3
