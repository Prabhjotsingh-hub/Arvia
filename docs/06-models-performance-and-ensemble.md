# 06 — Forecasting Models: Architecture, Performance, and Ensembling

ARVIA's forecasting engine (`arvia_files/forecasting/ml/`) trains **9 distinct model families**—2 gradient-boosted decision tree (GBDT) models and 7 PyTorch deep-learning sequence models—and combines them into a calibrated **Ensemble**.

---

## 1. Multi-Output Formulation

Every model predicts **4 targets** simultaneously across **3 forecast horizons** (`5d`, `20d`, `60d`):

| Output Head | Target | Activation / Post-Processing |
| :--- | :--- | :--- |
| **`trend`** | Binary up/down direction | `sigmoid` (DL) / `predict_proba` (GBDT) → calibrated probability $p_{\text{up}}$ |
| **`price`** | Scaled log-return | Linear output → rescaled by `ret_scale(h)` and recalibrated |
| **`vol`** | Realized volatility multiplier | `clamp(softplus(x), max=10.0)` (DL) → recalibrated via `vol_a + vol_b * vol` |
| **`price_pred`** | Auxiliary price/return target | Linear output → recalibrated |

In PyTorch models, all 4 heads share a common `MultiOutputHead` (`architectures.py`) consisting of `LayerNorm(enc_dim)` followed by four parallel 3-layer MLPs (`Linear → GELU → Dropout → Linear → GELU → Dropout → Linear`).

---

## 2. How Each Model Works

### A. Tabular Gradient-Boosted Decision Trees (`TreeMultiOutput`)
Both tree models operate on flattened tabular feature snapshots and wrap separate estimators per target (`trend`, `price`, `vol`, `price_pred`) inside `TreeMultiOutput`:
1. **`LightGBM`**: Leaf-wise gradient-boosted trees optimized for fast histogram-based splitting on tabular technical, cross-sectional, and macro features.
2. **`XGBoost`**: Depth-wise regularized gradient-boosted trees with L1/L2 leaf regularization, capturing non-linear feature interactions with different split geometry than LightGBM.

### B. Recurrent Neural Networks
3. **`LSTM` (`MultiOutputLSTM`)**: 2-layer unidirectional LSTM (`hidden_dim=64`, `dropout=0.3`) over the lookback sequence. Uses the final hidden state $h_n[-1]$ as the sequence encoding.
4. **`GRU` (`MultiOutputGRU`)**: 2-layer unidirectional Gated Recurrent Unit (`hidden_dim=64`, `dropout=0.3`), which merges cell and hidden states for fewer parameters and faster convergence than LSTM.
5. **`LSTM_GRU` (`MultiOutputLSTM_GRU`)**: Stacked hybrid—a 2-layer LSTM feeds into a 1-layer GRU, taking the final time-step output `gru_out[:, -1, :]` to combine LSTM's long-term memory with GRU's gating.

### C. Attention & Hybrid Networks
6. **`BiLSTM_Attention` (`MultiOutputBiLSTMAttention`)**: 2-layer bidirectional LSTM (`hidden_dim=64` per direction → `128` total) followed by a learned additive attention layer (`Linear → Tanh → Linear → Softmax`) that weights all time steps rather than relying only on the last step.
7. **`CNN_BiLSTM_Attention` (`MultiOutputCNNBiLSTMAttention`)**: Two 1D convolutional layers (`cnn_filters=64`, `kernel_size=3`, `BatchNorm1d`, `GELU`) extract local short-term motifs first, then feed into a 2-layer BiLSTM with additive attention.

### D. Temporal & Transformer Networks
8. **`Transformer_TCN` (`MultiOutputTransformerTCN`)**: Three causal dilated 1D convolutions (`CausalConv1d` with `dilation=1, 2, 4` and `kernel_size=3`) capture multi-scale causal patterns without future leakage, followed by `LayerNorm`, a 2-layer `TransformerEncoder` (`4` heads, `GELU`), and global average pooling.
9. **`TFT` (`MultiOutputTFT`)**: Inspired by the Temporal Fusion Transformer—projects inputs to `hidden_dim=64`, applies 2 Gated Residual Networks (`GRN` with `ELU` + `GLU` gating + `LayerNorm`), a 4-head `MultiheadAttention` block with `GLU` residual gating, a final `GRN`, and global average pooling.

---

## 3. Model Performance (Holdout Evaluation)

Metrics below are from `arvia_files/forecasting/artifacts/metrics.json` on the holdout split (`n = 71,252` for 5d; `n = 69,737` for 20d; `n = 65,697` for 60d).

### 5-Day Horizon (`5d`)
| Model | Accuracy | AUC | Brier | High-Conf Acc (Cov) | Vol Corr | Price MAPE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **LightGBM** | **0.5162** | **0.5267** | 0.2564 | 0.5317 (42.0%) | 0.3980 | 0.0301 |
| **XGBoost** | 0.5109 | 0.5173 | 0.2547 | 0.5340 (21.9%) | 0.3996 | 0.0318 |
| **LSTM** | 0.5079 | 0.5217 | 0.2535 | **0.5631** (16.2%) | 0.2880 | **0.0297** |
| **GRU** | 0.5060 | 0.5159 | 0.2541 | 0.5299 (29.1%) | 0.2897 | **0.0297** |
| **LSTM_GRU** | 0.5060 | 0.5071 | 0.2547 | 0.5060 (100.0%) | 0.2890 | **0.0297** |
| **BiLSTM_Attention** | 0.5060 | 0.5049 | 0.2546 | 0.5074 (96.1%) | 0.2944 | **0.0297** |
| **CNN_BiLSTM_Attention** | 0.5153 | 0.5167 | **0.2511** | 0.5194 (16.8%) | 0.2929 | **0.0297** |
| **Transformer_TCN** | 0.5128 | 0.5099 | 0.2525 | 0.5215 (23.9%) | 0.2880 | 0.0298 |
| **TFT** | 0.5034 | 0.4977 | 0.2552 | 0.5048 (98.5%) | 0.2946 | **0.0297** |
| **Ensemble** | 0.5132 | 0.5230 | 0.2581 | 0.5403 (33.5%) | **0.3997** | 0.0308 |

### 20-Day Horizon (`20d`)
| Model | Accuracy | AUC | Brier | High-Conf Acc (Cov) | Vol Corr | Price MAPE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **LightGBM** | **0.5449** | 0.5451 | 0.2553 | 0.5829 (11.8%) | **0.5279** | 0.0587 |
| **XGBoost** | 0.5122 | 0.5500 | 0.2570 | **0.6252** (10.8%) | 0.5125 | 0.0587 |
| **LSTM** | 0.5121 | 0.5194 | 0.2629 | 0.5116 (93.9%) | 0.4485 | **0.0586** |
| **GRU** | 0.5011 | 0.5027 | 0.2656 | 0.5439 (23.3%) | 0.4424 | **0.0586** |
| **LSTM_GRU** | 0.5121 | 0.5066 | 0.2643 | 0.5121 (100.0%) | 0.4414 | **0.0586** |
| **BiLSTM_Attention** | 0.5068 | 0.5000 | 0.2713 | 0.5064 (99.3%) | 0.4596 | **0.0586** |
| **CNN_BiLSTM_Attention** | 0.4966 | 0.4943 | 0.2653 | 0.4909 (10.8%) | 0.4524 | 0.0595 |
| **Transformer_TCN** | 0.4884 | 0.4856 | 0.2631 | 0.5067 (20.6%) | 0.4357 | 0.0625 |
| **TFT** | 0.5121 | 0.5322 | 0.2645 | 0.6146 (13.6%) | 0.4523 | **0.0586** |
| **Ensemble** | **0.5449** | **0.5514** | **0.2544** | 0.6012 (9.6%) | 0.5221 | 0.0587 |

### 60-Day Horizon (`60d`)
| Model | Accuracy | AUC | Brier | High-Conf Acc (Cov) | Vol Corr | Price MAPE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **LightGBM** | **0.5134** | 0.4755 | 0.3106 | 0.4767 (33.4%) | **0.5339** | 0.1010 |
| **XGBoost** | 0.4993 | 0.4730 | 0.3303 | 0.4738 (40.3%) | 0.5141 | 0.1010 |
| **LSTM** | 0.4989 | 0.5055 | 0.2939 | 0.5740 (13.1%) | 0.4816 | 0.1009 |
| **GRU** | 0.4913 | 0.5230 | 0.2959 | 0.5914 (19.9%) | 0.4892 | 0.1015 |
| **LSTM_GRU** | 0.4778 | 0.4788 | 0.3377 | 0.4530 (22.8%) | 0.4816 | 0.1021 |
| **BiLSTM_Attention** | 0.5001 | 0.4895 | 0.3128 | 0.5151 (19.4%) | 0.5072 | 0.1023 |
| **CNN_BiLSTM_Attention** | 0.5132 | 0.4706 | 0.2900 | 0.5097 (10.1%) | 0.4994 | 0.1024 |
| **Transformer_TCN** | 0.5115 | 0.4623 | 0.2947 | 0.4920 (15.2%) | 0.4816 | 0.1096 |
| **TFT** | 0.4938 | **0.5285** | **0.2846** | **0.6713** (11.5%) | 0.5010 | **0.1008** |
| **Ensemble** | 0.5079 | 0.4810 | 0.3263 | 0.4769 (42.7%) | 0.5260 | 0.1010 |

---

## 4. How Combining Them Improves Performance

### Inference & Calibration Pipeline
In `arvia_files/forecasting/ml/inference.py` (`Forecaster.predict`), raw predictions are not simply averaged:

```mermaid
flowchart LR
    R[Raw Model Outputs] --> RC[Per-Model Recalibration<br/>price_k, price_pred_k, vol_a/b]
    R --> CAL[Per-Model Probability<br/>Calibration]
    RC --> W[Validation-Weighted Sum<br/>ensemble_weights]
    CAL --> W
    W --> ECAL[Ensemble-Level<br/>Probability Calibration]
    ECAL --> OUT[Final Ensemble Forecast<br/>+ Model Agreement %]
```

Current `ensemble_weights` in `meta.json` (learned from validation performance in `training.py`):
- **5d**: `LightGBM: 0.4918`, `XGBoost: 0.5082`
- **20d**: `LightGBM: 0.5021`, `XGBoost: 0.4979`
- **60d**: `LightGBM: 0.5547`, `XGBoost: 0.4453`

### Why Combining Helps
1. **Higher Discrimination & Better Calibration (20d)**: At the 20-day horizon, the Ensemble achieves the **highest AUC (`0.5514`)** and **lowest Brier score (`0.2544`)** of any model, while matching LightGBM's top accuracy (`0.5449`). Blending leaf-wise (LightGBM) and depth-wise (XGBoost) trees smooths out individual split-boundary noise.
2. **Stronger High-Confidence & Volatility Signals (5d)**: At 5 days, the Ensemble's high-confidence accuracy (`0.5403` at 33.5% coverage) and volatility correlation (`0.3997`) both beat LightGBM (`0.5317`, `0.3980`) and XGBoost (`0.5340`, `0.3996`) individually.
3. **Cross-Model Agreement**: By running all 9 models at inference time, `Forecaster` also computes `agreement` (`%` of models agreeing on direction) and `modelsUp / modelsTotal`, giving downstream investors and the Research Engine a consensus signal even when a model has zero ensemble weight.
4. **Horizon Specialization Opportunity**: At 60 days, `TFT` (`AUC 0.5285`, `hc_acc 0.6713`) and `GRU` (`AUC 0.5230`) outperform the tree-only ensemble (`AUC 0.4810`), showing that future weight tuning to include sequence models at longer horizons can further lift 60d performance.
