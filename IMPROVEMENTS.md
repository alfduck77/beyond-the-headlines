# Beyond the Headlines improvement roadmap

Baseline: successful run 9, commit 2e59a6439369a7f2039138d533430f099b3dbae3, branch baseline-run-9.
2732 substantive words, 1034.6 seconds audio, 516 seconds audio generation, 12.4 MB. All five sections passed first attempt on Gemini 3.1 Flash Lite.

## Presentation
- [ ] Welcome, spoken weekday/date, 50–250 word episode overview, fallback welcome, transitions and closing; keep editorial word limits unchanged.
- [ ] Check pronunciation, pacing, omissions and written/spoken equivalence.

## Execution efficiency
- [x] Cache installed Python audio environment (`bth-audio-venv` keyed on `requirements.txt`) and verify cache benefit.
- [ ] Check system packages before installation.
- [x] Pin compatible dependencies (`torch==2.15.0`, Kokoro stack in `requirements.txt`, research stack in `requirements-research.txt`) and upgrade `upload-pages-artifact` to `v5`.
- [ ] Migrate off `torch.jit.script` / `weight_norm` deprecations before `torch 2.15.0` ages out.
- [x] Add optional `BTH_TORCH_THREADS` hook to benchmark CPU threading.
- [x] Split `podcast.yml` into separate `research`, `audio`, and `deploy` jobs (faster runs, isolated audio retries).
- [ ] Benchmark CPU threading, batching and runner architectures.
- [ ] Measure stage timings and resource consumption.

## Recovery
- [ ] Verify evidence and validated section restoration.
- [x] Persist validated briefing drafts before audio generation and skip MP3 downloads on skipped runs (`restore_history.py --text-only`).
- [x] Harden rundown with normalization and checkpointed per-desk fallback (`research_briefing.py`).
- [x] Add global Gemini call budget guard (`BTH_MAX_MODEL_CALLS`, default `55`) in `PacedGemini`.
- [ ] Preserve partial audio through downstream failures.
- [ ] Verify scheduled recovery, duplicate prevention, fresh-start behavior and permanent versus temporary API error handling.

## Research
- [x] Replace dead `eia.gov` RSS feed (HTTP 403) with `energy.gov` and `canarymedia.com`; track per-host article extraction errors in diagnostics.
- [ ] Audit remaining RSS feeds, expand quality sources, improve full-text extraction, avoid duplicate downloads.
- [ ] Verify Deep Dive candidate selection and fallback.
- [ ] Persist historical story manifests; prioritize significance; review factual accuracy, depth and duplication.

## Models
- [x] Track total Gemini calls vs budget and rundown mode (`global` / `per_desk_fallback` / `restored`).
- [ ] Track success, latency, tokens and quota by model and section.
- [ ] Optimize fallback order, repeated failure handling, targeted repair and prompt size.
- [ ] Investigate alternative free API providers.

## Storage
- [ ] Verify eight-episode retention, Pages-only generated media, artifact expiration and obsolete cache cleanup.
- [ ] Review Actions minutes, storage, MP3 compression and history download efficiency.

## Monitoring and acceptance
- [x] Real-time audio chunk progress logging (`generate_audio.py`) and Markdown job summary (`write_step_summary.py`).
- [x] Add optional `BTH_ALERT_WEBHOOK_URL` alert hook (ntfy.sh / Discord / Slack) for final 7:45 PM and capped watchdog failures.
- [ ] Verify Pages, RSS and Pocket Casts delivery.
- [ ] Achieve five consecutive successful scheduled productions.

Avoid modifying code during active runs. Review logs before revisions. Prefer focused tests without publishing or regenerating an entire episode where possible.
