"""Shared speech snapshot v0.1.1; derived from GeminiPod speech release 2026-12-06.
General-news guards preserve non-sports meanings. Apply once, only to narration.
"""
import datetime as dt
import json
import re
from pathlib import Path

OVERRIDES = Path(__file__).with_name("pronunciation_overrides.json")

ORDINALS=("","first","second","third","fourth","fifth","sixth","seventh","eighth","ninth","tenth",
          "eleventh","twelfth","thirteenth","fourteenth","fifteenth","sixteenth","seventeenth",
          "eighteenth","nineteenth","twentieth","twenty-first","twenty-second","twenty-third",
          "twenty-fourth","twenty-fifth","twenty-sixth","twenty-seventh","twenty-eighth",
          "twenty-ninth","thirtieth","thirty-first")
MONTH_NAMES="January February March April May June July August September October November December".split()
ROMAN_VALUES={"I":1,"V":5,"X":10,"L":50,"C":100,"D":500,"M":1000}
ROMAN_VALID=re.compile(r"M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})$")
TEAM_NAMES=("Cardinals Falcons Ravens Bills Panthers Bears Bengals Browns Cowboys Broncos Lions "
            "Packers Texans Colts Jaguars Chiefs Raiders Chargers Rams Dolphins Vikings Patriots Saints "
            "Giants Jets Eagles Steelers Seahawks Buccaneers Titans Commanders Royals Yankees Mets Dodgers "
            "Cubs Brewers Guardians Tigers Twins Orioles Astros Rangers Mariners Athletics Angels Phillies "
            "Braves Marlins Nationals Pirates Reds Rockies Padres Diamondbacks 49ers").split()+["Red Sox","White Sox","Blue Jays"]
TEAM_PATTERN="|".join(re.escape(n) for n in sorted(TEAM_NAMES,key=len,reverse=True))

def roman_value(value):
    if not value or not ROMAN_VALID.fullmatch(value):
        return None
    return sum(-ROMAN_VALUES[c] if i+1<len(value) and ROMAN_VALUES[c]<ROMAN_VALUES[value[i+1]]
               else ROMAN_VALUES[c] for i,c in enumerate(value))

# Match meridiems only after a plausible clock time. Ordinary AM/PM acronyms
# and durations such as 11:55 remaining must not be altered.
MERIDIEM=re.compile(r"(?<![\w:])((?:1[0-2]|0?[1-9])(?::[0-5]\d)?)[ \t]*([ap])\.?[ \t]*m(\.)?(?!\w)",re.I)
# These are common sentence continuations, not new sentences, after a time.
TIME_CONTINUATION=re.compile(r"(?:Eastern|Central|Mountain|Pacific|Atlantic|Alaska|Hawaii|ET|CT|MT|PT|EST|CST|MST|PST|EDT|CDT|MDT|PDT|UTC|GMT|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|January|February|March|April|May|June|July|August|September|October|November|December)\b")

def normalize_meridiem(text):
    def replace_time(m):
        following=text[m.end():]
        suffix=""
        if m[3]:
            # Keep a genuine sentence-ending period, but not abbreviation
            # punctuation before a time zone, date, or mid-sentence clause.
            tail=following.lstrip(" \t")
            if not tail or tail.startswith("\n"):
                suffix="."
            elif re.match(r"[A-Z]",tail) and not TIME_CONTINUATION.match(tail):
                suffix="."
            elif tail.startswith(("\"", "”", "'", "’")) and (len(tail)==1 or tail[1:2] in (" ","\n")):
                suffix="."
        return m[1]+" "+m[2].upper()+" M"+suffix
    return MERIDIEM.sub(replace_time,text)

def spoken_notation(text):
    text=normalize_meridiem(text)
    # Only expand a clock with explicit duration context, not a time of day.
    def clock(m):
        minutes,seconds=int(m[1]),int(m[2])
        parts=[]
        if minutes:
            parts.append(f"{minutes} minute"+("s" if minutes!=1 else ""))
        if seconds or not minutes:
            parts.append(f"{seconds} second"+("s" if seconds!=1 else ""))
        return " and ".join(parts)
    text=re.sub(r"(?<![\d:])(\d{1,3}):([0-5]\d)(?=\s+(?:remaining|left|to go|on the (?:game|shot) clock)\b)",clock,text,flags=re.I)
    text=re.sub(r"\b401\s*\(\s*k\s*\)(?=s\b|\W|$)", "four-oh-one K",text,flags=re.I)
    # Records before team names, not scores before 'victory' or 'loss'.
    text=re.sub(r"\b(\d{1,3})[-–](\d{1,3})(?:[-–](\d{1,3}))?(?=\s+(?:"+TEAM_PATTERN+r")\b)",
                lambda m:m[1]+" and "+m[2]+(" and "+m[3] if m[3] else ""),text)
    months="|".join(MONTH_NAMES+[m[:3]+r"\." for m in MONTH_NAMES if m!="May"])
    def month_date(m):
        day=int(m[2])
        month=m[1].rstrip(".")
        if len(month)==3 and month.lower()!="may":
            month=next((n for n in MONTH_NAMES if n.lower().startswith(month.lower())),month)
        return month+" "+ORDINALS[day] if 1<=day<=31 else m[0]
    text=re.sub(r"\b("+months+r")\s+([0-9]{1,2})(?:st|nd|rd|th)?(?![\w\d])",month_date,text,flags=re.I)
    # Recognized titles use cardinal numbers; personal suffixes use ordinals.
    def numeral(m):
        value=roman_value(m[2])
        return m[1]+str(value) if value is not None else m[0]
    text=re.sub(r"\b((?:Super Bowl|World War|Division|Title|Chapter|Article|Section|Act|Part|Phase|Type|Level|Volume|Book|Class|Category)\s+)([IVXLCDM]+)\b",numeral,text)
    def name_suffix(m):
        value=roman_value(m[2])
        if value is None or not 1<=value<=31:
            return m[0]
        return m[1]+"the "+ORDINALS[value]
    text=re.sub(r"\b((?:(?:King|Queen|Pope|Prince|Emperor)\s+[A-Z][a-z]+|[A-Z][a-z]+\s+[A-Z][a-z]+)\s+)([IVX]{1,6})\b",name_suffix,text)
    # Noun contexts only. Do not override 'play will resume'.
    text=re.sub(r"\b((?:a|an|the|his|her|their|its|our|your|my|strong|impressive|weak|tournament|playoff)\s+)resume\b",
                lambda m:m[1]+"résumé",text,flags=re.I)
    return text

def _prepare_speech(text, overrides):
    text = spoken_notation(text)
    text = re.sub(r"(?<=\d)\s*°\s*F\b", " degrees Fahrenheit", text, flags=re.I)
    text = re.sub(r"(?<=\d)\s*mph\b", " miles per hour", text, flags=re.I)
    text = re.sub(r"(?<=\d)\s*%", " percent", text)
    # Both the baseball statistic and Equal Rights Amendment are initialisms.
    text = re.sub(r"\bERA\b", "E R A", text)
    text = re.sub(r"\b(NFL|MLB|GDP|CPI|CEO|FBI|SEC|AI|UAW)\b", lambda m: " ".join(m[0]), text)
    text = re.sub(r"(?<![\w$])\$(\d[\d,.]*)\s*(billion|million|trillion|[BMT]\b)", lambda m: m[1]+" "+{"b":"billion","m":"million","t":"trillion"}.get(m[2].lower(),m[2].lower())+" dollars", text, flags=re.I)
    text = re.sub(r"(?<![\w$])\$(\d[\d,]*(?:\.\d+)?)", r"\1 dollars", text)
    text = re.sub(r"\b(\d+)-(\d+)(?:-(\d+))?(\s+(?:overall\s+)?record\b)", lambda m: "record of "+m[1]+" wins and "+m[2]+" losses"+(" and "+m[3]+" ties" if m[3] else ""), text, flags=re.I)
    def spoken_date(m):
        try:
            d=dt.date.fromisoformat(m[0])
        except ValueError:
            return m[0]
        return f"{d:%B} {ORDINALS[d.day]}, {d.year}"
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", spoken_date, text)
    # Apply once, with word boundaries and longest matching name first.
    names = sorted(overrides, key=len, reverse=True)
    if names:
        pattern = r"(?<!\w)(?:" + "|".join(re.escape(n) for n in names) + r")(?!\w)"
        lookup = {k.casefold():v for k,v in overrides.items()}
        def override(m):
            key = m[0].casefold()
            if key == "notre dame":
                # Inspect only this occurrence's sentence, not its entire paragraph.
                # A nearby explicit cathedral/Paris cue wins over sports elsewhere.
                start = max((x.end() for x in re.finditer(r"[.!?]\s+", text[:m.start()])), default=0)
                end_match = re.search(r"[.!?](?=\s|$)", text[m.end():])
                end = m.end() + end_match.start() if end_match else len(text)
                context = text[start:end]
                if re.search(r"\b(?:cathedral|Paris|basilica)\b", context, re.I):
                    return m[0]
                if not re.search(r"\b(?:football|university|college|Fighting Irish|basketball|playoff|NCAA|campus|South Bend)\b", context, re.I):
                    return m[0]
            return "["+m[0]+"](/"+lookup[key]["phonemes"]+"/)"
        text = re.sub(pattern, override, text, flags=re.I)
    return text


def prepare_speech(text, overrides=None):
    """Normalize only spoken text, with context scoped to each paragraph/line."""
    if overrides is None:
        overrides = json.loads(OVERRIDES.read_text(encoding="utf-8"))
    return "\n".join(_prepare_speech(line, overrides) for line in text.split("\n"))
