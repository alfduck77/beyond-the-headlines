"""Plan distinct coverage and check the exact paragraphs that will be published."""
import hashlib
import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from presentation import SECTIONS
from research_pipeline import publisher, similarity, source_key, terms

SOURCE_LINK = re.compile(r"\[Source\]\((https?://[^\s)]+)\)")
MIN_PARAGRAPH_WORDS = 35
MAX_EPISODE_WORDS = 3000
MIN_EPISODE_WORDS = 2500
# The publication check expects at least two minutes at up to 250 words per minute.
MIN_SHORT_EPISODE_WORDS = 500


def section_minimum(target, earlier_words, later_targets, regular_pool_exhausted):
    """Allow an exhausted desk to share the production word budget with later desks."""
    if not later_targets:
        return max(MIN_PARAGRAPH_WORDS, MIN_EPISODE_WORDS - earlier_words)
    preferred = round(target * .91)
    if regular_pool_exhausted:
        preferred = MIN_PARAGRAPH_WORDS
    return max(preferred, MIN_EPISODE_WORDS - earlier_words - sum(later_targets))


def record_story_failure(cluster, failures, blocked, *, repeat=False):
    """Allow a single rewrite of an unverified story and drop confirmed repeats."""
    failures[cluster] = failures.get(cluster, 0) + 1
    if repeat or failures[cluster] >= 2:
        blocked.add(cluster)


def numbered_passages(article):
    """Number the source fields and consecutive chunks of article text."""
    body = str(article.get("body", "")).split()
    chunks = [str(article.get(key, "")) for key in ("title", "summary")]
    chunks.extend(" ".join(body[start:start + 85]) for start in range(0, len(body), 85))
    return {f'{article["id"]}:{index}': text.strip()
            for index, text in enumerate(chunks, 1) if text.strip()}


def verified_passage_ids(selected, cited, evidence):
    allowed = {key for source_id in cited for key in evidence[source_id]}
    if not isinstance(selected, list) or not selected or any(
            not isinstance(key, str) or key not in allowed for key in selected):
        raise ValueError("Review did not select valid passages from the paragraph's cited articles")
    return list(dict.fromkeys(selected))


def episode_word_bounds(job):
    if job.get("technical_test") is True and job["date"] == "2026-12-01":
        return 60, 250
    if job.get("short_edition") is True and job.get("editorial_topics"):
        return MIN_SHORT_EPISODE_WORDS, MAX_EPISODE_WORDS
    return MIN_EPISODE_WORDS, MAX_EPISODE_WORDS


def paragraphs_from_markdown(text):
    section = ""
    for block in re.split(r"\n\s*\n", text.strip()):
        if block.startswith("## "):
            section = block[3:].strip()
        elif section in SECTIONS:
            yield section, SOURCE_LINK.sub("", block).strip(), SOURCE_LINK.findall(block)


def tokens(text):
    return re.findall(r"\w+", text.casefold())


def paragraph_digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def near_duplicate(first, second):
    if not first or not second:
        return False
    if first == second:
        return True
    if min(len(first), len(second)) < 20:
        return False
    first_words, second_words = set(first), set(second)
    if len(first_words & second_words) / min(len(first_words), len(second_words)) < .68:
        return False
    return SequenceMatcher(None, first, second, autojunk=False).ratio() >= .74


@dataclass
class History:
    topics: list = field(default_factory=list)
    paragraphs: list = field(default_factory=list)
    sources: set = field(default_factory=set)


def load_history(day, directory=Path("site")):
    history = History()
    metadata = directory / "history.json"
    records = json.loads(metadata.read_text()) if metadata.exists() else {}
    paths = sorted(p for p in (directory / "episodes").glob("*.md") if p.stem < day)[-8:]
    for path in paths:
        record = records.get(path.stem, {})
        if record.get("technical_test"):
            continue
        topics = record.get("editorial_topics")
        if topics:
            history.topics.extend({"date": path.stem, **topic} for topic in topics)
        for section, paragraph, urls in paragraphs_from_markdown(path.read_text(encoding="utf-8")):
            history.paragraphs.append((path.stem, section, tokens(paragraph)))
            history.sources.update(map(source_key, urls))
            if not topics:
                # Older episodes have only Markdown. Keep a short lead for review.
                history.topics.append({
                    "date": path.stem,
                    "section": section,
                    "topic": " ".join(paragraph.split()[:16]),
                    "sources": urls,
                })
    return history


def same_story_source(article, other):
    return source_key(article["url"]) == source_key(other["url"]) or (
        similarity(article["title"], other["title"]) >= .60
    )


def overlaps_deep_dive(article, deep_article):
    if same_story_source(article, deep_article):
        return True
    # Match distinctive named subjects even when a headline emphasizes another detail.
    for phrase in re.findall(r"\b(?:[A-Z][a-z]+ ){2,}[A-Z][a-z]+\b", deep_article["title"]):
        words = phrase.split()
        for index in range(len(words) - 2):
            name = " ".join(words[index:index + 3])
            if re.search(r"\b" + re.escape(name) + r"\b", article["title"], re.I):
                return True
    return False


def plan_sources(articles, history):
    """Give shared articles or near-identical headlines one regular section."""
    plan = {section: [] for section in SECTIONS}
    regular = []
    for article in articles:
        if not article["url"].startswith("https://") or source_key(article["url"]) in history.sources:
            continue
        if article["category"] == SECTIONS[-1]:
            plan[SECTIONS[-1]].append(article)
            continue
        regular.append(article)

    deep_section = SECTIONS[-1]
    deep_options = {}
    for article in plan[deep_section]:
        deep_options.setdefault(article.get("deep_topic", 0), []).append(article)
    # Protect a complete backup, even when its articles also appear in a regular feed.
    reserved = [
        group for group in deep_options.values() if len({publisher(a) for a in group}) >= 2
    ][:2]
    plan[deep_section] = [article for group in reserved for article in group]

    groups = []
    for article in regular:
        if any(overlaps_deep_dive(article, item) for item in plan[deep_section]):
            continue
        matches = [
            group for group in groups if any(same_story_source(article, item) for item in group)
        ]
        group = [article]
        for match in matches:
            group.extend(match)
            groups.remove(match)
        groups.append(group)
    for cluster, group in enumerate(groups, 1):
        choices = {item["category"] for item in group}
        section = min(choices, key=lambda name: (len(plan[name]), SECTIONS.index(name)))
        seen = set()
        # Include corroborating sources from other buckets when available.
        for item in group:
            key = source_key(item["url"])
            if key not in seen:
                plan[section].append({**item, "story_cluster": cluster,
                                      "eligible_sections": sorted(choices)})
                seen.add(key)
    return plan


def section_rundown(candidates, primary_count=5):
    """Choose opening assignments and order the remaining stories for replacements."""
    stories = {}
    for article in candidates:
        key = ("deep_topic", article.get("deep_topic", 0)) if article["category"] == SECTIONS[-1] else (
            "story_cluster", article["story_cluster"])
        story = stories.setdefault(key, {
            key[0]: key[1], "story": article["title"], "sources": [],
            "alternate": key[0] == "story_cluster" and len(stories) >= primary_count,
        })
        story["sources"].append(article["id"])
    return list(stories.values())


def episode_assignments(plan, selections):
    """Apply Gemini's ordered picks, preserving unpicked regular stories as alternates."""
    available = {}
    for section, candidates in plan.items():
        by_id = {a["id"]: a for a in candidates}
        for story in section_rundown(candidates):
            sources = [by_id[i] for i in story["sources"]]
            available[story["sources"][0]] = (section, sources)
    if not isinstance(selections, list):
        raise ValueError("Gemini did not return story assignments")
    assigned = {s: [] for s in SECTIONS}
    counts = {s: 0 for s in SECTIONS}
    for selection in selections:
        if not isinstance(selection, dict):
            raise ValueError("Invalid story assignment")
        lead, section = selection.get("lead"), selection.get("section")
        if not isinstance(lead, str) or lead not in available or section not in SECTIONS:
            raise ValueError("Unknown or repeated story assignment")
        original, sources = available.pop(lead)
        if section not in sources[0].get("eligible_sections", [original]):
            raise ValueError("Story assigned outside its eligible sections")
        counts[section] += 1
        if counts[section] > (2 if section == SECTIONS[-1] else 5):
            raise ValueError("Too many primary stories in a section")
        assigned[section].extend(sources)

    primary_counts = counts.copy()
    for original, sources in available.values():
        assigned[original].extend(sources)
        counts[original] += 1
    for section in SECTIONS:
        if primary_counts[section] < min(2 if section == SECTIONS[-1] else 4, counts[section]) or not counts[section]:
            raise ValueError(f"Too few stories assigned to {section}")
    rundown = {s: section_rundown(assigned[s], primary_counts[s]) for s in SECTIONS}
    return assigned, rundown


def related_displacement_reports(first, second):
    """Group complementary coverage of the same post-conflict displacement milestone."""
    if first["published"][:10] != second["published"][:10]:
        return False

    def signature(article):
        title = article["title"]
        regions = {word.casefold() for word in re.findall(r"\b[A-Z][a-z]{4,}\b", title)}
        milestone = re.search(r"\b([\w-]+ years?) (?:since|after)\b", title, re.I)
        reporting = " ".join(article.get(field, "") for field in ("title", "summary", "body"))
        covers_returns = bool(re.search(r"\binternally displaced\b", reporting, re.I)
                              and re.search(r"\breturn(?:ed|ing|ees)?\b", reporting, re.I))
        return regions, milestone.group(1).casefold() if milestone else "", covers_returns

    first_regions, first_milestone, first_returns = signature(first)
    second_regions, second_milestone, second_returns = signature(second)
    return (first_returns and second_returns and bool(first_milestone)
            and first_milestone == second_milestone and bool(first_regions & second_regions))


def consolidate_rundown(plan, rundown):
    """Put corroborating milestone coverage in one World Affairs story before drafting."""
    section = SECTIONS[0]
    articles = {a["id"]: a for a in plan[section]}
    combined = []
    for story in rundown[section]:
        lead = articles[story["sources"][0]]
        slot = next((i for i, previous in enumerate(combined)
                     if related_displacement_reports(articles[previous["sources"][0]], lead)), None)
        if slot is None:
            combined.append(story)
            continue
        previous = combined[slot]
        combined[slot] = {
            **previous,
            "sources": list(dict.fromkeys(previous["sources"] + story["sources"])),
            "alternate": previous["alternate"] and story["alternate"],
        }
    return {**rundown, section: combined}


def primary_story_cluster(source_ids, sources, covered):
    """The first source assigns a story; related citations may span headline clusters."""
    cluster = sources[source_ids[0]]["story_cluster"]
    if cluster in covered:
        raise ValueError("The first citation repeats a story cluster; give each primary story one paragraph")
    return cluster


def check_paragraphs(paragraphs, history, accepted=()):
    """Return all repeats with their original location, including repaired text."""
    errors = []
    previous = []
    for index, paragraph in enumerate(paragraphs, 1):
        words = tokens(paragraph)
        match = next(
            ((date, label) for date, label, old in (*previous, *accepted, *history.paragraphs)
             if near_duplicate(words, old)), None
        )
        if match:
            date, label = match
            errors.append(f"paragraph {index} repeats {label}" + (f" from {date}" if date else " in this episode"))
        previous.append(("", f"paragraph {index}", words))
    return errors


def cross_desk_repeat(text, section, accepted):
    """Catch recurring events with multiple named entities and shared reporting details."""
    def features(paragraph):
        names = set(re.findall(r"\b[A-Z][A-Za-z-]{2,}\b", paragraph))
        names -= {"The", "This", "That", "While", "During", "After", "United", "States"}
        words = {w for w in terms(paragraph) if len(w) >= 4}
        words -= {"their", "they", "them", "this", "that", "which", "with", "from", "have",
                  "were", "been", "than", "under", "would", "also", "will", "could"}
        return names, words

    names, words = features(text)
    for desk, previous in accepted:
        if desk != section:
            old_names, old_words = features(previous)
            if len(names & old_names) >= 4 and len(words & old_words) >= 9:
                return desk
    return ""


def reporting_sentences(text):
    return [terms(sentence) for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)]


def possible_follow_ups(paragraphs, history):
    """Catch prior coverage even when it occupies just one sentence of a new story."""
    previous = [(day, section, terms(" ".join(words))) for day, section, words in history.paragraphs]
    matches = {}
    for index, paragraph in enumerate(paragraphs, 1):
        text = paragraph["text"]
        words = terms(text)
        sentences = reporting_sentences(text)
        for day, section, earlier in previous:
            shared = words & earlier
            embedded = any(len(sentence & earlier) >= 10 and len(sentence & earlier) / len(sentence) >= .60
                           and len((sentence & earlier) & sentences[0]) < 3
                           for sentence in sentences[1:])
            if embedded or (len(shared) >= 14 and len(shared) / min(len(words), len(earlier)) >= .40):
                current = matches.get(index)
                if current is None or (embedded, day, len(shared)) > (
                        current["embedded"], current["date"], len(current["shared_terms"])):
                    matches[index] = {"date": day, "section": section, "shared_terms": sorted(shared),
                                      "embedded": embedded}
    return matches


def repeated_review_topic(verdict, previous):
    """A second paragraph with the same review topic and evidence adds no Deep Dive coverage."""
    topic = tokens(verdict["topic"])
    passages = set(verdict.get("supporting_passages", []))
    return bool(passages and any(tokens(other["topic"]) == topic
                and passages.intersection(other.get("supporting_passages", [])) for other in previous))


def check_review(response, paragraphs, sources, section, previous_dates, possible_matches=None):
    """Require a verdict for every paragraph and bind it to its cited evidence."""
    verdicts = response.get("verdicts") if isinstance(response, dict) else None
    if not isinstance(verdicts, list) or len(verdicts) != len(paragraphs):
        raise ValueError("Editorial review did not return one verdict per paragraph")
    topics = []
    possible_matches = possible_matches or {}
    for index, (verdict, paragraph) in enumerate(zip(verdicts, paragraphs), 1):
        if not isinstance(verdict, dict) or verdict.get("paragraph") != index:
            raise ValueError("Editorial verdicts are missing or out of order")
        status = verdict.get("status")
        topic = verdict.get("topic")
        topic = topic.strip() if isinstance(topic, str) else ""
        if status in ("unsupported", "repeat"):
            raise ValueError(f"Editorial review rejected paragraph {index}: {status}. {verdict.get('reason', '')}")
        if status not in ("new_story", "new_development") or not topic or len(topic.split()) > 18:
            raise ValueError(f"Editorial review did not identify a valid topic for paragraph {index}")
        match = possible_matches.get(index)
        if match and match.get("embedded"):
            raise ValueError(f"Paragraph {index} embeds a repeated story from {match['date']}; remove the unrelated recap")
        if match and (status != "new_development" or verdict.get("previous_date") != match["date"]):
            raise ValueError(f"Paragraph {index} overlaps coverage from {match['date']}; identify a sourced material development or replace it")
        if status == "new_development":
            previous_day = verdict.get("previous_date", "")
            if not isinstance(previous_day, str) or previous_day not in previous_dates or not any(sources[i]["published"][:10] > previous_day for i in paragraph["sources"]):
                raise ValueError(f"No newer dated evidence for follow-up in paragraph {index}")
        topics.append({
            "section": section,
            "topic": topic,
            "previous_date": verdict["previous_date"] if status == "new_development" else "",
            "paragraph_sha256": paragraph_digest(paragraph["text"]),
            "sources": [sources[i]["url"] for i in paragraph["sources"]],
        })
    return topics
