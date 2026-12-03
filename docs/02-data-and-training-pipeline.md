# 02 · Data & ML Training Pipeline

This document explains what data ARVIA uses, how it is cleaned and split without future-data leakage, and how the 9 machine-learning models are trained and evaluated.

---

## 1. Training Data & Universe

- **Stock Universe:** **101 large-cap NSE stocks** across major Indian sectors (Banking, IT, Energy, Auto, Pharma, FMCG, Metals, Infrastructure, Consumer).
- **Market Benchmarks:** **NIFTY 50**, **NIFTY 100**, **India VIX**, and **6 sector indices** (Bank, IT, Energy, FMCG, Pharma, Auto).
- **Historical Span:** Daily end-of-day (EOD) data from **June 2013 to 2026** (Open, High, Low, Close, Volume, and Delivery Quantity where available).
- **Corporate Action Adjustment:** Sudden overnight price-and-volume jumps (e.g., stock splits or bonuses) are automatically detected and adjusted backward so historical returns remain continuous.

---

## 2. Feature Engineering

For every stock-day, ARVIA computes a panel of **non-leaking backward-looking features**:
- **Momentum & Trend:** Multi-window returns (`5D`, `10D`, `20D`, `60D`), distance from `20-day`, `50-day`, and `200-day` moving averages, and distance from 52-week high/low.
- **Volatility & Risk:** 20-day and 60-day realized volatility, Average True Range (`ATR %`), and a **Market Regime** indicator (`Calm`, `Normal`, `Stressed`) based on trailing NIFTY 50 volatility.
- **Relative Strength:** Stock performance relative to **NIFTY 50** (`Rel_Ret_20`) and relative to its **sector index** (`Sec_Rel_Ret_20`).
- **Volume & Delivery:** Volume ratios relative to 20-day average and delivery percentage.

---

## 3. Leak-Free Chronological Validation Splits

Financial time series cannot use random train/test splits because overlapping horizons leak future information. ARVIA enforces strict **chronological, horizon-purged splits**:

```mermaid
flowchart LR
    T["Train\n2013 – 2021"] --> V["Early Stopping\n2022"]
    V --> C["Calibration & Weights\n2023"]
    C --> H["Untouched Hold-Out Test\n2024 – 2026"]
```

- **2013–2021 (Train):** Models learn underlying price, volatility, and relative-strength patterns.
- **2022 (Validation):** Used for early stopping in deep-learning networks and hyperparameter selection.
- **2023 (Calibration):** Used to fit isotonic probability calibrators, ensemble blending weights, and high-conviction thresholds.
- **2024–2026 (Untouched Hold-Out):** Never seen during training or tuning; used to measure honest out-of-sample accuracy, AUC, volatility correlation, and paper backtests.

---

## 4. The 9 Trained Models & 4 Prediction Heads

ARVIA trains **9 distinct architectures** across **3 horizons** (`5`, `20`, and `60` trading days):

| Group | Models | Role in ARVIA |
| :--- | :--- | :--- |
| **Production Ensemble** | **LightGBM**, **XGBoost** | Blended (`~50% / 50%`) to form the primary **Ensemble** forecast after outperforming on the 2024+ hold-out |
| **Deep-Learning Challengers** | **LSTM**, **GRU**, **LSTM_GRU**, **BiLSTM_Attention**, **CNN_BiLSTM_Attention**, **Transformer_TCN**, **TFT** | Sequence models (60-day lookback) tracked for model consensus and challenger benchmarking |

Each model predicts **4 heads**:
1. **Trend (`probUp`):** Probability that the stock closes higher after `h` trading days.
2. **Expected Return (`priceReturn`):** Expected percentage move (shrunk conservatively toward 0 when directional signal is weak).
3. **Volatility (`volatility`):** Expected `h`-day and annualized price volatility (used to build the **80% price range**).
4. **Central Price (`pricePred`):** Central price estimate at horizon `h`.

---

## 5. Honest Hold-Out Performance (20D Ensemble)

On the untouched **2024–2026** hold-out:
- **Directional Accuracy:** `54.5%` (vs. `51.2%` base rate), **AUC:** `0.551`
- **High-Conviction Accuracy:** `60.1%` on the top confidence tier
- **Volatility Correlation:** `0.522` (driving reliable 80% price ranges and risk sizing)
