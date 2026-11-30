from pathlib import Path
from datetime import datetime
import json
import typer

from .config import ScanConfig
from .scanner import Scanner
from .data.akshare_provider import AkshareProvider
from .data.meoz_provider import MeozProvider
from .replay import run_historical_replay
from .replay_akshare import run_akshare_replay, summarize_ranked_returns
from .data.diagnostics import diagnose_provider

app = typer.Typer(help="CT0-MA 可转债日内均线买点扫描器")


@app.command()
def scan(top_universe: int = typer.Option(328, min=1, max=328), min_amount: float = 20_000_000, min_score: float = 75.0):
    """扫描实时可转债，输出买点观察名单；不自动下单。"""
    cfg = ScanConfig(top_universe=top_universe, min_amount=min_amount, min_score=min_score)
    scanner = Scanner(AkshareProvider(), cfg)
    result = scanner.run()
    path = scanner.save_report(result)
    if not result.empty and "universe_complete" in result:
        if not bool(result["universe_complete"].iloc[0]):
            typer.echo("警告: 当前使用不完整的备用可转债池；以下结果不能视为全市场扫描。")
        typer.echo(f"行情池来源: {result['universe_source'].iloc[0]}；原始快照数量: {result['universe_rows_before_filters'].iloc[0]}；本次扫描: {len(result)}只")
        warning = result["universe_warning"].iloc[0]
        if warning:
            typer.echo(f"行情池说明: {warning}")
    candidates = result[result["eligible"] == True] if not result.empty and "eligible" in result else result
    if candidates.empty:
        typer.echo("本次没有符合条件的实时买点；未降低筛选标准。请检查逐只reason和数据时间戳。")
    else:
        columns = [c for c in ("symbol", "name", "data_timestamp", "price", "score", "vwap_slope_pct_per_min", "above_vwap_ratio", "elasticity_score", "reason", "signal") if c in candidates]
        typer.echo(candidates[columns].to_string(index=False))
    typer.echo(f"完整扫描报告: {path}")


@app.command()
def diagnose(sample_size: int = typer.Option(5, min=1, max=20, help="按快照成交额抽样测试分钟接口")):
    """诊断免费行情源；展示真实返回字段、时间和接口错误，不生成模拟数据。"""
    report = diagnose_provider(AkshareProvider(), sample_size=sample_size)
    Path("reports").mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = Path("reports") / f"market_diagnostics_{stamp}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    typer.echo(f"抓取时间(北京时间): {report['fetched_at']}")
    typer.echo(f"市场日期: {report['market_date']}")
    typer.echo(f"快照条数: {report['snapshot_rows']}；有效价格/成交额: {report['snapshot_valid_price_amount_rows']}")
    typer.echo(f"快照字段: {report['snapshot_columns']}")
    typer.echo(f"价格缺失率: {report['snapshot_missing_price_ratio']}；成交额缺失率: {report['snapshot_missing_amount_ratio']}")
    for item in report["minute_probes"]:
        typer.echo(str(item))
    if not any(item.get("fresh_for_today") for item in report["minute_probes"]):
        typer.echo("结论: 本次未验证到当日分钟行情；不得作为实时买点扫描。")
    typer.echo(f"诊断JSON报告: {report_path}")


@app.command("replay-meoz")
def replay_meoz(
    dates: str = typer.Option(..., help="历史交易日，逗号分隔，格式YYYYMMDD"),
    as_of: str = typer.Option("10:00", help="历史截断时点，HH:MM，例如10:00"),
    max_bonds: int = typer.Option(0, help="每个交易日最多扫描债券数；0表示扫描快照全部标的"),
    min_score: float = typer.Option(75.0, help="评分门槛"),
):
    """使用Meoz历史分钟数据按指定时点回放；不读取时点之后的行情。"""
    date_list = [item.strip() for item in dates.split(",") if item.strip()]
    for item in date_list:
        if len(item) != 8 or not item.isdigit():
            raise typer.BadParameter(f"日期格式错误: {item}，应为YYYYMMDD")
    if len(as_of.replace(":", "")) != 4 or not as_of.replace(":", "").isdigit():
        raise typer.BadParameter("as_of必须为HH:MM或HHMM格式")
    if max_bonds < 0:
        raise typer.BadParameter("max_bonds不能小于0")

    provider = MeozProvider(historical=True)
    cfg = ScanConfig(min_score=min_score)
    result = run_historical_replay(provider, date_list, as_of, cfg, max_bonds)
    Path("reports").mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path("reports") / f"historical_replay_{stamp}.csv"
    result.to_csv(path, index=False, encoding="utf-8-sig")

    candidates = result[result["eligible"] == True] if not result.empty and "eligible" in result else result
    typer.echo(f"历史回放时点: {','.join(date_list)} {as_of}")
    typer.echo(f"记录数: {len(result)}")
    if candidates.empty:
        typer.echo("没有通过条件的标的，或历史数据不可用；请检查逐行reason，不会自动放宽门槛。")
    else:
        typer.echo(candidates.to_string(index=False))
    typer.echo(f"完整回放报告: {path}")


@app.command("replay-free")
def replay_free(
    top_universe: int = typer.Option(80, min=1, max=328),
    as_of_times: str = typer.Option("10:00,10:30,11:00,14:00,14:30"),
    min_score: float = typer.Option(75.0),
    days: int = typer.Option(5, min=1, max=30, help="最近可获取交易日数量"),
):
    """用AKShare可获取的多日5分钟历史行情做探索性复盘，不需要Meoz Key。"""
    times = [x.strip() for x in as_of_times.split(",") if x.strip()]
    cfg = ScanConfig(min_score=min_score)
    result, tradedate = run_akshare_replay(AkshareProvider(), times, cfg, top_universe, days)
    Path("reports").mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path("reports") / f"free_replay_{stamp}.csv"
    result.to_csv(path, index=False, encoding="utf-8-sig")
    typer.echo(f"复盘行情日期: {tradedate or '未取得'}；目标交易日数:{days}；股票池: 当前成交额排名前{top_universe}只")
    typer.echo("注意：当前股票池不是历史时点成分股，属于多日探索性复盘，仍有幸存者偏差，不是无偏历史回测。")
    if result.empty:
        typer.echo("没有取得可复盘分钟数据。")
    elif "as_of" not in result.columns or not result["as_of"].astype(str).str.len().gt(0).any():
        typer.echo("没有形成可扫描的历史时点；数据获取诊断如下：")
        if "reason" in result.columns:
            for reason, count in result["reason"].fillna("未提供原因").value_counts().items():
                typer.echo(f"  {count}条：{reason}")
        typer.echo(result[[c for c in ("symbol", "name", "reason") if c in result.columns]].head(20).to_string(index=False))
    else:
        valid_rows = result[result["as_of"].astype(str).str.len().gt(0)]
        for as_of, group in valid_rows.groupby("as_of", sort=True):
            passed = group[group["eligible"] == True] if "eligible" in group else group.iloc[0:0]
            typer.echo(f"{as_of}: 扫描{len(group)}只；信号{len(passed)}只")
            if not passed.empty:
                for col in ("return_15m_pct", "return_30m_pct", "return_60m_pct", "close_return_pct", "max_favorable_pct", "max_adverse_pct"):
                    if col in passed and passed[col].notna().any():
                        typer.echo(f"  信号样本{col}均值: {passed[col].mean():.3f}%")
                typer.echo(passed[["symbol", "name", "score", "entry_price", "return_15m_pct", "return_30m_pct", "return_60m_pct", "close_return_pct"]].to_string(index=False))
        typer.echo("评分前三 vs 其他信号（各指标仅统计有效样本；跨时点样本并非独立交易）:")
        comparison = summarize_ranked_returns(result)
        if comparison.empty:
            typer.echo("没有足够的有效信号用于评分排序比较。")
        else:
            typer.echo(comparison.to_string(index=False))
    typer.echo(f"完整回放报告: {path}")


@app.command()
def replay(
    top_universe: int = typer.Option(80, min=1, max=328),
    as_of_times: str = typer.Option("10:00,10:30,11:00,14:00,14:30"),
    min_score: float = typer.Option(75.0),
    days: int = typer.Option(5, min=1, max=30),
):
    """免Key多日复盘：使用公开AKShare/Eastmoney 5分钟数据，不依赖Meoz。"""
    replay_free(
        top_universe=top_universe,
        as_of_times=as_of_times,
        min_score=min_score,
        days=days,
    )



if __name__ == "__main__":
    app()
