# Trying Jev with gold market data

How does [TypeSafe’s Jev](https://vercel.com/docs/ai-gateway/sdks-and-apis/typesafe) express uncertainty, and when would its answers trigger a paper trade? I sent Jev a market snapshot and [three typed questions](src/jev_gold/judge.py) in a single request. Python applied a fixed decision rule to the answers.

## One decision from start to finish

In September 2026, I tested Jev on historical data for GLD, a gold ETF. For the [February 24, 2022 event](docs/study/event_study.json#L2), Jev saw the event description, a conflict summary, interest rates, the dollar index and recent gold prices.

| Question | Jev answer type | Recorded answer |
| --- | --- | --- |
| How high is geopolitical risk? | `score` | 3 out of 3 |
| Which way does the news point for gold? | `choice` | Bullish, 68% confidence |
| Will the news change Fed policy expectations? | `noul` | 50% probability |

**68% confidence → `hold`.** The [decision rule](src/jev_gold/gate.py) requires a bullish call with at least 80% confidence and a risk score of at least 1 to go long. A bearish call with at least 80% confidence closes the position. The Fed probability is recorded separately.

I replayed that judgment through the paper loop using an in-memory SQLite database. It wrote one snapshot, one price and one decision. The position stayed flat.

## Verify the study offline

[22 event decisions](docs/study/event_study.json) · [244 weekly forecasts](docs/study/weekly_eval.json) · [Scores and baselines](docs/study/weekly_eval.md)

From the repository root, install the dependencies once with Python 3.11 or newer.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

These [automated checks](.github/workflows/ci.yml) run without API keys or network access after setup. They apply the gate to the saved event judgments, recompute the weekly scores and compare the generated table with the published copy.

```sh
python -m unittest discover -s tests
python -m jev_gold.chart --out reports/event_chart.png
python -m jev_gold.calibration_chart --out reports/calibration_chart.png
```

The plots use the saved outcomes. Reconstructing the market inputs or independently pricing those outcomes requires the original feeds. To try the live feeds, [run one paper decision](#try-one-paper-decision).

## V1 · What did Jev think of the news?

I picked 22 dates between February 2022 and September 2026, including central bank decisions, conflicts and two quiet days. The highest directional confidence was 71%. All 22 decisions were holds.

![Confidence for each event and subsequent GLD returns over one and five sessions](docs/event_chart.png)

Nine calls were bullish or bearish. Two matched the next session's move, and six of the eight with five-session outcomes matched that move. I counted moves smaller than 0.15% in either direction as neutral. Since the question asked about news sentiment, I tried asking Jev to forecast returns directly.

## V2 · Which way will GLD move?

For each Wednesday from January 5, 2022 through September 16, 2026, I asked Jev to classify the **closing return** after one and five trading sessions. A gain above 1% counted as up, a loss beyond 1% as down, and everything else as flat. Inputs included recent returns, real yields, a broad dollar index, conflict statistics and days to the next FOMC statement. The historical windows contained no news articles.

The [June 15, 2022 forecast](docs/study/weekly_eval.json#L25) shows why I kept two separate fields from each `choice` answer. Jev assigned **73% probability** to a five-session decline and reported **60% confidence** in its choice. The recorded outcome was flat, so the scorer counted a miss.

Of 246 scheduled Wednesdays, 244 have saved predictions. June 18 and June 25, 2025 are missing. The final forecast had no five-session outcome when the study closed.

| Horizon | Jev | Best constant prediction in this sample |
| --- | ---: | ---: |
| One session | 145/244 (59.4%) | Always flat · 165/244 (67.6%) |
| Five sessions | 87/243 (35.8%) | Always up · 100/243 (41.2%) |

Jev trailed the best constant prediction at both horizons. I selected each constant after seeing the outcomes. The [momentum baselines](docs/study/weekly_eval.md) apply the same ±1% rule to the preceding 5 or 20 sessions. On the 239 dates with 20 sessions of history and a five-session outcome, Jev scored 86 hits and momentum scored 88.

![Five-session calibration by class and directional accuracy against constant and momentum baselines](docs/calibration_chart.png)

The top panels group probabilities into 20-point bands. In the highest band for declines, the average forecast was 90.25%. GLD fell more than 1% in **9/40** cases. In the lowest band, Jev assigned an average 8.3% probability of a decline and **27/118** outcomes were declines. The observed rates at the two ends were nearly identical.

Five-session accuracy was 34/117 (29.1%) at confidence of at least 60%, compared with 25/57 (43.9%) from 40% to below 60%.

## How to read the results

The September run was retrospective. Its inputs were timestamped 18:00 UTC but included a daily close and a full day of conflict data. On non-trading days it used the following close. Macro series could include later revisions. These timing issues limit the results to the recorded sample.

Only one weekly forecast had a risk score of 2 or higher. Weeks can be dependent, and holiday weeks can produce overlapping five-session returns. Wilson intervals describe individual hit rates under an independence assumption. They cannot establish a difference between two forecasts on the same dates.

## Try one paper decision

After [setup](#verify-the-study-offline), use the local mock judge to exercise the loop with live data feeds. This step needs network access.

```sh
JEV_GOLD_JUDGE=mock JEV_GOLD_DB=mock.db python -m jev_gold.loop --once
```

To try Jev, use [.env.example](.env.example) as a template for a local `.env` and set `JEV_API_KEY` to a [Vercel AI Gateway](https://vercel.com/ai-gateway) key with access to `typesafe-ai/jev`. An optional [FRED key](https://fred.stlouisfed.org/docs/api/api_key.html) adds macro data. The next command makes a paid decision request when the required inputs are available.

```sh
JEV_GOLD_JUDGE=jev JEV_GOLD_DB=paper.db python -m jev_gold.loop --once
```

Look for the risk score, direction, confidence and gate decision in the output. Missing prices or conflict data trigger a hold before the model call.

## Run a new study

The current code uses a **23:59 UTC** cutoff, the most recent GLD close available by that date, the previous day's GDELT file and the [FRED vintage](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) for the previous day. Outcomes start from the reference close, which can precede the decision. These remain historical comparisons. New runs use different inputs from the September archive.

Choose `JEV_GOLD_JUDGE` in `.env` before running a batch. The default is `mock`. In Jev mode, each new window can incur a charge. Keep separate output directories for the two judges.

```sh
python -m jev_gold.backtest --out reports/replay --resume
python -m jev_gold.weekly_eval --out reports/replay --resume
```

Plot the new run in the same directory.

```sh
python -m jev_gold.chart --study reports/replay/event_study.json --out reports/replay/event_chart.png
python -m jev_gold.calibration_chart --report reports/replay/weekly_eval.json --out reports/replay/calibration_chart.png
```
