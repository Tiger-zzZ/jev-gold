# Trying Jev with gold market data

I built a paper trading loop to see how [TypeSafe’s Jev](https://vercel.com/docs/ai-gateway/sdks-and-apis/typesafe) handles a decision with an explicit confidence threshold. Python collects the data, sends Jev a snapshot and three questions in one request, then decides what to do with the answers.

## One decision from start to finish

The September study used GLD, a gold ETF. For the February 24, 2022 event, Jev saw the event description, a conflict summary, interest rates, the dollar index and recent gold prices.

| Question | Jev answer type | Recorded answer |
| --- | --- | --- |
| How high is geopolitical risk? | `score` | 3 out of 3 |
| Which way does the news point for gold? | `choice` | Bullish, 68% confidence |
| Will the news change Fed policy expectations? | `noul` | 50% probability |

The [decision rule](src/jev_gold/gate.py) requires a bullish call with at least 80% confidence and risk of at least 1 to go long. A bearish call with at least 80% confidence closes the position. At 68% confidence the gate returned **`hold`**.

I replayed that judgment through the paper loop using an in-memory SQLite database. It wrote one snapshot, one price and one decision. The position stayed flat.

## Try one paper decision

Use Python 3.11 or newer. Install the project once in a virtual environment.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

The mock judge runs locally. The data feeds still need network access.

```sh
JEV_GOLD_JUDGE=mock JEV_GOLD_DB=mock.db python -m jev_gold.loop --once
```

To try Jev, use [.env.example](.env.example) as a template for a local `.env` and enter a [Vercel AI Gateway](https://vercel.com/ai-gateway) key with access to `typesafe-ai/jev`. A [FRED key](https://fred.stlouisfed.org/docs/api/api_key.html) adds macro data. The next command makes one paid decision request when the required inputs are available.

```sh
JEV_GOLD_JUDGE=jev JEV_GOLD_DB=paper.db python -m jev_gold.loop --once
```

Look for the risk score, direction, confidence and gate decision in the output. Missing prices or conflict data trigger a hold before the model call.

## V1 · What did Jev think of the news?

I picked 22 dates between February 2022 and September 2026, including central bank decisions, conflicts and two quiet days. The highest directional confidence was 71%. All 22 decisions were holds.

![Confidence for each event and subsequent GLD returns over one and five sessions](docs/event_chart.png)

Nine calls had a direction. Two matched the next session's move, and six of the eight with five-session outcomes matched that move. The score treats moves smaller than 0.15% in either direction as neutral. The question asked about news sentiment, which left the actual forecasting question open.

## V2 · Which way will GLD move?

For each Wednesday from January 5, 2022 through September 16, 2026, I asked Jev to classify the **closing return** after one and five trading sessions. A gain above 1% counted as up, a loss beyond 1% as down, and everything else as flat. Inputs included recent returns, real yields, a broad dollar index, conflict statistics and days to the next FOMC statement. The historical windows contained no news articles.

The June 15, 2022 forecast shows why I kept two separate fields from each `choice` answer. Jev assigned **73% probability** to a five-session decline and reported **60% confidence** in its choice. The recorded outcome was flat, so the scorer counted a miss.

Of 246 scheduled Wednesdays, 244 have saved predictions. June 18 and June 25, 2025 are missing. The final forecast had no five-session outcome when the study closed.

| Horizon | Jev | Best constant prediction in this sample |
| --- | ---: | ---: |
| One session | 145/244 (59.4%) | Always flat · 165/244 (67.6%) |
| Five sessions | 87/243 (35.8%) | Always up · 100/243 (41.2%) |

[Weekly scores](docs/study/weekly_eval.json) · [Full comparison](docs/study/weekly_eval.md) · [Event scores](docs/study/event_study.json)

![Five-session calibration by class and directional accuracy against constant and momentum baselines](docs/calibration_chart.png)

The top panels group probabilities into 20-point bands. In the highest band for declines, the average forecast was 90.25%. GLD fell more than 1% in **9/40** cases. In the lowest band, Jev assigned an average 8.3% probability of a decline and **27/118** outcomes were declines. The observed rates at the two ends were nearly identical.

Five-session accuracy was 34/117 (29.1%) at confidence of at least 60%, compared with 25/57 (43.9%) from 40% to below 60%.

The [comparison table](docs/study/weekly_eval.md) covers both horizons and five groups. The risk score reached 2 or more only once. Jev got that five-session call right. Momentum uses the same ±1% rule on the preceding 5 or 20 sessions. On the 239 windows with 20-session history and a five-session outcome, Jev scored 86 hits and momentum scored 88.

## How to read the results

I wouldn't use these forecasts for trading. The September 2026 run was retrospective. Its inputs were timestamped 18:00 UTC but included a daily close and a full day of conflict data. On non-trading days it used the following close. Macro series could include later revisions. These timing issues prevent a live performance claim. The study also leaves open whether richer news inputs or different horizons would help.

The comparisons are descriptive. The best constant prediction was identified in this sample. Weeks can be dependent, and holiday weeks can produce overlapping five-session returns. Wilson intervals describe single hit rates under an independence assumption. They cannot establish a difference between two forecasts on the same dates.

## Verify the September scores

The following commands run offline. The tests check event decisions, recompute weekly scores and compare the generated table with the published copy. Both figures use the records in [docs/study](docs/study).

```sh
python -m unittest discover -s tests
python -m jev_gold.chart
python -m jev_gold.calibration_chart
```

I checked all 22 event decisions and 244 weekly forecasts against the saved outcomes. I also replayed the two examples above through the report writers and confirmed that resuming made no further model calls. Rebuilding the original inputs or independently pricing the labels would require the source feeds.

## Run a new study

The current code uses a **23:59 UTC** cutoff, the most recent GLD close available by that date, the previous day's GDELT file and the [FRED vintage](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) for the previous day. Outcomes start from the reference close, which can precede the decision. These remain historical comparisons. New runs use different inputs from the September archive.

Choose `JEV_GOLD_JUDGE` in `.env` before running a batch. The default is `mock`. In Jev mode, each new window can incur a charge. Keep separate output directories for the two judges.

```sh
python -m jev_gold.backtest --out reports/replay --resume
python -m jev_gold.weekly_eval --out reports/replay --resume
```

Pass the resulting JSON to the plotters with `--study` or `--report` and choose a new `--out` image path.
