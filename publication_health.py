"""Independently check dated BTH RSS and enclosure before recovery.

Exit 0: verified; 2: valid feed lacks date; 1: unavailable or inconsistent.
Never dispatch merely because a network request failed.
"""
import argparse
import sys
import time
from datetime import date
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

BASE = "https://alfduck77.github.io/beyond-the-headlines"
ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"

def feed_entry(xml, day):
    date.fromisoformat(day)
    root = ET.fromstring(xml)
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Not an RSS feed")
    matches = [i for i in root.findall("./channel/item") if i.findtext("guid") == f"beyond-the-headlines-{day}"]
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("Duplicate dated entry")
    item = matches[0]
    enc = item.find("enclosure")
    url = f"{BASE}/episodes/{day}.mp3"
    if enc is None or enc.get("url") != url or enc.get("type") != "audio/mpeg":
        raise ValueError("Invalid enclosure")
    size = int(enc.get("length", "0"))
    seconds = int(item.findtext(f"{{{ITUNES}}}duration", "0"))
    if size < 100000 or seconds < 120:
        raise ValueError("Unexpected audio size or duration")
    return url, size

def check(day):
    nonce = time.time_ns()
    headers = {"User-Agent": "BTH-watchdog/1.0", "Cache-Control": "no-cache"}
    with urlopen(Request(f"{BASE}/feed.xml?v={nonce}", headers=headers), timeout=20) as r:
        result = feed_entry(r.read(), day)
    if result is None:
        return 2
    url, size = result
    with urlopen(Request(f"{url}?v={nonce}", method="HEAD", headers=headers), timeout=20) as r:
        if int(r.headers.get("Content-Length", "0")) != size:
            raise ValueError("Public MP3 size differs from RSS")
    return 0

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    p.add_argument("--attempts", type=int, default=3)
    args = p.parse_args()
    results = []
    for i in range(args.attempts):
        try:
            status = check(args.date)
            print(f"Check {i+1}: {args.date}, status={status}", flush=True)
            if status == 0:
                return 0
        except Exception as e:
            status = 1
            print(f"Check {i+1}: {type(e).__name__}: {e}", flush=True)
        results.append(status)
        if i+1 < args.attempts:
            time.sleep(5)
    return 2 if results and all(s == 2 for s in results) else 1

if __name__ == "__main__":
    sys.exit(main())
