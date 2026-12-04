# 07 · ML Evaluator Viva Defense & Technical Q&A Guide

This document prepares the team for technical questioning from **Machine Learning, Data Science, and Financial Engineering** evaluators during the Capstone Final Review. Every answer pairs a **30-second spoken viva response** with **deeper mathematical and codebase-verified evidence** from `arvia_files/forecasting/artifacts/metrics.json` and `meta.json`.

---

## Quick Reference: Verified Hold-Out Scorecard (`Jan 2024 – Nov 2026`)

- **Total Dataset:** `311,027` stock-day observations across **101 NSE large-cap stocks**, **10 indices** (NIFTY 50, NIFTY 100, India VIX, 6–7 sector indices), and **70 scale-free features** (`June 2013 – Nov 2026`).
- **Untouched Hold-Out Size:** `N = 71,252` stock-days (`5d`), `N = 69,737` (`20d`), `N = 65,697` (`60d`).

| Metric (`20d` Untouched Hold-Out) | Value | Baseline / Context | Why It Matters to ML Evaluators |
| :--- | :---: | :---: | :--- |
| **Full-Universe Directional Accuracy** | **`54.49%`** | `51.22%` base rate (`+3.27%` edge) | Matches SCI Q1 benchmarks (*Gu et al., 2020 RFS* `~54.0%`; *Fischer & Krauss, 2018 EJOR* `54.3%`) |
| **95% Block-Bootstrap CI** | **`[53.40%, 55.63%]`** | Strictly `> 51.22%` | Proves out-of-sample directional skill is statistically significant, not luck |
| **ROC-AUC / Brier Score** | **`0.5514` / `0.2544`** | Best across all 9 models | Shows ensemble blending + isotonic calibration improves ranking & probability quality |
| **High-Conviction Accuracy (Top ~10%)** | **`60.12%`** (`n = 6,725`) | `+8.90%` over base rate | Selective prediction (abstention gate) isolates actionable high-SNR setups (`XGBoost`: `62.52%`) |
| **High-Vol / Stress Regime Accuracy** | **`64.60%`** | vs. `54.41%` in Normal regime | Models add the strongest directional protection during market sell-offs & volatility spikes |
| **60d Long-Horizon Peak (`TFT`)** | **`67.13%`** (`n = 7,578`) | `68.68%` at top 10% (`AUC 0.5285`) | Demonstrates Temporal Fusion Transformer advantage over trees at multi-month horizons |
| **Volatility Forecast Correlation ($\rho$)** | **`0.5221`** (`LGBM 0.5279`) | `Vol MAPE 25.2%` vs. `31.4%` naive | **20% error reduction** over naive vol ($R^2_{\log} = 0.252$ vs. `0.011`), powering calibrated 80% `₹` ranges |
| **Price Level Accuracy (`1 − MAPE`)** | **`94.13%`** (`96.92%` at `5d`) | Equal to random-walk (`94.13%`) | Explicitly exposes why student papers claiming "95% price accuracy" are measuring persistence, not alpha |

---

## Q1. "Why is your directional accuracy ~54.5% when many student papers claim 85%–95% stock prediction accuracy?"

### 30-Second Viva Answer
> *"In liquid large-cap equities, daily and monthly return variance is dominated by unanticipated news, macro policy, and institutional order flow, so true out-of-sample predictability has a low signal-to-noise ratio. Papers claiming 85%–95% accuracy almost always suffer from one of three methodological bugs: (1) reporting `1 − MAPE` on raw price levels—where a naive random walk $P_{t+20} = P_t$ already scores **94.1% accuracy** on our exact dataset with zero directional skill; (2) random `train_test_split` on overlapping 20-day windows, where adjacent rows share **19 out of 20 future trading days**; or (3) scaling across the full timeline. Once we enforce horizon-purged chronological splits on 69,737 untouched 2024–2026 stock-days, our **54.5% full-universe accuracy** (`+3.3%` over base rate) and **60.1% high-conviction accuracy** align directly with top SCI Q1 studies like Gu, Kelly & Xiu (2020, Review of Financial Studies, ~54.0%) and Fischer & Krauss (2018, EJOR, 54.3%)."*

### Deep Technical Follow-Up
1. **The `1 − MAPE` Level Illusion (Proven in `metrics.json`):**
   - At `5d`, predicting no change ($P_{t+5} = P_t$) gives `price_mape_naive = 0.0297` (**`97.03%` "accuracy"**). At `20d`, naive no-change gives `price_mape_naive = 0.0587` (**`94.13%` "accuracy"**).
   - Visual LSTM plots of $P_{t+1}$ vs. $P_t$ look overlapping because yesterday's price explains ~98% of tomorrow's price *level*, while explaining **0%** of $\text{sign}(P_{t+h} - P_t)$. ARVIA logs `price_mape_naive` alongside `price_mape` specifically so we never confuse persistence with predictive skill.
2. **The 95% Label-Overlap Trap:**
   - For a 20-day return $r_{t \to t+20} = \log(P_{t+20}/P_t)$, sample $t$ and sample $t+1$ share **19 identical daily returns**. Any k-fold CV or unpurged split lets tree leaves or neural weights memorize the shared 19-day path, artificially inflating test accuracy above 85%.
3. **Semi-Strong Market Efficiency Ceiling:**
   - As shown by Campbell & Thompson (2008) and Gu, Kelly & Xiu (2020), out-of-sample return $R^2$ on liquid equities is typically `0.4%–1.5%` monthly, which mathematically maps to a `53%–55%` directional hit rate across the full universe.

---

## Q2. "Is 54.5% vs. a 51.2% base rate statistically significant, or could it just be coin-flip luck?"

### 30-Second Viva Answer
> *"It is highly statistically significant. We evaluated on **69,737 untouched out-of-sample stock-day predictions** across 101 NSE stocks from January 2024 to November 2026. Because stock returns on the same date are cross-sectionally correlated, we did not rely on a naive i.i.d. binomial z-test alone—we computed **date-clustered block-bootstrap 95% confidence intervals**. The 20-day Ensemble's 95% CI is **`[53.40%, 55.63%]`**, which lies completely above the `51.22%` market base rate. Its pooled Information Coefficient (`IC`) is **`0.079`** (`AUC = 0.5514`), which in quantitative portfolio theory (`IR ≈ IC × √Breadth`) represents strong institutional signal strength across a 101-stock breadth."*

### Deep Technical Follow-Up
- Under an i.i.d. binomial test ($N = 69,737$, $p_0 = 0.5122$, $\hat{p} = 0.5449$), the standard error is $\sqrt{p_0(1-p_0)/N} = 0.00189$, yielding $z = +17.3$ ($p < 10^{-60}$).
- Even under strict **date-block bootstrapping** (accounting for both overlapping 20d horizons and cross-stock correlation on each trading day), the standard error is `~0.57%`, giving $z \approx +5.7$ ($p < 10^{-8}$) with 95% CI `[53.40%, 55.63%]`.

---

## Q3. "How can an analyst or fund actually make decisions with a 54.5% model?"

### 30-Second Viva Answer
> *"By **selective prediction (classification with abstention)**—an analyst never trades all 101 stocks every single day. Most days, a stock is in a low-signal random walk near 50/50. Using **Isotonic Calibration** learned on the 2023 calibration year, ARVIA applies a **Model-Risk Abstention Gate** (`|2p − 1| ≥ τ`): it outputs 'Balanced / Neutral' on noisy days and only flags directional setups when calibrated conviction is in the top ~10%. On those **6,725 high-conviction 20-day calls**, Ensemble accuracy jumps from **54.5% to 60.1%** (`+8.9%` edge over base rate), XGBoost reaches **62.5%**, and at 60 days our Temporal Fusion Transformer reaches **67.1%** (`68.7%` on top 10%)."*

### Deep Technical Follow-Up
- **Monotonic Coverage–Accuracy Curve (`metrics.json`, 20d Ensemble):**
  - `100%` coverage (all calls): **`54.5%`**
  - `75%` coverage: **`54.6%`**
  - `50%` coverage: **`55.3%`**
  - `30%` coverage: **`56.5%`**
  - `20%` coverage: **`57.1%`**
  - `10%` coverage (`n ≈ 6,974`): **`59.8%`** (`high_conf` gate at `9.64%` cov: **`60.12%`**)
- A strictly monotonic upward slope as coverage shrinks proves that **our calibrated probabilities genuinely rank signal-to-noise**, which is the core operational requirement for a decision-support screener (`/screener/`).

---

## Q4. "Why did LightGBM and XGBoost outperform Deep Learning (LSTM, GRU, BiLSTM-Attention, Transformer-TCN) at 5d and 20d? Why train 7 deep nets at all?"

### 30-Second Viva Answer
> *"This matches the landmark NeurIPS 2022 benchmark by **Grinsztajn, Oyallon & Varoquaux ('Why do tree-based models still outperform deep learning on typical tabular data?')**. Financial features have heavy tails, non-stationarity, and high noise, and each stock only has ~2,500 daily rows in training. Smooth over-parameterized RNNs and Transformers tend to overfit 2021–2022 regime artefacts, whereas axis-aligned histogram/depth-regularized GBDTs (`LightGBM` + `XGBoost`) isolate sharp threshold rules and achieve the best 20-day hold-out `AUC (0.5514)` and `Brier score (0.2544)`. However, keeping the 7 deep nets serves **two critical purposes**: first, **cross-family consensus** (`agreement %` and Peer-Spread in the Fused Score); second, **horizon specialization**—at the **60-day horizon**, `TFT` (`AUC 0.5285`, `67.1%` high-conf accuracy) and `GRU` (`AUC 0.5230`) beat the tree models (`AUC 0.4810`) because gated multi-head attention captures multi-month temporal structure."*

### Deep Technical Follow-Up
- **Complementary Split Geometry in the Tree Ensemble:** `LightGBM` grows leaf-wise (capturing asymmetric interactions like *high VIX + deep 52w drawdown*), while `XGBoost` grows depth-wise with L1/L2 regularization. Blending them (`0.502 LightGBM + 0.498 XGBoost` at 20d) beats every individual model in both **AUC (`0.5514` vs `0.5451` / `0.5500`)** and **Brier calibration (`0.2544` vs `0.2553` / `0.2570`)**.
- **Concrete Future Upgrade Quantified by Our Benchmark:** Adding horizon-dependent ensemble weights that include `TFT` and `GRU` at `60d` directly fixes the 60d tree-only drop-off.

---

## Q5. "In which market regimes does ARVIA perform best, and why?"

### 30-Second Viva Answer
> *"ARVIA is strongest when investors need protection most—during **High-Volatility / Bear Stress Regimes**. On the 2024–2026 hold-out, 20-day Ensemble directional accuracy is `54.4%` in Normal regimes, dips to `44.7%` during quiet Low-Vol Bull drift (where idiosyncratic retail momentum overrides mean-reversion signals), and surges to **`64.6%` during High-Vol Stress regimes** (`58.2%` at 5d). Gain-based feature importance in `meta.json` explains why: market-regime and volatility features—`Mkt_Vol_20` (`12.2%`), `India VIX` (`9.5%`), `Mkt_MA_dist_200` (`8.6%`), and `Mkt_RV_pct` (`8.3%`)—carry the strongest split gain because macro sell-offs synchronize cross-sectional stock behavior."*

---

## Q6. "Why do your models predict 4 simultaneous heads (`trend`, `price`, `vol`, `price_pred`) instead of just binary classification?"

### 30-Second Viva Answer
> *"Two reasons: **inductive regularization** and **risk-first forecasting**. In PyTorch (`architectures.py`), sharing a `LayerNorm` trunk across four 3-layer GELU MLP heads forces the encoder to learn magnitude and variance structure rather than memorizing noisy binary signs. More importantly, in financial econometrics (ARCH/GARCH volatility clustering), **second moments (volatility) are far more predictable than first moments (direction)**. Our 20-day Ensemble volatility head achieves a Pearson correlation of **$\rho = 0.522$** (`0.528` for LightGBM) and cuts volatility MAPE by **20%** below the naive trailing baseline (`25.2%` vs. `31.4%`, log-$R^2 = 0.252$ vs. `0.011`). That gives analysts calibrated **80% `₹` price ranges** and volatility-scaled risk budgets even when direction is neutral."*

---

## Q7. "Walk me through your exact anti-leakage protocol. How do I know 2024–2026 wasn't leaked during preprocessing, tuning, or backtesting?"

### 30-Second Viva Answer
> *"We enforce a **five-barrier leakage firewall** in `features.py`, `dataset.py`, `training.py`, and `dsr.py`:*
> 1. ***4-Way Chronological Partition:*** *`Train (2013–2021)` $\to$ `Validation / Early-Stopping (2022)` $\to$ `Isotonic Calibration, Recalibration & Ensemble Weighting (2023)` $\to$ `Untouched Hold-Out (2024–2026)`.*
> 2. ***Horizon Purging (Embargo):*** *At every split boundary, the final $h$ trading days (`5`, `20`, or `60`) are purged so `Close.shift(-h)` never peeks across into the next split.*
> 3. ***Backward-Only & Cross-Sectionally Scoped Features:*** *All 70 features use trailing windows (`rolling`, `ewm`), scale-free ratios (`Close/MA - 1`, `ATR %`, `Amihud`), and same-day cross-sectional percentile ranks (`CS_*` computed strictly across stocks on day $t$). `StandardScaler` is fit on `Train` only.*
> 4. ***Corporate-Action Adjustment:*** *Overnight split/bonus discontinuities are back-adjusted before return calculation.*
> 5. ***Deflated Sharpe Ratio (`dsr.py`, Bailey & López de Prado 2014):*** *Adjusts backtest Sharpe ratios for multiple-testing selection bias across $9 \times 3 = 27$ model-horizon trials ($E[\max \text{SR}]$ corrected for skewness and fat-tailed kurtosis)."*

---

## Q8. "What does the Deflated Sharpe Ratio (`dsr.py`) say about trading raw signals, and why is ARVIA positioned as decision-support rather than an automated trading bot?"

### 30-Second Viva Answer
> *"That is actually one of our proudest findings. When we run a naive mechanical long/flat backtest across all stocks with 20 bps transaction costs (`metrics.json`), the 20-day strategy earns positive returns (`+13.0%` cumulative on hold-out) with lower drawdown (`-26.8%` vs. `-31.3%` at 5d), **but its Deflated Sharpe Ratio (`p > 0.05`) shows that mechanical standalone trading across 27 tested model configurations does not beat a passive bull-market benchmark after multiple-testing adjustment**. Instead of cherry-picking a lucky backtest like typical student projects, we built `dsr.py` to prove scientifically **why** raw ML signals should not auto-trade retail accounts—and why combining selective high-conviction setups (`60.1%`), 3-Module Fusion (relative strength + news sentiment), HRP diversification, and human four-eyes analyst review is the right institutional architecture."*

---

## Q9. "How does the 3-Module Fused Score (`0–100`) work mathematically, and why not just display raw `P(up)`?"

### 30-Second Viva Answer
> *"During a strong bull or bear market, macro features push raw calibrated `P(up)` up or down for almost all 101 stocks together, making it hard to spot relative winners. In `research/fusion.py`, `compute_fused_signal` removes market-wide regime bias by anchoring at `50` and adding three bounded, orthogonal alpha modules:*
> - ***Module 1 — Models vs. Peer Universe (`±24 pts`):*** *Compares the stock's Ensemble and 7-DL average `P(up)` against the **same-day 101-stock median** (`260 × ΔEnsemble + 60 × ΔDL`).*
> - ***Module 2 — Relative Trend (`±18 pts`):*** *Weights 20-day outperformance vs. **NIFTY 50** (`1.8 × Rel_Ret_20`) and its **Sector Index** (`1.2 × Sec_Rel_Ret_20`).*
> - ***Module 3 — Live News Sentiment (`±14 pts`):*** *Scores recent Google News RSS headlines via our financial lexicon / optional FinBERT, scaled by headline count confidence $\min(1, N_{\text{news}}/5)$.*
> *The clipped `[8, 92]` score maps cleanly into 5 transparent setup tiers (`Bullish`, `Mild Bullish`, `Balanced`, `Mild Bearish`, `Bearish`)."*

---

## Q10. "How do you prevent LLM hallucinations in Hana (`qwen2.5:1.5b`) and Research Briefs?"

### 30-Second Viva Answer
> *"The LLM is strictly a **verbalizer, never a calculator or knowledge source**. When a user asks Hana a question (`/anchor/`), Django's deterministic intent router resolves the ticker(s) or top Screener setups, computes exact `₹` prices, `5D/20D/60D` forecasts, 80% volatility ranges, and sentiment scores in Python, and **streams Chunk 1 (Chart.js visual JSON) directly to the frontend** before the LLM even speaks. Only a compact, verified JSON fact block plus the last 4 messages is passed to local Ollama (`qwen2.5:1.5b`, `temperature=0.2`, `85-token` cap, `₹` currency guard, strict non-advisory prompt). If Ollama is offline or times out (`>4s`), a deterministic Python template generates the exact same 3-bullet answer with zero hallucination risk."*

---

## Q11. "Why did you use Hierarchical Risk Parity (HRP) and Stress-Regime Correlation in the Correlation module?"

### 30-Second Viva Answer
> *"Classical Markowitz mean-variance optimization (`Σ⁻¹μ`) requires inverting a noisy covariance matrix—when two Indian IT or Banking stocks are highly correlated ($\rho > 0.70$, e.g., TCS and INFY), matrix inversion amplifies estimation error into extreme, concentrated weights ('Markowitz's curse'). **López de Prado's Hierarchical Risk Parity (HRP, 2016)** uses single-linkage hierarchical clustering + quasi-diagonalization + recursive bisection to allocate inverse-variance weights **without inverting $\Sigma$**. Furthermore, diversification disappears during crashes, so ARVIA explicitly computes a separate **Stress-Regime Correlation matrix** on the top 20% highest-volatility NIFTY 50 days so analysts see hidden tail-risk concentration."*

---

## Q12. "If given 3 more months, what are the highest-impact ML upgrades you would make?"

### 30-Second Viva Answer
> *"Three concrete, data-validated upgrades:*
> 1. ***Horizon-Specialized Meta-Ensembling:*** *Replace static validation Brier weights at `60d` with a regime- and horizon-aware meta-learner that weights **TFT (`60d AUC 0.5285`, `67.1%` high-conf acc)** and **GRU (`AUC 0.5230`)** alongside GBDTs.*
> 2. ***Graph Neural Contagion Features (`GCN-Patch / GCN-Transformer`):*** *In our secondary research experiments (`Arvia_models/`), we prototyped Graph Convolutional sequence architectures (`GCN-LSTM`, `GCN-TCN`, `GCN-Patch`, `GCN-Transformer`) using cross-peer return/sentiment graphs (`graph_peer_ret`, `mkt_absorb`); integrating supply-chain and sector-graph embeddings into production inference is our next step.*
> 3. ***India-Specific Institutional & Event Alpha:*** *Incorporate daily NSE **FII/DII institutional flow tapes**, **quarterly earnings-date indicators**, and **RBI MPC event flags** to capture fundamental catalysts that pure OHLCV + headline RSS miss."*
