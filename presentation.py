"""Spoken presentation, separate from the validated editorial body."""
from datetime import date
import re

SECTIONS = ["World Affairs & Geopolitics", "Government, Law & Public Policy", "Health, Medicine & Longevity", "Science, Energy & Engineering", "Today's Deep Dive"]
TRANSITIONS = ["Let's begin with world affairs.", "Now, turning to government, law and public policy.", "Next, let's look at health, medicine and longevity.", "Turning now to science, energy and engineering.", "Finally, it's time for today's Deep Dive."]
ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth twenty-first twenty-second twenty-third twenty-fourth twenty-fifth twenty-sixth twenty-seventh twenty-eighth twenty-ninth thirtieth thirty-first".split()
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()

def spoken_date(value):
    d = date.fromisoformat(value)
    y = d.year % 100
    suffix = ONES[y] if y < 20 else TENS[y//10] + (" " + ONES[y%10] if y%10 else "")
    year = "twenty " + suffix if 2010 <= d.year <= 2099 else str(d.year)
    return f"{d:%A, %B} {ORDINALS[d.day-1]}, {year}"

def valid_overview(value):
    return isinstance(value,str) and 50 <= len(value.split()) <= 250 and not re.search(r"https?://|—|\[S\d+\]",value) and "\n" not in value.strip()

def spoken_script(job):
    if job.get("technical_test"): return job["narration"]
    intro = "Good afternoon, and welcome to Beyond the Headlines. Today is " + spoken_date(job["date"]) + "."
    overview = job.get("overview","")
    if valid_overview(overview): intro += "\n\n" + overview.strip()
    body = job["narration"]
    for heading,transition in zip(SECTIONS,TRANSITIONS):
        body = re.sub(r"(?m)^"+re.escape(heading)+r"$",lambda _:transition,body,count=1)
    return intro + "\n\n" + body + "\n\nThat's all for today's edition of Beyond the Headlines. Thank you for listening, and enjoy the rest of your afternoon."

if __name__ == "__main__":
    sample = {"date":"2026-12-02","narration":"\n\n".join(s+"\n\nSample content." for s in SECTIONS)}
    out = spoken_script(sample)
    assert "Wednesday, December second, twenty twenty six" in out
    assert all(t in out for t in TRANSITIONS)
    assert out.count("Sample content.") == 5
    assert out.endswith("enjoy the rest of your afternoon.")
    assert not valid_overview("Too short.")
    assert valid_overview(" ".join(["context"]*50))
    assert valid_overview(" ".join(["context"]*250))
    assert not valid_overview(" ".join(["context"]*251))
    print(out)
