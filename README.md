# Beyond the Headlines

Daily world affairs, public policy, health, science and a deep dive. Feed: https://alfduck77.github.io/beyond-the-headlines/feed.xml . Eight retained episodes; feed is accessible to anyone with the URL.

## Production

The GitHub Actions podcast workflow restores published history, researches and validates an episode using Gemini, renders Liam with Kokoro, verifies the RSS and deploys to Pages. Production targets 2 PM Central onward. Scheduled runs and manual recovery skip if today's episode is already in restored history. A green skipped workflow is not proof of publication.

## Watchdog

BTH Publication Watchdog checks today's RSS GUID, audio duration, enclosure URL and public byte count, without using Gemini or Kokoro. It only dispatches missing-episode recovery when a valid feed is confirmed missing today's entry; it avoids active jobs and caps manual dispatches at three per Central day. Before 2 PM it only checks; at/after 7:45 PM it fails if still missing and does not recover. Configure independent cron-job.org checks as described in [WATCHDOG_SETUP.md](WATCHDOG_SETUP.md). GitHub's internal schedule is a secondary safeguard.

## Development

See [IMPROVEMENTS.md](IMPROVEMENTS.md) and the shared private [podcast-toolkit](https://github.com/alfduck77/podcast-toolkit). Test separately before publishing. No paid API fallback without approval.

## Pronunciation and spoken text

Uses the reviewed vendored speech snapshot v0.1.2 from https://github.com/alfduck77/podcast-toolkit/tree/93cd4ccb9d81efb614a07d40f358beabeb743249/speech/v0.1.2 . The validated written script and source links are unchanged. Speech preparation applies only to the narration passed to Kokoro, retains am_liam at native speed, and reads ERA as separate letters and uses the listener's preferred American pronunciation of Notre Dame in every context. Run `python -m unittest -v test_speech_prep` for offline regression tests. Dictionary phonemes were listener-approved in GeminiPod; confirm the voice-specific result in normal listening. Update the toolkit and copy reviewed versions deliberately; no private-repo credential or moving runtime dependency.
