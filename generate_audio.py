from pathlib import Path
import subprocess
import tempfile
import time
import soundfile as sf
from kokoro import KPipeline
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
test = job.get("technical_test") is True and date == "2026-12-01"
minimum_words, maximum_words = (60, 250) if test else (2500, 3000)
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
with tempfile.TemporaryDirectory() as directory:
    wav = Path(directory) / "speech.wav"
    chunks = 0
    with sf.SoundFile(wav, mode="w", samplerate=24000, channels=1, subtype="PCM_16") as target:
        for result in pipeline(text, voice="am_liam", speed=1.0, split_pattern=r"\n+"):
            audio = result.audio
            if audio is None:
                continue
            target.write(audio.detach().cpu().numpy() if hasattr(audio, "detach") else audio)
            chunks += 1
    if not chunks:
        raise RuntimeError("No speech generated")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-ac", "1", "-b:a", "96k", str(output)], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-i", str(output), "-f", "null", "-"], check=True)
duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(output)]))
if not words / 250 * 60 <= duration <= words / 90 * 60:
    raise RuntimeError(f"Unexpected test audio duration: {duration}")
print(f"Generated {chunks} chunks, {duration:.1f} seconds, {output.stat().st_size} bytes in {time.monotonic()-start:.1f} seconds")
