"""Meoz convertible-bond minute data adapter.

Requires MEOZ_API_KEY. This module is intentionally separate from the default
AKShare scanner until live credentials and field parity have been verified.
"""
from __future__ import annotations

import json
import os
from urllib.request import Request, urlopen

import pandas as pd


class MeozProvider:
    """Client for Meoz intraday and historical convertible-bond 1m endpoints."""

    def __init__(self, api_key: str | None = None, historical: bool = False,
                 timeout: int = 20):
        self.api_key = api_key or os.getenv("MEOZ_API_KEY")
        if not self.api_key:
            raise RuntimeError("缺少 MEOZ_API_KEY；请设置环境变量，不能使用空密钥请求")
        self.base_url = (
            "https://hist.meoz.cn:6688/api" if historical
            else "https://sz.meoz.cn:6688/api"
        )
        self.timeout = timeout

    def _query(self, params: dict, fields: str | None = None) -> pd.DataFrame:
        payload = {
            "apikey": self.api_key,
            "apiname": "convertible_minute",
            "fields": fields or (
                "tradedate,symbol,trademin,time,open,high,low,close,vol,amount,vwap"
            ),
            "params": {"period": "1m", **params},
        }
        request = Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self.timeout) as response:
            result = json.loads(response.read().decode("utf-8"))

        if result.get("code") != 200:
            raise RuntimeError(
                f"Meoz API错误 code={result.get('code')}: {result.get('message')}"
            )
        data = result.get("data") or {}
        columns = data.get("fields") or []
        rows = data.get("items") or []
        if not columns:
            raise RuntimeError("Meoz返回成功但没有字段定义")
        frame = pd.DataFrame(rows, columns=columns)
        if not frame.empty:
            for col in ("open", "high", "low", "close", "vol", "amount", "vwap"):
                if col in frame:
                    frame[col] = pd.to_numeric(frame[col], errors="coerce")
        return frame

    def get_minute_bars(self, symbol: str, tradedate: str,
                        as_of: str | None = None) -> pd.DataFrame:
        """Fetch one bond's minute bars, optionally clipped to HHMM as-of time.

        Historical mode requires an explicit YYYYMMDD tradedate.
        """
        code = str(symbol).strip().upper()
        params = {"symbols": code, "tradedate": tradedate}
        frame = self._query(params)
        if frame.empty:
            return frame
        if as_of:
            cutoff = str(as_of).replace(":", "")[:4]
            if "trademin" in frame.columns:
                minute = frame["trademin"].astype(str).str.replace(":", "", regex=False).str.zfill(4)
                frame = frame[minute <= cutoff]
            elif "time" in frame.columns:
                clock = pd.to_datetime(frame["time"], errors="coerce").dt.strftime("%H%M")
                frame = frame[clock <= cutoff]
            else:
                raise RuntimeError("Meoz分钟数据缺少time/trademin，无法执行as_of截断")
        sort_col = "time" if "time" in frame.columns else "trademin"
        return frame.sort_values(sort_col).reset_index(drop=True)

    def get_market_snapshot(self, tradedate: str, as_of: str) -> pd.DataFrame:
        """Fetch the whole-market snapshot for one explicit minute bucket.

        Historical mode is recommended for replay. The endpoint caps one
        response at 6,000 rows; verify returned symbol coverage before use.
        """
        minute = str(as_of).replace(":", "")[:4]
        if len(minute) != 4 or not minute.isdigit():
            raise ValueError("as_of必须是HHMM格式，例如1000")
        return self._query(
            {"tradedate": tradedate, "trademin": minute}
        )
