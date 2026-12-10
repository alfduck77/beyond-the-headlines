from pathlib import Path
from datetime import datetime, timezone, date
from email.utils import format_datetime
import xml.etree.ElementTree as ET
import json
import os
import subprocess
from html import escape
from urllib.parse import urlsplit

PUBLISHERS = {
    "bbc.co.uk": "BBC", "bbc.com": "BBC", "cbsnews.com": "CBS News", "cnbc.com": "CNBC",
    "npr.org": "NPR", "apnews.com": "AP", "reuters.com": "Reuters", "abcnews.go.com": "ABC News",
    "nbcnews.com": "NBC News", "theguardian.com": "The Guardian", "aljazeera.com": "Al Jazeera",
    "statnews.com": "STAT", "nih.gov": "NIH", "cdc.gov": "CDC", "nasa.gov": "NASA",
    "sciencedaily.com": "ScienceDaily", "nature.com": "Nature", "pbs.org": "PBS",
    "federalreserve.gov": "Federal Reserve", "sec.gov": "SEC", "politico.com": "Politico",
}

def publisher(url):
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    for domain, name in PUBLISHERS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host or "Source"

def show_notes(job, written_url):
    """Episode notes in the GeminiPod style: what's covered, then every source, linked."""
    sections, seen = {}, set()
    for row in job.get("research_log") or []:
        url, title = row.get("url", ""), (row.get("result") or "").strip()
        if not url.startswith("https://") or not title or url in seen:
            continue
        seen.add(url)
        sections.setdefault(row.get("section") or "Other", []).append((url, title))
    if not sections:
        return "Daily news and deep dive. Written edition and sources available on the episode page."
    news = [s for s in sections if s != "Today's Deep Dive"]
    parts = []
    short = {"World Affairs & Geopolitics": "world affairs", "Government, Law & Public Policy": "government and policy",
             "Health, Medicine & Longevity": "health", "Science, Energy & Engineering": "science and energy"}
    names = [short.get(s, s) for s in news]
    joined = ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1] if names else ""
    lead = "Today's briefing covers " + joined if names else "Today's briefing"
    if "Today's Deep Dive" in sections:
        lead += ", plus a deep dive: " + sections["Today's Deep Dive"][0][1]
    parts.append(f"<p>{escape(lead)}.</p>")
    for section, rows in sections.items():
        items = "".join(f'<li><a href="{escape(u, quote=True)}">{escape(publisher(u))}: {escape(t)}</a></li>' for u, t in rows)
        parts.append(f"<p><b>{escape(section)}</b></p><ul>{items}</ul>")
    parts.append(f'<p><a href="{escape(written_url, quote=True)}">Written edition</a></p>')
    return "".join(parts)

base = os.environ["PODCAST_BASE_URL"].rstrip("/")
site = Path("site")
site.mkdir(exist_ok=True)
job = json.loads(Path("briefing.json").read_text(encoding="utf-8"))
day = date.fromisoformat(job["date"])
audio = site / "episodes" / f"{day}.mp3"
duration = round(float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(audio)])))
itunes = "http://www.itunes.com/dtds/podcast-1.0.dtd"
atom = "http://www.w3.org/2005/Atom"
ET.register_namespace("itunes", itunes)
ET.register_namespace("atom", atom)
rss = ET.Element("rss", version="2.0")
channel = ET.SubElement(rss,"channel")
def add(parent, tag, value):
    ET.SubElement(parent,tag).text = value
add(channel,"title","Beyond the Headlines")
add(channel,"link",base+"/")
add(channel,"description","Daily world affairs, public policy, health, science and an in-depth exploration.")
add(channel,"language","en-us")
add(channel,f"{{{itunes}}}author","ChatGPT")
add(channel,f"{{{itunes}}}explicit","false")
ET.SubElement(channel,f"{{{atom}}}link",href=base+"/feed.xml",rel="self",type="application/rss+xml")
meta_path = site / "history.json"
history = json.loads(meta_path.read_text()) if meta_path.exists() else {}
test = job.get("technical_test") is True
if not test:
    for key in list(history):
        if history[key].get("technical_test"):
            del history[key]
            if key != str(day):
                for ext in ("mp3", "md"):
                    (site / "episodes" / f"{key}.{ext}").unlink(missing_ok=True)
history[str(day)] = {"title": ("Beyond the Headlines: Technical Test" if test else f"Beyond the Headlines | {day.strftime('%B %d, %Y')}"), "description": ("One-time audio and RSS technical test; not a news edition." if test else show_notes(job, base+f"/episodes/{day}.md")), "published":format_datetime(datetime.now(timezone.utc),usegmt=True),"duration":duration,"length":audio.stat().st_size,"technical_test":test}
if job.get("editorial_topics"):
    history[str(day)]["editorial_topics"] = [
        {key: topic[key] for key in ("section", "topic", "sources", "event") if key in topic}
        for topic in job["editorial_topics"]
    ]
written = site / "episodes" / f"{day}.md"
written.write_text(job["written"],encoding="utf-8")
keep = sorted(history,reverse=True)[:8]
for old in list(history):
    if old not in keep:
        for ext in ("mp3","md"):
            (site/"episodes"/f"{old}.{ext}").unlink(missing_ok=True)
        del history[old]
for key in keep:
    entry = history[key]
    file = site/"episodes"/f"{key}.mp3"
    if not file.is_file() or file.stat().st_size != entry["length"]:
        raise RuntimeError(f"Missing or invalid retained audio: {key}")
    item = ET.SubElement(channel,"item")
    add(item,"title",entry["title"])
    add(item,"description",entry["description"])
    add(item,"link",base+f"/episodes/{key}.md")
    add(item,"pubDate",entry["published"])
    ET.SubElement(item,"guid",isPermaLink="false").text=f"beyond-the-headlines-{key}"
    ET.SubElement(item,"enclosure",url=base+f"/episodes/{key}.mp3",length=str(entry["length"]),type="audio/mpeg")
    add(item,f"{{{itunes}}}duration",str(entry["duration"]))
ET.indent(rss)
ET.ElementTree(rss).write(site/"feed.xml",encoding="utf-8",xml_declaration=True)
ET.parse(site/"feed.xml")
meta_path.write_text(json.dumps(history,indent=2),encoding="utf-8")
links ="".join(f'<li>{escape(history[k]["title"])}: <a href="episodes/{k}.mp3">Audio</a> | <a href="episodes/{k}.md">Written edition</a></li>' for k in keep)
(site/"index.html").write_text('<!doctype html><html lang="en"><meta charset="utf-8"><title>Beyond the Headlines</title><h1>Beyond the Headlines</h1><p><a href="feed.xml">Podcast RSS feed</a></p><ul>'+links+'</ul></html>',encoding="utf-8")
(site/".nojekyll").touch()
print(f"RSS validated; retained {len(keep)} episodes")
