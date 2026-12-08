"""Collect bounded, dated evidence; never publish full third-party articles."""
import concurrent.futures as cf
import datetime as dt
import email.utils
import hashlib
import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, urljoin, quote_plus

LOG = logging.getLogger(__name__)
FEEDS = {
 "World Affairs & Geopolitics": ["https://feeds.bbci.co.uk/news/world/rss.xml","https://feeds.npr.org/1004/rss.xml","https://news.un.org/feed/subscribe/en/news/all/rss.xml"],
 "Government, Law & Public Policy": ["https://feeds.npr.org/1014/rss.xml","https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml"],
 "Health, Medicine & Longevity": ["https://feeds.npr.org/1128/rss.xml","https://www.sciencedaily.com/rss/health_medicine.xml","https://feeds.bbci.co.uk/news/health/rss.xml"],
 "Science, Energy & Engineering": ["https://www.nasa.gov/rss/dyn/breaking_news.rss","https://www.sciencedaily.com/rss/matter_energy.xml","https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"],
 "Today's Deep Dive": ["https://www.sciencedaily.com/rss/all.xml","https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"]
}
FALLBACK = {k:k.replace(" ","+") for k in FEEDS}
HEADERS = {"User-Agent":"Mozilla/5.0 (compatible; BeyondTheHeadlines/2.0)"}
ALLOWED_DOMAINS=("npr.org","bbc.co.uk","bbc.com","bbci.co.uk","justice.gov","supremecourt.gov","thehill.com","news.un.org","un.org","sciencedaily.com","nasa.gov","news.google.com")
def allowed_url(url):
    p=urlsplit(url)
    host=(p.hostname or "").lower()
    return p.scheme in ("http","https") and not p.username and not p.password and p.port in (None,80,443) and any(host==d or host.endswith("."+d) for d in ALLOWED_DOMAINS)
STOP = set("the a an and of in to for on with at by from as is are will says said new after over about".split())


def terms(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOP


def similarity(a,b):
    x,y = terms(a),terms(b)
    return len(x & y) / max(1,len(x | y))


def canonical(url):
    p = urlsplit(url)
    if p.scheme not in ("http","https") or not p.hostname:
        return ""
    tracking = {"fbclid", "gclid", "at_medium", "at_campaign", "at_link_id",
                "at_link_type", "at_ptr_name", "at_format", "at_bbc_team"}
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.startswith("utm_") and k not in tracking]
    return urlunsplit((p.scheme,p.netloc.lower(),p.path.rstrip("/"),urlencode(q),""))


def source_key(url):
    parsed = urlsplit(canonical(url))
    host = (parsed.hostname or "").removeprefix("www.")
    if host == "bbc.co.uk":
        host = "bbc.com"
    return (host, parsed.path, tuple(sorted(parse_qsl(parsed.query))))


def date_of(entry):
    for key in ("published_parsed","updated_parsed"):
        if entry.get(key):
            return dt.datetime(*entry[key][:6],tzinfo=dt.timezone.utc)
    for key in ("published","updated"):
        try:
            d = email.utils.parsedate_to_datetime(entry.get(key,""))
            return d.replace(tzinfo=d.tzinfo or dt.timezone.utc).astimezone(dt.timezone.utc)
        except (ValueError,TypeError,OverflowError):
            pass
    return None


def download(url):
    import requests
    for attempt in range(2):
        try:
            current=url
            for _ in range(4):
                if not allowed_url(current):
                    raise ValueError("URL or redirect is outside approved news domains")
                with requests.get(current,headers=HEADERS,timeout=(5,12),stream=True,allow_redirects=False) as r:
                    if r.is_redirect:
                        current=urljoin(current,r.headers["Location"])
                        continue
                    r.raise_for_status()
                    data=bytearray()
                    for chunk in r.iter_content(65536):
                        data.extend(chunk)
                        if len(data)>3_000_000:
                            raise ValueError("response over 3 MB")
                    return bytes(data)
            raise ValueError("Too many redirects")
        except (requests.RequestException,ValueError) as exc:
            LOG.warning("Fetch attempt %s %s: %s",attempt+1,url,exc)
            if attempt or isinstance(exc, ValueError) or getattr(getattr(exc,"response",None),"status_code",None) in (400,401,403,404,410):
                raise
            time.sleep(2)


def plain(html):
    from bs4 import BeautifulSoup
    return BeautifulSoup(html or "","html.parser").get_text(" ",strip=True)


def read_feed(category,url,now):
    import feedparser
    report={"category":category,"url":url,"status":"ok","entries":0,"eligible":0}
    articles=[]
    try:
        parsed=feedparser.parse(download(url))
        report["entries"]=len(parsed.entries)
        for e in parsed.entries[:20]:
            title,link,date=plain(e.get("title")),canonical(e.get("link","")),date_of(e)
            if not title or not link or not date:
                continue
            age=(now-date).total_seconds()/3600
            if not -2<=age<=72:
                continue
            articles.append({"category":category,"title":title,"url":link,
             "published":date.isoformat(),"age_hours":round(age,2),
             "publisher":e.get("source",{}).get("title") or urlsplit(link).hostname,
             "summary":plain(e.get("summary"))[:1000]})
        report["eligible"]=len(articles)
        if not articles:
            report["status"]="empty_or_stale"
    except Exception as exc:
        report.update(status="error",error=str(exc)[:500])
    LOG.info("Feed %s",report)
    return articles,report


def extract(article):
    from bs4 import BeautifulSoup
    a=dict(article)
    if any(x in a["url"] for x in ("news.google.com","wsj.com")):
        a.update(body="",extraction="summary_only")
        return a
    try:
        soup=BeautifulSoup(download(a["url"]),"html.parser")
        root=soup.find("article") or soup.find("main") or soup
        paras=[p.get_text(" ",strip=True) for p in root.find_all("p")]
        paras=[p for p in paras if len(p)>=60]
        title=terms(a["title"])
        idx=set(range(min(4,len(paras))))
        idx.update(sorted(range(len(paras)),key=lambda i:len(terms(paras[i]) & title),reverse=True)[:8])
        body=" ".join(paras[i] for i in sorted(idx))[:5000]
        a.update(body=body,extraction="extracted" if body else "empty_article")
    except Exception as exc:
        LOG.warning("Article extraction %s: %s",a["url"],exc)
        a.update(body="",extraction="error",extraction_error=str(exc)[:300])
    return a


def previous_titles(directory=Path("site/records")):
    titles=[]
    for path in sorted(directory.glob("*-sources.json"),reverse=True)[:7]:
        try:
            titles.extend(a["title"] for a in json.loads(path.read_text()).get("sources",[]) if a.get("used"))
        except (OSError,ValueError,KeyError,TypeError):
            LOG.warning("Cannot read prior source manifest %s",path)
    return titles


def rank(articles,prior):
    unique=[]
    for a in sorted(articles,key=lambda x:x["age_hours"]):
        if any(a["url"]==b["url"] or (a["publisher"]==b["publisher"] and similarity(a["title"],b["title"])>=.85) for b in unique):
            continue
        a=dict(a)
        a["previously_covered"]=any(similarity(a["title"],t)>=.62 for t in prior)
        a["corroborating_publishers"]=sorted({b["publisher"] for b in articles if b["publisher"]!=a["publisher"] and similarity(a["title"],b["title"])>=.50})
        a["priority"]=(5 if a["age_hours"]<=24 else 0)+(2 if a["corroborating_publishers"] else 0)+(2 if any(k in a["url"] for k in ("federalreserve.gov","sec.gov")) else 0)-(2 if a["previously_covered"] else 0)-a["age_hours"]/48
        unique.append(a)
    return sorted(unique,key=lambda a:a["priority"],reverse=True)


def collect(excluded_sources=()):
    now=dt.datetime.now(dt.timezone.utc)
    prior=previous_titles()
    articles={k:[] for k in FEEDS}
    reports=[]
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        tasks=[pool.submit(read_feed,k,u,now) for k,urls in FEEDS.items() for u in urls]
        for task in cf.as_completed(tasks):
            items,report=task.result()
            articles[report["category"]].extend(a for a in items if source_key(a["url"]) not in excluded_sources)
            reports.append(report)
        for k in FEEDS:
            if k=="Today's Deep Dive": continue
            if sum(a["age_hours"]<=24 for a in articles[k])<6 or len({a["publisher"] for a in articles[k]})<3:
                url=f"https://news.google.com/rss/search?q={FALLBACK[k].replace(chr(38), chr(37)+chr(50)+chr(54))}+when:3d&hl=en-US&gl=US&ceid=US:en"
                items,report=read_feed(k,url,now)
                articles[k].extend(a for a in items if source_key(a["url"]) not in excluded_sources)
                reports.append(report)
        selected=[]
        for k,items in articles.items():
            ranked=rank(items,prior)
            if k=="Today's Deep Dive" and ranked:
                candidates=list(pool.map(extract,ranked[:12]))
                anchors=sorted(candidates,key=lambda a:(bool(a["body"]),len(a["body"]),a["priority"]),reverse=True)
                groups=[]
                for anchor in anchors[:5]:
                    if not anchor["body"]: continue
                    if any(similarity(anchor["title"],g[0]["title"])>.45 for g in groups): continue
                    words=re.findall(r"[A-Za-z0-9]+",anchor["title"])
                    query=" ".join([w for w in words if w.lower() not in STOP][:6])
                    LOG.info("Deep Dive candidate: %s; query: %s",anchor["title"],query)
                    extra,report=read_feed(k,"https://news.google.com/rss/search?q="+quote_plus(query+" when:3d")+"&hl=en-US&gl=US&ceid=US:en",now)
                    reports.append(report)
                    related=[a for a in candidates+extra if source_key(a["url"]) != source_key(anchor["url"]) and source_key(a["url"]) not in excluded_sources and similarity(a["title"],anchor["title"]) >= .18]
                    group=[anchor]+rank(related,prior)[:9]
                    if len({a["publisher"] for a in group})>=2:
                        groups.append(group)
                    if len(groups)>=3: break
                groups.sort(key=lambda g:(sum(bool(a.get("body")) for a in g),len({a["publisher"] for a in g}),len(g)),reverse=True)
                for index,group in enumerate(groups):
                    for article in group:
                        selected.append({**article,"deep_topic":index})
                if not groups:
                    raise RuntimeError("No Deep Dive topic with multiple publishers")
                continue
            # Keep up to 10, with diversity rather than 10 copies of a story.
            keep=[]
            for a in ranked:
                if len(keep)>=10:
                    break
                if sum(similarity(a["title"],b["title"])>=.55 for b in keep)>=2:
                    continue
                keep.append(a)
            selected.extend(keep)
        LOG.info("Extracting %d selected articles",len(selected))
        selected=list(pool.map(lambda a:a if "body" in a else extract(a),selected))
        LOG.info("Article extraction complete: %d of %d with text",sum(bool(a.get("body")) for a in selected),len(selected))
    for i,a in enumerate(selected,1):
        a["id"]=f"S{i:03d}"
    return selected,reports


def manifest(articles,reports,used):
    keys=("id","category","title","url","publisher","published","age_hours","previously_covered","corroborating_publishers","extraction","extraction_error")
    return {"collected_at":dt.datetime.now(dt.timezone.utc).isoformat(),"feeds":reports,
      "sources":[{**{k:a[k] for k in keys if k in a},"used":a["id"] in used,
       "evidence_sha256":hashlib.sha256((a["title"]+" "+a["summary"]+" "+a["body"]).encode()).hexdigest()} for a in articles]}
