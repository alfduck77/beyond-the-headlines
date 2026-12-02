# Beyond the Headlines improvement roadmap

Baseline: successful run 9, commit 2e59a6439369a7f2039138d533430f099b3dbae3, branch baseline-run-9.
2732 substantive words, 1034.6 seconds audio, 516 seconds audio generation, 12.4 MB. All five sections passed first attempt on Gemini 3.1 Flash Lite.

## Presentation
- [ ] Welcome, spoken weekday/date, 50–250 word episode overview, fallback welcome, transitions and closing; keep editorial word limits unchanged.
- [ ] Check pronunciation, pacing, omissions and written/spoken equivalence.

## Execution efficiency
- [ ] Cache installed Python environment and verify cache benefit.
- [ ] Check system packages before installation.
- [ ] Pin compatible dependencies; investigate PyTorch weight_norm and jit.script warnings and deprecated Node action.
- [ ] Benchmark CPU threading, batching and runner architectures.
- [ ] Measure stage timings and resource consumption.

## Recovery
- [ ] Verify evidence and validated section restoration.
- [ ] Preserve completed script, audio and partial audio through downstream failures.
- [ ] Verify scheduled recovery, duplicate prevention, fresh-start behavior and permanent versus temporary API error handling.

## Research
- [ ] Audit RSS feeds, expand quality sources, improve full-text extraction, avoid duplicate downloads.
- [ ] Verify Deep Dive candidate selection and fallback.
- [ ] Persist historical story manifests; prioritize significance; review factual accuracy, depth and duplication.

## Models
- [ ] Track success, latency, tokens and quota by model and section.
- [ ] Optimize fallback order, repeated failure handling, targeted repair and prompt size.
- [ ] Investigate alternative free API providers.

## Storage
- [ ] Verify eight-episode retention, Pages-only generated media, artifact expiration and obsolete cache cleanup.
- [ ] Review Actions minutes, storage, MP3 compression and history download efficiency.

## Monitoring and acceptance
- [ ] Real-time audio progress, stage timings, cache statistics, actionable warnings, job summary and historical performance.
- [ ] Verify Pages, RSS and Pocket Casts delivery.
- [ ] Achieve five consecutive successful scheduled productions.

Avoid modifying code during active runs. Review logs before revisions. Prefer focused tests without publishing or regenerating an entire episode where possible.
