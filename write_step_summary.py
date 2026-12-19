"""Write a concise Markdown summary of a BTH run to GITHUB_STEP_SUMMARY (or stdout)."""
import json
import os
from collections import Counter
from pathlib import Path


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build_summary(diagnostics_path="research-diagnostics.json", audio_path="audio-stats.json", briefing_path="briefing.json"):
    lines = ["## Beyond the Headlines Run Summary", ""]
    diag = _load_json(diagnostics_path)
    briefing = _load_json(briefing_path)
    audio = _load_json(audio_path)

    if not diag and not briefing and not audio:
        lines.append("No diagnostics files found (run may have been skipped or failed before research).")
        return "\n".join(lines) + "\n"

    if diag:
        status = "Validated" if diag.get("validated") else ("Blocked" if diag.get("provider_blocked") else "Incomplete / Failed")
        lines.append(f"- **Date:** {diag.get('date', 'unknown')}")
        lines.append(f"- **Research status:** {status}")
        if diag.get("provider_blocked"):
            lines.append(f"- **Provider block:** `{diag['provider_blocked']}`")
        calls = diag.get("model_calls")
        limit = diag.get("model_call_limit")
        if calls is not None:
            budget = f"{calls}/{limit}" if limit else str(calls)
            lines.append(f"- **Gemini calls:** {budget}")
        if diag.get("rundown_mode"):
            lines.append(f"- **Rundown mode:** `{diag['rundown_mode']}`")
        if diag.get("word_count") is not None:
            edition = "short edition" if diag.get("short_edition") else "full edition"
            lines.append(f"- **Script length:** {diag['word_count']} words ({edition})")
        if diag.get("overview"):
            lines.append(f"- **Overview:** {diag['overview']}")

        sections = diag.get("approved_sections") or {}
        if sections:
            lines.extend(["", "### Approved Sections", "", "| Section | Words |", "| --- | ---: |"])
            for section, words in sections.items():
                lines.append(f"| {section} | {words} |")

        feeds = (diag.get("research") or {}).get("feeds") or []
        if feeds:
            counts = Counter(f.get("status", "unknown") for f in feeds)
            lines.extend(["", f"### Feeds ({len(feeds)} total)", ""])
            lines.append(", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
            bad = [f for f in feeds if f.get("status") != "ok"]
            for f in bad[:10]:
                lines.append(f"- `{f.get('status')}` {f.get('url')} ({str(f.get('error', ''))[:100]})")

        ext_errors = diag.get("extraction_errors") or {}
        if ext_errors:
            lines.extend(["", "### Article Extraction Errors", ""])
            for host, count in sorted(ext_errors.items(), key=lambda kv: (-kv[1], kv[0]))[:10]:
                lines.append(f"- `{host}`: {count}")

    if briefing and briefing.get("research_log"):
        deep = [r["result"] for r in briefing["research_log"] if r.get("section") == "Today's Deep Dive" and r.get("result")]
        if deep:
            lines.extend(["", f"**Deep Dive source:** {deep[0]}"])

    if audio:
        lines.extend([
            "",
            "### Audio",
            "",
            f"- **Duration:** {audio.get('duration_seconds', 0):.1f}s ({audio.get('chunks', 0)} chunks)",
            f"- **File size:** {audio.get('size_bytes', 0):,} bytes",
            f"- **Render time:** {audio.get('render_seconds', 0):.1f}s",
        ])

    return "\n".join(lines) + "\n"


def main():
    summary = build_summary()
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary, end="")


if __name__ == "__main__":
    main()
