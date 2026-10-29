# Can Jev forecast gold?

I asked TypeSafe's Jev to forecast GLD, a gold ETF. In 40 weeks it put the odds of losing more than 1% over the next five sessions at 80% or higher. Its average forecast in that group was **90.25%**. The drop happened **9 times out of 40**.

I wouldn't use these forecasts to make trading decisions. On this sample, a fixed prediction beat Jev at each horizon. The gap between forecast probabilities and observed frequencies was especially large for declines.

| Horizon | Jev | Best constant prediction in this sample |
| --- | ---: | ---: |
| One session | 145/244 (59.4%) | Always flat · 165/244 (67.6%) |
| Five sessions | 87/243 (35.8%) | Always up · 100/243 (41.2%) |

[Weekly scores](docs/study/weekly_eval.json) · [Full comparison](docs/study/weekly_eval.md) · [Event scores](docs/study/event_study.json)

## V1 · What did Jev think of the news?

I picked 22 dates between February 2022 and September 2026, including central bank decisions, conflicts and two quiet days. Jev rated geopolitical risk, classified the news as bullish, bearish or neutral for gold, and estimated whether the news would change expectations for Fed policy.

A bullish call needed at least 80% confidence and a risk score of at least 1 out of 3 to open a paper position. A bearish call needed 80% confidence to close it. The highest directional confidence was 71%. **All 22 decisions were holds.**

![Confidence for each event and subsequent GLD returns over one and five sessions](docs/event_chart.png)

Nine calls had a direction. Two matched the next session's move, and six of the eight with five-session outcomes matched that move. The score treats moves smaller than 0.15% in either direction as neutral. The question asked about news sentiment, which left the actual forecasting question open.

## V2 · Which way will GLD move?

For each Wednesday from January 5, 2022 through September 16, 2026, I asked Jev to classify the **closing return** after one and five trading sessions. A gain above 1% counted as up, a loss beyond 1% as down, and everything else as flat. Inputs included recent returns, real yields, a broad dollar index, conflict statistics and days to the next FOMC statement. The historical windows contained no news articles.

Of 246 scheduled Wednesdays, 244 have saved predictions. June 18 and June 25, 2025 are missing. The final forecast had no five-session outcome when the study closed.

![Five-session calibration by class and directional accuracy against constant and momentum baselines](docs/calibration_chart.png)

The top panels group probabilities into 20-point bands. The rightmost orange point is the 9/40 result. In the lowest band, Jev assigned an average 8.3% probability of a decline and **27/118** outcomes were declines. The observed rates at the two ends were nearly identical.

Jev also returned a separate confidence score for its chosen direction. Five-session accuracy was 34/117 (29.1%) at confidence of at least 60%, compared with 25/57 (43.9%) from 40% to below 60%.

The [comparison table](docs/study/weekly_eval.md) covers both horizons and five groups. The risk score reached 2 or more only once. Jev got that five-session call right. Momentum uses the same ±1% rule on the preceding 5 or 20 sessions. On the 239 windows with 20-session history and a five-session outcome, Jev scored 86 hits and momentum scored 88.

## How to read the results

The September 2026 run was retrospective. Its inputs were timestamped 18:00 UTC but included a daily close and a full day of conflict data. On non-trading days it used the following close. Macro series could include later revisions. These timing issues prevent a live performance claim. The study also leaves open whether richer news inputs or different horizons would help.

The comparisons are descriptive. The best constant prediction was identified in this sample. Weeks can be dependent, and holiday weeks can produce overlapping five-session returns. Wilson intervals describe single hit rates under an independence assumption. They cannot establish a difference between two forecasts on the same dates.

## Verify the September scores

Use Python 3.11 or newer. Install the project once in a virtual environment.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

The following commands run offline. The tests check event decisions, recompute weekly scores and compare the generated table with the published copy. Both figures use the records in [docs/study](docs/study).

```sh
python -m unittest discover -s tests
python -m jev_gold.chart
python -m jev_gold.calibration_chart
```

The records contain model outputs, derived outcomes and the classifications needed to score each baseline and group. They support rescoring. Reconstructing the original inputs or independently pricing the labels would require the source feeds.

## Run a new study

The current code uses a **23:59 UTC** cutoff, the most recent GLD close available by that date, the previous day's GDELT file and the [FRED vintage](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) for the previous day. Outcomes start from the reference close, which can precede the decision. These remain historical comparisons. New runs use different inputs from the September archive.

New runs need network access. The default mock judge checks the pipeline. For paid Jev calls, use [.env.example](.env.example) as a template for a local `.env`, set `JEV_GOLD_JUDGE=jev` and supply a [Vercel AI Gateway](https://vercel.com/ai-gateway) key. Set a [FRED key](https://fred.stlouisfed.org/docs/api/api_key.html) to include macro data.

```sh
python -m jev_gold.backtest --out reports/replay --resume
python -m jev_gold.weekly_eval --out reports/replay --resume
```

Use separate output directories for mock and Jev runs. Pass the resulting JSON to the plotters with `--study` or `--report` and choose a new `--out` image path. The separate `python -m jev_gold.loop --once` command records a paper decision in SQLite.
