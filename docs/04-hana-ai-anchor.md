# 04 · Hana AI Anchor Architecture

**Hana** (`/anchor/`) is ARVIA's interactive visual and voice research co-pilot. She is designed to explain market data and forecasts in **3 crisp bullets** while rendering live charts and tables alongside her voice.

---

## Architecture & Request Lifecycle

```mermaid
sequenceDiagram
    participant U as User Browser
    participant B as Django Anchor Backend
    participant D as ARVIA Data & ML
    participant L as Local Ollama (qwen2.5:1.5b)
    participant V as Edge-TTS / Avatar

    U->>B: Send question + last 4 messages
    B->>D: Intent routing (stock / discovery / market)
    D-->>B: Grounded JSON (quotes, 5D/20D/60D, sentiment)
    B-->>U: Stream Chunk 1: Visual Context JSON
    U->>U: Render Chart.js line/bar graph + summary table
    B->>L: System prompt + trimmed context + 4-msg history
    L-->>B: Stream concise 3-bullet reply (cap: 85 tokens)
    B-->>U: Stream text tokens (₹ currency guard)
    U->>V: Synthesize speech + Live2D lip-sync
```

---

## Key Design Decisions

1. **Intent-Aware Context Routing (No Context Stuffing):**
   - When a user names a stock (e.g., *"Compare Reliance and TCS"*), Hana loads only those stocks.
   - When a user asks a broad discovery question (*"Which stocks look strongest?"*), Hana pulls the **top 3 ranked setups** from the Screener instead of staying locked onto a previous stock.
   - Only the last **4 messages** are sent to the LLM, and a **`↺ New chat`** button resets thread state cleanly.
2. **Visual-First, Audio-Friendly Responses:**
   - **Single Stock:** Renders a **Chart.js Line Graph** (`Today → 5D → 20D → 60D`) with dashed `80% High` / `80% Low` price range lines.
   - **Multi-Stock Comparison:** Renders a grouped **Chart.js Bar Chart** across `5D / 20D / 60D` Fused Scores plus a comparison table with live news sentiment.
   - **Market Close:** Renders a horizontal green/red **Sector Performance** bar chart.
   - Charts are gated (`show_chart`) so they do not repeat unnecessarily on follow-up risk or clarification questions.
3. **Concise Narration & Offline Fallback:**
   - `qwen2.5:1.5b` is capped at `85` tokens and prompted to output **3 short bullets** (`Prediction`, `Confidence`, `Range / Risk`) in Indian Rupees (`₹`).
   - If Ollama is offline, a deterministic data-grounded responder generates the exact same 3-bullet format.
4. **Voice & Live2D Controls:**
   - Uses `edge-tts` (`en-IN-NeerjaNeural`) with Live2D `MotionSync` lip-sync (falling back to browser speech synthesis), plus **`⏸ Pause / ▶ Resume`** and **`🔊 Mute / 🔇 Unmute`** controls.
