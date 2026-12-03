# 03 · Fusion Engine, Research Briefs & Correlation Map

Raw model probabilities alone can be skewed by overall market regimes (for example, a strong bull year lifting all stocks together). ARVIA's **Research & Fusion** layer solves this by combining three independent signals into one transparent score.

---

## 1. The 3-Module Fused Score (`0–100`)

```mermaid
flowchart LR
    M1["Module 1: Models vs Peers\n(Ensemble + 7 DL Spread vs Universe Median)"] --> Score["Fused Score (0–100)\n& 5-Tier Rating"]
    M2["Module 2: Trend vs Market\n(20D Relative Strength vs NIFTY & Sector)"] --> Score
    M3["Module 3: News Sentiment\n(Google News RSS + Financial Lexicon)"] --> Score
```

1. **Models vs Peers (`±24 pts`):** Compares the stock's Ensemble and 7 deep-learning challenger probabilities against the **101-stock universe median** for that horizon, stripping out market-wide regime bias.
2. **Trend vs NIFTY & Sector (`±18 pts`):** Measures whether the stock is genuinely outperforming or lagging the **NIFTY 50** and its **sector index** over the past 20 trading days.
3. **News Sentiment (`±14 pts`):** Fetches recent Indian financial news headlines via Google News RSS and scores them using a domain-tuned financial lexicon (with optional FinBERT support).

The combined score maps into **5 clear tiers**:
- `62–100`: **Bullish lean**
- `54–61`: **Mild bullish lean**
- `46–53`: **Balanced / Range-bound**
- `38–45`: **Mild bearish lean**
- `0–37`: **Bearish lean**

---

## 2. Custom Horizon Scaling (`1–120` Trading Days)

While models are trained on `5D`, `20D`, and `60D` horizons, users can request any custom horizon (`1–120` trading days) on the Dashboard:
- ARVIA anchors directional probabilities to the nearest trained horizon (`5D`, `20D`, or `60D`).
- Volatility scales with the square root of time, and expected return scales linearly, recomputing the **80% price range** while displaying an explicit **Custom Horizon Warning**.

---

## 3. Research Briefs & Human-in-the-Loop Review

Saved **Research Briefs** (`/research/`) capture a point-in-time snapshot of:
- The Fused Score, 3-module driver breakdown, and plain-English summary (optionally phrased by `qwen2.5:1.5b` and cached).
- Top drivers, risk flags (volatility, model-risk gate, drawdown, concentration, data staleness), and risk-mitigation sizing levels.
- **View Modes:** Users can switch between *Quick Summary*, *Drivers & Risks*, *Models & News*, and *Full Report*.
- **Audit Trail:** Briefs start as `draft` and can be `approved` or `rejected` with reviewer notes.

---

## 4. Correlation & Risk-Parity Map

The **Correlation Map** (`/research/correlation/`) helps investors avoid hidden portfolio concentration:
- **Normal vs. Stress Correlation:** Compares pairwise stock correlations on normal days against **stress days** (top 20% highest-volatility NIFTY 50 days), showing how diversification often shrinks during market sell-offs.
- **Hierarchical Risk Parity (HRP):** Clusters correlated stocks and computes risk-balanced framing weights.
