"""Bind each episode event to one section and each Deep Dive angle to one paragraph."""
from collections import defaultdict
from presentation import SECTIONS
from editorial import consolidate_rundown, tokens
from research_pipeline import source_key


def event_parts(value):
    if not isinstance(value, str):
        raise ValueError("Story event needs a subject, action and detail")
    parts = tuple(tuple(tokens(part)) for part in value.split("|"))
    if len(parts) != 3 or any(not part or len(part) > 12 for part in parts):
        raise ValueError("Story event needs a short subject, action and detail")
    return parts


def canonical_events(values):
    """Resolve unambiguous initials such as AOC to the corresponding full subject."""
    parsed = {value: event_parts(value) for value in values}
    names = defaultdict(set)
    for subject, _, _ in parsed.values():
        if len(subject) > 1:
            names["".join(word[0] for word in subject)].add(subject)

    def subject_name(subject):
        candidates = names.get(subject[0], ())
        if len(subject) == 1 and len(candidates) == 1:
            return next(iter(candidates))
        return subject

    return {value: "|".join(" ".join(part) for part in (subject_name(subject), action, detail))
            for value, (subject, action, detail) in parsed.items()}


def link_event_keys(labels, keys, excluded):
    """Resolve duplicate chains and cycles without requiring the model to choose a root."""
    parents = {}

    def root(key):
        while key in parents:
            key = parents[key]
        return key

    for lead, label in labels.items():
        target = label.get("same_event_as")
        if not isinstance(target, str) or not target or target == lead or target not in labels:
            continue
        first, second = root(keys[label["event"]]), root(keys[labels[target]["event"]])
        if first != second:
            preferred, other = sorted((first, second), key=lambda key: (key not in excluded, key))
            parents[other] = preferred
    return {lead: root(keys[label["event"]]) for lead, label in labels.items()}


def create_register(plan, rundown, labels, coverage, *, allow_empty=False):
    """Join equivalent source groups and reserve primary and backup Deep Dive events."""
    candidates = {story["sources"][0] for stories in rundown.values() for story in stories}
    if not isinstance(labels, list):
        raise ValueError("Missing event blurbs")
    by_lead = {}
    for label in labels:
        if not isinstance(label, dict):
            raise ValueError("Invalid event blurb")
        lead = label.get("lead")
        blurb = label.get("blurb")
        if (not isinstance(lead, str) or lead not in candidates or lead in by_lead
                or not isinstance(blurb, str) or not 1 <= len(blurb.split()) <= 22):
            raise ValueError("Missing or duplicate event blurb")
        by_lead[lead] = label
    if by_lead.keys() != candidates:
        raise ValueError("An event blurb is required for every candidate, including alternates")
    previous = [row["event"] for row in coverage if row.get("event")]
    keys = canonical_events(previous + [label.get("event") for label in labels])
    excluded = {keys[value] for value in previous}
    linked_keys = link_event_keys(by_lead, keys, excluded)
    # Displacement milestone grouping also protects editions where providers' headlines
    # focus on different aspects of the same event.
    rundown = consolidate_rundown(plan, rundown)
    deep = SECTIONS[-1]
    result = {section: [] for section in SECTIONS}
    owners = {}
    for section in (deep, *SECTIONS[:-1]):
        for story in rundown[section]:
            label = by_lead[story["sources"][0]]
            key = linked_keys[story["sources"][0]]
            if key in excluded:
                continue
            if key in owners:
                owner = owners[key]
                owner["sources"] = list(dict.fromkeys(owner["sources"] + story["sources"]))
                continue
            angles = label.get("angles", [])
            if section == deep and (not isinstance(angles, list) or not 3 <= len(angles) <= 7
                    or any(not isinstance(angle, str) or not tokens(angle) for angle in angles)
                    or len({tuple(tokens(angle)) for angle in angles}) != len(angles)):
                raise ValueError("Deep Dive needs three to seven distinct paragraph angles")
            entry = {**story, "event": key, "blurb": label["blurb"].strip(),
                     "angles": angles if section == deep else []}
            result[section].append(entry)
            owners[key] = entry
    if not allow_empty and any(not stories for stories in result.values()):
        raise ValueError("Story register left a section without fresh coverage")
    articles = {a["id"]: a for rows in plan.values() for a in rows}
    return ({section: [articles[i] for story in stories for i in story["sources"]]
             for section, stories in result.items()}, result)


def verify_registered_story(section, urls, verdict, register, used, history):
    event = verdict.get("event")
    rule = register.get(event)
    if (not rule or rule["section"] != section
            or not set(map(source_key, urls)) <= set(map(source_key, rule["sources"]))):
        raise ValueError("Narration uses a story or source outside its assignment")
    if event in history:
        raise ValueError("Narration repeats a previously published event")
    angle = verdict.get("angle")
    if section == SECTIONS[-1] and (type(angle) is not int or not 1 <= angle <= len(rule["angles"])):
        raise ValueError("Deep Dive paragraph has no assigned angle")
    key = (event, angle if section == SECTIONS[-1] else None)
    if key in used:
        raise ValueError("Narration repeats a registered story or Deep Dive angle")
    used.add(key)
