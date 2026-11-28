import typer
from .config import ScanConfig
from .scanner import Scanner
from .data.akshare_provider import AkshareProvider

app = typer.Typer(help="CT0-MA 可转债日内均线买点扫描器")

@app.command()
def scan(top_universe: int = 80, min_amount: float = 20_000_000, min_score: float = 75.0):
    """扫描实时可转债，输出买点观察名单；不自动下单。"""
    cfg = ScanConfig(top_universe=top_universe, min_amount=min_amount, min_score=min_score)
    scanner = Scanner(AkshareProvider(), cfg)
    result = scanner.run()
    path = scanner.save_report(result)
    candidates = result[result["eligible"] == True] if not result.empty and "eligible" in result else result
    if candidates.empty:
        typer.echo("本次没有符合条件的买点观察标的；未降低筛选标准。")
    else:
        typer.echo(candidates.to_string(index=False))
    typer.echo(f"完整扫描报告: {path}")

if __name__ == "__main__":
    app()
