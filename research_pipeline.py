"""Collect bounded, dated evidence; never publish full third-party articles."""
import concurrent.futures as cf
import datetime as dt
import email.utils
import hashlib
import json
from itertools import zip_longest
import logging
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, urljoin

LOG = logging.getLogger(__name__)
FEEDS = {
    "World Affairs & Geopolitics": [
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://feeds.npr.org/1004/rss.xml",
        "https://news.un.org/feed/subscribe/en/news/all/rss.xml",
        "https://rss.dw.com/rdf/rss-en-world",
        "https://www.aljazeera.com/xml/rss/all.xml",
        "https://www.cbsnews.com/latest/rss/world",
        "https://rss.csmonitor.com/feeds/world",
        "https://abcnews.go.com/abcnews/internationalheadlines",
        "https://www.independent.co.uk/news/world/rss"
    ],
    "Government, Law & Public Policy": [
        "https://feeds.npr.org/1014/rss.xml",
        "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml",
        "https://stateline.org/feed/",
        "https://www.justice.gov/news/rss?type=press_release",
        "https://www.propublica.org/feeds/propublica/main",
        "https://www.scotusblog.com/feed/",
        "https://www.cbsnews.com/latest/rss/politics",
        "https://rollcall.com/feed/",
        "https://www.courthousenews.com/feed/",
        "https://rss.csmonitor.com/feeds/usa"
    ],
    "Health, Medicine & Longevity": [
        "https://feeds.npr.org/1128/rss.xml",
        "https://www.sciencedaily.com/rss/health_medicine.xml",
        "https://feeds.bbci.co.uk/news/health/rss.xml",
        "https://kffhealthnews.org/feed/",
        "https://tools.cdc.gov/api/v2/resources/media/342778.rss?max=20",
        "https://www.statnews.com/feed/",
        "https://www.medpagetoday.com/rss/headlines.xml"
    ],
    "Science, Energy & Engineering": [
        "https://www.nasa.gov/rss/dyn/breaking_news.rss",
        "https://www.sciencedaily.com/rss/matter_energy.xml",
        "https://spectrum.ieee.org/feeds/feed.rss",
        "https://www.carbonbrief.org/feed/",
        "https://www.energy.gov/rss/listings.xml",
        "https://www.canarymedia.com/feed",
        "https://www.sciencealert.com/feed",
        "https://www.sciencenews.org/feed",
        "https://news.mit.edu/rss/feed",
        "https://insideclimatenews.org/feed/",
        "https://feeds.arstechnica.com/arstechnica/science"
    ],
    "Today's Deep Dive": [
        "https://www.sciencedaily.com/rss/all.xml",
        "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "https://www.icij.org/feed/",
        "https://www.quantamagazine.org/feed/",
        "https://www.themarshallproject.org/rss/recent.rss",
        "https://nautil.us/feed/",
        "https://grist.org/feed/",
        "https://www.smithsonianmag.com/rss/latest_articles/",
        "https://theconversation.com/us/articles.atom",
        "https://e360.yale.edu/feed.xml",
        "https://news.mongabay.com/feed/"
    ]
}
FALLBACK = {k:k.replace(" ","+") for k in FEEDS}
HEADERS = {"User-Agent":"Mozilla/5.0 (compatible; BeyondTheHeadlines/2.0)"}
ALLOWED_DOMAINS = (
    "abcnews.com", "abcnews.go.com", "aljazeera.com", "arstechnica.com", "bbc.co.uk", "bbc.com", "bbci.co.uk",
    "canarymedia.com", "carbonbrief.org", "cbsnews.com", "cdc.gov", "courthousenews.com", "csmonitor.com",
    "dw.com", "e360.yale.edu", "eia.gov", "energy.gov", "grist.org", "icij.org", "independent.co.uk",
    "insideclimatenews.org", "justice.gov", "kffhealthnews.org", "medpagetoday.com",
    "mongabay.com", "nasa.gov", "nautil.us", "news.google.com", "news.mit.edu", "npr.org",
    "propublica.org", "quantamagazine.org", "rollcall.com", "sciencealert.com",
    "sciencedaily.com", "sciencenews.org", "scotusblog.com", "smithsonianmag.com",
    "spectrum.ieee.org", "stateline.org", "statnews.com", "supremecourt.gov",
    "theconversation.com", "thehill.com", "themarshallproject.org", "un.org",
)
# Articles with at least this much readable text are preferred over headline-only items.
READABLE_WORDS = 120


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
            # FDA recall feeds still syndicate HTTP links to their HTTPS site.
            if link.startswith("http://www.fda.gov/"):
                link = "https://" + link[len("http://"):]
            embedded = max((plain(c.get("value", "")) for c in e.get("content", [])
                            if c.get("type", "text/html") in ("text/html", "text/plain", "application/xhtml+xml")),
                           key=len, default="")
            articles.append({"category":category,"title":title,"url":link,
             "published":date.isoformat(),"age_hours":round(age,2),
             "publisher":e.get("source",{}).get("title") or urlsplit(link).hostname,
             "feed_text":embedded[:5000], "summary":plain(e.get("summary"))[:1000]})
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
    embedded = a.pop("feed_text", "")
    if len(embedded.split()) >= 100:
        a.update(body=embedded, extraction="publisher_feed_text")
        return a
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


def publisher(article):
    host = (urlsplit(article["url"]).hostname or "").removeprefix("www.")
    if host == "news.google.com":
        return article["publisher"].casefold()
    if host in ("bbc.com", "bbc.co.uk"):
        return "bbc"
    for domain in ALLOWED_DOMAINS:
        if host == domain or host.endswith("." + domain):
            return domain
    return host


def diverse(ranked, limit):
    """Choose across publishers before taking more from the same newsroom."""
    buckets = {}
    for article in ranked:
        buckets.setdefault(publisher(article), []).append(article)
    selected = []
    for group in zip_longest(*buckets.values()):
        for article in group:
            if article is not None and not any(
                similarity(article["title"], prior["title"]) >= .70 for prior in selected
            ):
                selected.append(article)
                if len(selected) == limit:
                    return selected
    return selected


def prefer_readable(rows, limit):
    """Keep ranked order, but use articles with readable text before headline-only items."""
    readable = [a for a in rows if len(a.get("body", "").split()) >= READABLE_WORDS]
    thin = [a for a in rows if len(a.get("body", "").split()) < READABLE_WORDS]
    return (readable + thin)[:limit]


def deep_candidates(articles, prior, pool, cache):
    """Compare potential leads from each desk against the full direct-feed pool."""
    deep = "Today's Deep Dive"
    desks = {}
    index = {}
    for desk, items in articles.items():
        direct = [a for a in items if urlsplit(a["url"]).hostname != "news.google.com"]
        desks[desk] = diverse(rank(direct, prior), 10)
        for item in direct:
            index.setdefault(item["url"], item)
    corpus = [(a, terms(a["title"])) for a in index.values()]
    pairs_by_desk = {}
    for desk, leads in desks.items():
        pairs = []
        for lead in leads:
            words = terms(lead["title"])
            matches = []
            for other, other_words in corpus:
                if publisher(lead) == publisher(other):
                    continue
                overlap = len(words & other_words)
                score = overlap / max(1, len(words | other_words))
                if overlap >= 3 and score >= .19:
                    matches.append((score, other))
            if matches:
                matches.sort(key=lambda pair: pair[0], reverse=True)
                pairs.append((matches[0][0], lead, [a for _, a in matches[:6]]))
        pairs_by_desk[desk] = sorted(pairs, key=lambda pair: pair[0], reverse=True)
    groups = []
    for tier in zip_longest(*pairs_by_desk.values()):
        for candidate in sorted((c for c in tier if c), key=lambda c: c[0], reverse=True):
            _, lead, others = candidate
            if any(similarity(lead["title"], g[0]["title"]) >= .40 for g in groups):
                continue
            bundle = [lead, *others]
            missing = {a["url"]: a for a in bundle if a["url"] not in cache}
            cache.update((a["url"], a) for a in pool.map(extract, missing.values()))
            usable = []
            seen_publishers = set()
            for article in bundle:
                extracted = cache[article["url"]]
                body = extracted["body"]
                if len(body.split()) < 80 or publisher(article) in seen_publishers:
                    continue
                # A verbatim syndication or press-release copy adds no new evidence.
                if any(similarity(body[:1200], a["body"][:1200]) > .70 for a in usable):
                    continue
                seen_publishers.add(publisher(article))
                usable.append(extracted)
            used_urls = {item["url"] for group in groups for item in group}
            if any(item["url"] in used_urls for item in usable):
                continue
            if len(usable) >= 2 and usable[0]["url"] == lead["url"]:
                groups.append([{**a, "category": deep, "deep_topic": len(groups)} for a in usable])
            if len(groups) == 3:
                return [a for group in groups for a in group]
    if not groups:
        raise RuntimeError("No Deep Dive topic with readable reporting from two publishers")
    return [a for group in groups for a in group]


def collect(excluded_sources=()):
    now=dt.datetime.now(dt.timezone.utc)
    prior=previous_titles()
    articles={k:[] for k in FEEDS}
    reports=[]
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        tasks=[pool.submit(read_feed,k,u,now) for k,urls in FEEDS.items() for u in urls]
        for task in cf.as_completed(tasks):
            items,report=task.result()
            articles[report["category"]].extend(item for item in items if source_key(item["url"]) not in excluded_sources)
            reports.append(report)
        for k in FEEDS:
            if k=="Today's Deep Dive": continue
            if sum(a["age_hours"]<=24 for a in articles[k])<6 or len({a["publisher"] for a in articles[k]})<3:
                url=f"https://news.google.com/rss/search?q={FALLBACK[k].replace(chr(38), chr(37)+chr(50)+chr(54))}+when:3d&hl=en-US&gl=US&ceid=US:en"
                items,report=read_feed(k,url,now)
                articles[k].extend(item for item in items if source_key(item["url"]) not in excluded_sources)
                reports.append(report)
        shortlist = []
        for desk, items in articles.items():
            if desk != "Today's Deep Dive":
                shortlist.extend(diverse(rank(items, prior), 24))
        unique = {a["url"]: a for a in shortlist}
        cache = {a["url"]: a for a in pool.map(extract, unique.values())}
        selected = []
        for desk in articles:
            if desk != "Today's Deep Dive":
                rows = [{**cache[a["url"]], "category": a["category"]} for a in shortlist if a["category"] == desk]
                selected.extend(prefer_readable(rows, 14))
        selected.extend(deep_candidates(articles, prior, pool, cache))
        LOG.info("Article extraction complete: %d of %d with text",sum(bool(a.get("body")) for a in selected),len(selected))
    for i,a in enumerate(selected,1):
        a["id"]=f"S{i:03d}"
    return selected,reports


def manifest(articles,reports,used):
    keys=("id","category","title","url","publisher","published","age_hours","previously_covered","corroborating_publishers","extraction","extraction_error")
    return {"collected_at":dt.datetime.now(dt.timezone.utc).isoformat(),"feeds":reports,
      "sources":[{**{k:a[k] for k in keys if k in a},"used":a["id"] in used,
       "evidence_sha256":hashlib.sha256((a["title"]+" "+a["summary"]+" "+a["body"]).encode()).hexdigest()} for a in articles]}
