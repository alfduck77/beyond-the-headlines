import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path
from datetime import date
from urllib.parse import quote

base = "https://alfduck77.github.io/beyond-the-headlines"
site = Path("site")
(site/"episodes").mkdir(parents=True,exist_ok=True)
def get(url):
    request = urllib.request.Request(url,headers={"Cache-Control":"no-cache","User-Agent":"BriefingPublisher/1.0"})
    with urllib.request.urlopen(request,timeout=60) as response:
        return response.read()
try:
    history = json.loads(get(base+"/history.json"))
except urllib.error.HTTPError as e:
    if e.code != 404:
        raise
    # A completely new site has neither history nor RSS. Never discard existing history silently.
    try:
        get(base+"/feed.xml")
    except urllib.error.HTTPError as feed_error:
        if feed_error.code != 404:
            raise
        history = {}
        print("New podcast: no prior published episodes.")
    else:
        raise RuntimeError("History missing for existing podcast feed")
if not isinstance(history,dict) or len(history)>8:
    raise ValueError("Unexpected published history")
for key, entry in history.items():
    if date.fromisoformat(key).isoformat()!=key:
        raise ValueError("Invalid retained episode date")
    for ext in (("md",) if "--text-only" in sys.argv else ("mp3","md")):
        content=get(base+"/episodes/"+quote(key)+"."+ext)
        if ext=="mp3" and len(content)!=entry["length"]:
            raise ValueError("Retained episode length mismatch")
        (site/"episodes"/f"{key}.{ext}").write_bytes(content)
(site/"history.json").write_text(json.dumps(history),encoding="utf-8")
print(f"Restored {len(history)} prior episodes")
