"""Isolated smoke test; no news APIs or live feed changes."""
import subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
from kokoro import KPipeline
from speech_prep import prepare_speech

TEXT = ("At 7 p.m. Central, Travis Kelce and Tyler Shough play football. "
        "The Los Angeles Rams face the 9-3 Chiefs. Notre Dame football has a strong resume. "
        "The pitcher finished with a 2.35 ERA. The Equal Rights Amendment, or ERA, was debated. "
        "Notre Dame cathedral reopened in Paris. A 401(k), $2.4 billion, 32°F, World War II, and December 6. An AI tool can summarize this report.")
spoken = prepare_speech(TEXT)
print(spoken, flush=True)
pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M", device="cpu")
chunks = []
for result in pipeline(spoken, voice="am_liam", speed=1.0):
    if result.audio is not None:
        a = result.audio.detach().cpu().numpy()
        if not a.size or not np.isfinite(a).all(): raise ValueError("invalid samples")
        chunks.append(a)
if not chunks: raise RuntimeError("no samples")
sf.write("speech-sample.wav", np.concatenate(chunks), 24000)
subprocess.run(["ffmpeg","-v","error","-y","-i","speech-sample.wav","-b:a","96k","speech-sample.mp3"],check=True)
subprocess.run(["ffmpeg","-v","error","-xerror","-i","speech-sample.mp3","-f","null","-"],check=True)
assert Path("speech-sample.mp3").stat().st_size > 10000
