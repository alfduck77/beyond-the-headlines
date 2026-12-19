from pathlib import Path
import subprocess
import tempfile
import time
import soundfile as sf
from kokoro import KPipeline
from editorial import episode_word_bounds
from presentation import spoken_script
from speech_prep import prepare_speech

import json
import re
import os
job = json.loads(Path("briefing.json").read_text(encoding="utf-8"))
date = job["date"]
from datetime import date as Date
if Date.fromisoformat(date).isoformat() != date:
    raise ValueError("Invalid episode date")
text = job["narration"].strip()
words = len(text.split())
minimum_words, maximum_words = episode_word_bounds(job)
if not minimum_words <= words <= maximum_words:
    raise ValueError(f"Narration word count {words} outside {minimum_words} to {maximum_words}")
if not text:
    raise ValueError("Empty narration script")
text = spoken_script(job)
words = len(text.split())
text = prepare_speech(text)
start = time.monotonic()
output = Path(f"site/episodes/{date}.mp3")
output.parent.mkdir(parents=True, exist_ok=True)
pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M", device="cpu")
threads = os.environ.get("BTH_TORCH_THREADS")
if threads and threads.isdigit() and int(threads) > 0:
    import torch
    torch.set_num_threads(int(threads))
    print(f"Using {torch.get_num_threads()} torch CPU threads", flush=True)
with tempfile.TemporaryDirectory() as directory:
    wav = Path(directory) / "speech.wav"
    chunks = 0
    generated_seconds = 0.0
    with sf.SoundFile(wav, mode="w", samplerate=24000, channels=1, subtype="PCM_16") as target:
        for result in pipeline(text, voice="am_liam", speed=1.0, split_pattern=r"\n+"):
            audio = result.audio
            if audio is None:
                continue
            samples = audio.detach().cpu().numpy() if hasattr(audio, "detach") else audio
            target.write(samples)
            chunks += 1
            generated_seconds += len(samples) / 24000.0
            if chunks == 1 or chunks % 5 == 0:
                elapsed = time.monotonic() - start
                print(
                    f"Audio progress: chunk {chunks}, {generated_seconds:.1f}s audio in {elapsed:.1f}s",
                    flush=True,
                )
    if not chunks:
        raise RuntimeError("No speech generated")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-ac", "1", "-b:a", "96k", str(output)], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-i", str(output), "-f", "null", "-"], check=True)
duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(output)]))
if not words / 250 * 60 <= duration <= words / 90 * 60:
    raise RuntimeError(f"Unexpected test audio duration: {duration}")
render_seconds = time.monotonic() - start
size_bytes = output.stat().st_size
Path("audio-stats.json").write_text(
    json.dumps({
        "date": date,
        "chunks": chunks,
        "duration_seconds": round(duration, 1),
        "size_bytes": size_bytes,
        "render_seconds": round(render_seconds, 1),
        "words": words,
    }, indent=2),
    encoding="utf-8",
)
print(f"Generated {chunks} chunks, {duration:.1f} seconds, {size_bytes} bytes in {render_seconds:.1f} seconds", flush=True)
