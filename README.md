# CT0-MA 可转债日内均线买点扫描器

独立的沪深可转债日内扫描项目。职责仅为**扫描和提示潜在买点**，不自动下单、不自动卖出。

## 核心逻辑
- 用当日成交额 / 成交数量计算 VWAP；AKShare 分钟成交量单位为手，按每手 10 张换算。
- 计算最近 15 分钟 VWAP 斜率。
- 计算最近 30 分钟价格位于 VWAP 上方的比例。
- 评估价格相对 VWAP 的偏离、回撤、量价配合和流动性。
- 只输出通过硬性门槛且评分达标的候选，不为凑数降低标准。

## 数据源
首版适配 AKShare：
- `bond_zh_hs_cov_spot()`：沪深可转债实时列表。
- `bond_zh_hs_cov_min(symbol, period="1")`：单券当日 1 分钟数据。

接口文档：[AKShare 债券数据](https://akshare.akfamily.xyz/data/bond/bond.html)

第三方免费行情接口可能限流、变更或中断；项目会明确记录失败，不会用模拟行情冒充实盘数据。默认先按成交额筛选，再扫描流动性靠前的有限数量。

### 实时行情池备用源
- 主源：AKShare 的新浪可转债实时列表 `bond_cb_realtime_sina`。
- 备用源：集思录 `bond_cb_jsl`；主源失败时自动切换。
- 设置环境变量 `JISILU_COOKIE` 可请求集思录完整列表；未设置时集思录只返回前30只，系统会在扫描结果中标记为不完整行情池，不能称为全市场扫描。
- 集思录成交额单位为万元，接入时会转换为元。
- 该备用只覆盖实时快照，不提供分钟行情备用；分钟行情仍依赖东方财富接口。若分钟接口返回过期数据，扫描器拒绝给出实时买点。

## 安装
```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate
pip install -e ".[dev]"
```

## 运行
```bash
ct0-ma scan --top-universe 328 --min-amount 20000000 --min-score 75
```

输出 `reports/YYYY-MM-DD_candidates.csv`。无合格标的时明确报告，不降低筛选标准。

## 首版参数（待真实行情校准）
- 观察窗口：最近 30 根 1 分钟K线。
- VWAP 斜率窗口：最近 15 根。
- 线上比例：最近 30 根至少 70%。
- 当前价格 / VWAP：1.000 至 1.012，避免追高。
- VWAP 斜率：最近 15 分钟为正。
- 评分：75 分以上进入买点观察名单。

这些是工程初始值，不代表已验证的盈利参数。先运行观察、记录信号与后续走势，再校准。

## 风险
可转债存在价格波动、流动性、溢价率、强赎、停牌及临停风险。模型信号不是收益保证。交易前自行核对交易状态、公告和券商盘口；手续费与滑点会影响实际结果。


## 可选数据源：Meoz 猫头鹰数据

已增加独立适配器 `ct0_ma.data.meoz_provider.MeozProvider`，支持：
- 日内可转债1分钟数据；
- 指定交易日、指定HHMM时点的历史全市场分钟快照；
- 单只可转债指定交易日分钟序列，并按as_of截断，避免读取时点之后的数据；
- Meoz仅作为可选历史数据适配器；不再是默认扫描或默认复盘的前置条件。

使用前设置环境变量 `MEOZ_API_KEY`。仅当你主动选择Meoz历史数据时，才需要设置 `MEOZ_API_KEY`。默认多日复盘不需要Key，直接使用公开AKShare/Eastmoney 5分钟数据：

```bash
ct0-ma replay --top-universe 80 --days 5 --as-of-times 10:00,10:30,11:00,14:00,14:30
```

该免费路径不是Meoz的等价替代：东方财富分钟接口的历史覆盖和频率有限，不能宣称提供任意多日1分钟全市场快照。只有确实需要Meoz历史数据时，才使用以下可选命令。命令行历史回放示例（日期为YYYYMMDD，支持多个交易日）：

```bash
export MEOZ_API_KEY="你的API密钥"
ct0-ma replay-meoz --dates 20261123,20261124,20261125,20261126,20261127 --as-of 10:00
```

默认扫描历史快照返回的全部债券；可用 `--max-bonds 100` 限制数量。报告会标记快照是否达到6000行接口上限。历史回放入口已接入，但是否能成功取数取决于账号分钟历史权限。

```python
from ct0_ma.data.meoz_provider import MeozProvider
provider = MeozProvider(historical=True)
market = provider.get_market_snapshot("20261127", "1000")
bars = provider.get_minute_bars("123196.SZ", "20261127", as_of="1000")
```

注意：历史回放使用Meoz当日历史快照建立当日标的池，再逐只拉取截至指定时点的分钟序列；不会用今天的可转债名单回填历史。仍必须用有效API Key实测响应字段、覆盖率、时点边界及与AKShare的一致性。猫头鹰接口单次最多返回6000行，历史接口要求显式指定交易日；不同套餐分钟历史覆盖年限不同。未验证前不得将其标记为生产可用数据源。
