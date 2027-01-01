# Casper Performance Guide

Latency budgets, profiling, and optimization for the 16GB M-series target.

## Latency Budgets (from `config/settings.yaml -> latency_budgets_ms`)

| Stage | Target |
|-------|--------|
| Wake word detect | 500ms |
| VAD | 32ms |
| STT first token | 500ms |
| Router pre-filter | <50ms |
| TTS first byte | 300ms |
| First token (wake→STT) | 500ms |
| End-to-end (typical task) | ~5s |

## Profiling

### Component timing
Wrap hot paths with the shared metrics collector:

```python
from src.shared.metrics import timed, get_collector

with timed("L4_ROUTER", "route"):
    decision = router.route(text)

print(get_collector().summary())   # min/max/avg latency per component
```

### Memory tracking
Run the memory monitor (`src/l9_infrastructure/memory_monitor.py`) which
samples every 5s and warns below 4GB available.

### End-to-end latency
Use `notebooks/03_latency_profiling.ipynb` to record per-layer timings across
a full user → code → output flow.

## Optimization Rules

1. **Never co-load two heavy models.** DeepSeek-R1-14B (9GB) + Qwen-Coder-7B
   (7.5GB) exceeds 16GB. Use `keep_alive=0` unloads (see
   `config/models.yaml` `unload_strategy`).
2. **Compress context past 4000 tokens.** The memory router runs a
   compression step when chat history grows beyond the threshold
   (`config/settings.yaml` `context_windows.chat_compression_threshold_tokens`).
3. **Use 384-D embeddings.** `all-MiniLM-L6-v2` keeps ChromaDB small and fast.
4. **Stream everything.** STT and TTS are streaming; never buffer full audio
   before processing.
5. **Regex routing first.** <50ms direct execution avoids model load for
   deterministic commands.

## Bottleneck checklist

- Router > 50ms → check `pattern_matcher.py` regex ordering (put common patterns first).
- TTS first byte > 300ms → confirm `kokoro-mlx` on-chip; pre-warm the voice.
- STT > 200ms → reduce input chunk size; verify no VAD churn.
- Swapping → monitor `data/` index size; archive `conversation_logs/` weekly.