"""Normalize numeric evidence using the GeminiPod briefing rules."""
from datetime import date
from decimal import Decimal
import re

REF = re.compile(r"\[(S\d{3})\]")
NUM = re.compile(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?")

def numbers(text):
    return {x.replace(",","") for x in NUM.findall(REF.sub("",text))}


# Normalize only deterministic representations. Do not infer new statistics
# or treat percentages, percentage points, currencies and counts as equivalent.
CARDINALS=dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),range(20)))
CARDINALS.update(dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(),range(20,100,10))))
SMALL = (r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
         r"(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
         + "|".join(sorted(CARDINALS, key=len, reverse=True)))
UNDER_THOUSAND = (r"(?:(?:one|two|three|four|five|six|seven|eight|nine) hundred"
                  rf"(?: (?:and )?(?:{SMALL}))?|(?:{SMALL}))")
SCALE_WORD = r"(?:thousand|million|billion|trillion)"
WORD = (rf"(?:(?:{UNDER_THOUSAND} {SCALE_WORD} )+(?:and )?)?"
        rf"{UNDER_THOUSAND}(?: {SCALE_WORD})?")
VALUE = rf"(?:[+-]?(?:\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.\d+)?|{WORD})"
MONTHS={name.lower():i for i,name in enumerate(("January","February","March","April","May","June","July","August","September","October","November","December"),1)}
MONTHS.update({k[:3]:v for k,v in list(MONTHS.items())})
MONTH=r"(?:"+"|".join(sorted(MONTHS,key=len,reverse=True))+r")\.?"
DATE_RE=re.compile(r"\b(?:(?P<iso_y>\d{4})-(?P<iso_m>\d{1,2})-(?P<iso_d>\d{1,2})|(?P<slash_m>\d{1,2})/(?P<slash_d>\d{1,2})(?:/(?P<slash_y>\d{4}))?|(?P<month>"+MONTH+r")\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<year>\d{4}))?)\b",re.I)
SCALE={"thousand":1000,"million":1000000,"billion":1000000000,"trillion":1000000000000}
NUMBER_RE=re.compile(r"(?<![\w.])(?P<currency>[$€£]|USD\s+|EUR\s+|GBP\s+)?\s*(?P<value>"+VALUE+r")(?:\s+(?P<scale>thousand|million|billion|trillion))?(?:\s*(?P<unit>percentage\s+points?|percent(?:age)?|%|U\.?S\.?\s+dollars?|dollars?|euros?|pounds?\s+sterling|USD|EUR|GBP))?(?!\w|[.,]\d)",re.I)


def decimal_value(value):
    if value[0].isalpha():
        total = group = 0
        for word in re.split(r"[- ]", value.lower()):
            if word == "hundred":
                group *= 100
            elif word in SCALE:
                total += group * SCALE[word]
                group = 0
            elif word != "and":
                group += CARDINALS[word]
        return Decimal(total + group)
    return Decimal(value.replace(",",""))


def decimal_text(n):
    return format(n.normalize(),"f") if n else "0"


def normalized_numbers(text,source=False):
    text=REF.sub("",text).replace("−","-")
    tokens=set()
    def date_token(m):
        g=m.groupdict()
        if g["iso_y"]:
            y,mo,d=int(g["iso_y"]),int(g["iso_m"]),int(g["iso_d"])
        elif g["slash_m"]:
            y,mo,d=int(g["slash_y"] or 0),int(g["slash_m"]),int(g["slash_d"])
        else:
            y,mo,d=int(g["year"] or 0),MONTHS[g["month"].lower().rstrip(".")],int(g["day"])
        try:
            date(y or 2000,mo,d)
        except ValueError:
            return m.group(0)
        tokens.add(f"date:{mo:02d}-{d:02d}")
        if y:
            tokens.add(f"date:{y:04d}-{mo:02d}-{d:02d}")
        return " "
    text=DATE_RE.sub(date_token,text)
    # Explicit fractions are equivalent to percentages, not percentage points.
    def fraction(m):
        tokens.add("pct:"+{"one-quarter":"25","one-half":"50","three-quarters":"75"}[m.group(0).lower().replace(" ","-")])
        return " "
    text=re.sub(r"\b(?:one[- ]quarter|one[- ]half|three[- ]quarters)\b",fraction,text,flags=re.I)
    consumed=[]
    for m in NUMBER_RE.finditer(text):
        consumed.append(m.span())
        g=m.groupdict()
        v=g["value"]
        scale=(g["scale"] or "").lower()
        unit=(g["unit"] or "").lower().replace(".","")
        currency=(g["currency"] or "").strip().upper()
        # Avoid treating ordinary conversational uses of "one" as a new claim.
        if v.lower()=="one" and not (scale or unit or currency) and not source:
            continue
        n=decimal_value(v)*SCALE.get(scale,1)
        cur={"$":"USD","€":"EUR","£":"GBP"}.get(currency,currency)
        unit_cur=("USD" if unit in ("usd","dollar","dollars","us dollar","us dollars")
                  else "EUR" if unit in ("eur","euro","euros")
                  else "GBP" if unit in ("gbp","pound sterling","pounds sterling") else "")
        if cur or unit_cur:
            kind="money:"+(cur or unit_cur)
            # A contradictory symbol and currency name must not match normal evidence.
            if cur and unit_cur and cur!=unit_cur:
                kind="conflicting_currency"
        elif unit.startswith("percentage point"):
            kind="pp"
        elif unit in ("percent","percentage","%"):
            kind="pct"
        else:
            kind="num"
        tokens.add(kind+":"+decimal_text(n))
    # Numbers in unusual forms (ordinals, compact units, version strings)
    # still need evidence. Do not silently ignore them.
    remainder=list(text)
    for a,b in consumed:
        remainder[a:b]=" "*(b-a)
    for v in numbers("".join(remainder)):
        tokens.add("literal:"+v)
    return tokens
