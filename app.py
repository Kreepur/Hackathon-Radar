import csv
import difflib
import hashlib
import html
import io
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import requests
import streamlit as st

SEARCH_URL = "https://api.search.tinyfish.ai"
FETCH_URL = "https://api.fetch.tinyfish.ai"
SITES = [
    "devfolio.co",
    "unstop.com",
    "luma.com",
    "gdg.community.dev",
    "vit.ac.in",
    "reskilll.com",
]
SEARCH_RESULTS_PER_SITE = 8
EVENTS_PER_SITE = 3

DATE_PATTERN = re.compile(
    r"\b(?:20\d{2}[-/]\d{1,2}[-/]\d{1,2}|"
    r"\d{1,2}[/-]\d{1,2}[/-]20\d{2}|"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?[,]?\s+20\d{2}|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\.?[,]?\s+20\d{2})\b",
    re.IGNORECASE,
)
CLOSED_PATTERN = re.compile(
    r"\b(?:registration|applications?|entries)\s+"
    r"(?:(?:is|are)\s+|has\s+(?:been\s+)?)?"
    r"(?:now\s+)?(?:closed|ended|over)\b|"
    r"\bno longer accepting (?:registrations|applications|entries)\b|"
    r"\b(?:registration|application|entry) deadline (?:has )?passed\b|"
    r"\bsubmissions? (?:are )?(?:closed|ended)\b|"
    r"\b(?:cancelled|canceled)\b",
    re.IGNORECASE,
)
PAST_EVENT_PATTERN = re.compile(
    r"\b(?:past event|this event has passed|event has ended|"
    r"event is over|event completed)\b",
    re.IGNORECASE,
)
OPEN_PATTERN = re.compile(
    r"\b(?:registration|applications?)\s+(?:(?:is|are)\s+)?(?:currently\s+|now\s+)?open\b",
    re.IGNORECASE,
)
REGISTRATION_ACTIVE_PATTERN = re.compile(
    r"\b(?:register|apply|sign up|rsvp)\s*(?:now|here)?\b",
    re.IGNORECASE,
)
ELIGIBILITY_CUE = re.compile(
    r"\b(?:eligibility|eligible|"
    r"who (?:is eligible|can apply|can participate|can register)|"
    r"participant requirements?|open to|students? only|"
    r"college students?|university students?|undergraduates?|"
    r"postgraduates?|graduates?|citizens?|residents?|"
    r"currently enrolled|team size|team members?|minimum age|"
    r"at least \d+ years old|school students?|professionals?|"
    r"not open to students|students? (?:are )?not eligible)\b",
    re.IGNORECASE,
)
ELIGIBILITY_HEADING = re.compile(
    r"^(?:eligibility(?: criteria)?|who is eligible|who can apply|"
    r"who can participate|participant requirements?)\s*:?\s*$",
    re.IGNORECASE,
)
OTHER_SECTION_HEADING = re.compile(
    r"^(?:dates?|timeline|registration|schedule|prizes?|location|about|"
    r"submission(?:s)?|contact|rules?)\b",
    re.IGNORECASE,
)
STUDENT_EXCLUSION = re.compile(
    r"\b(?:not open to students?|students? (?:are )?(?:not eligible|not allowed)|"
    r"students? may not (?:apply|participate|register|join))\b",
    re.IGNORECASE,
)
OPEN_TO_ALL = re.compile(
    r"\b(?:open to all|anyone can (?:apply|register|participate)|"
    r"all (?:students|individuals|participants) can participate)\b",
    re.IGNORECASE,
)
ELIGIBILITY_RESTRICTION = re.compile(
    r"\b(?:citizens?|residents?|"
    r"must be enrolled|currently enrolled at|based in|"
    r"minimum age|at least \d+ years old|aged? \d+|"
    r"first[- ]year|final[- ]year|women only|men only|"
    r"team size|team of \d+|institution-specific)\b",
    re.IGNORECASE,
)
PERSONAL_RESTRICTION = re.compile(
    r"\b(?:citizens?|residents?|must be enrolled|currently enrolled at|"
    r"based in|minimum age|at least \d+ years old|aged? \d+|"
    r"must be \d{1,2}|age \d{1,2}\+|first[- ]year|final[- ]year|"
    r"women only|men only|team size|team of \d+)\b",
    re.IGNORECASE,
)
NAMED_STUDENT_GROUP = re.compile(
    r"\b(?i:students?|undergraduates?|postgraduates?)\s+(?i:from|at|of)\s+"
    r"(?:[A-Z][A-Za-z0-9&.'-]*(?:\s+[A-Z][A-Za-z0-9&.'-]*){0,4})\b|"
    r"\b(?!(?:All|College|University|School|Undergraduate|Postgraduate|"
    r"Graduate|International|Local|Current|Any)\b)"
    r"(?:[A-Z]{2,}|[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})\s+students?\b"
)
STUDENT_CRITERION = re.compile(
    r"\b(?:students?|undergraduates?|postgraduates?)\b",
    re.IGNORECASE,
)
MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", re.IGNORECASE)
HTML_LINK = re.compile(
    r"""<a\b[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""",
    re.IGNORECASE | re.DOTALL,
)
URL_PATTERN = re.compile(r"https?://[^\s<>()\"']+", re.IGNORECASE)
LISTING_TITLE = re.compile(
    r"^(?:(?:open|all|upcoming|browse|discover)\s+)?hackathons?"
    r"(?:\s+(?:list|directory|events))?(?:\s*[|:–—-].*)?$",
    re.IGNORECASE,
)
LISTING_SEGMENTS = {
    "all", "browse", "calendar", "categories", "discover", "events",
    "explore", "hackathons", "open", "search", "upcoming",
}
HACK_EVENT = re.compile(r"\bhack(?:athon|battle)s?\b", re.IGNORECASE)


def parse_date(value):
    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", value, flags=re.IGNORECASE)
    for date_format in (
        "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y",
        "%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y",
        "%d %B %Y", "%d %b %Y",
    ):
        try:
            return datetime.strptime(cleaned, date_format).date()
        except ValueError:
            pass
    return None


def date_mentions(text):
    mentions = []
    lines = text.splitlines()
    for index, line in enumerate(lines):
        line = line.strip(" |-*#\t")
        if not line:
            continue
        context = line
        if index and not DATE_PATTERN.search(line):
            continue
        if index and any(word in lines[index - 1].lower() for word in (
            "date", "deadline", "starts", "ends", "held", "event",
        )):
            context = lines[index - 1].strip() + " " + line
        for match in DATE_PATTERN.finditer(line):
            parsed = parse_date(match.group())
            if parsed:
                mentions.append((context[:240], parsed))
    return mentions


def get_event_dates(mentions):
    event_dates = []
    deadlines = []
    event_words = ("event date", "start date", "date:", "start:", "starts", "ends",
                   "will be held", "takes place", "event runs", "hackathon date",
                   "dates:")
    deadline_words = ("deadline", "register by", "registration closes",
                      "last date", "apply by")
    for line, parsed in mentions:
        lower = line.lower()
        if any(word in lower for word in deadline_words):
            deadlines.append(parsed)
        elif any(word in lower for word in event_words):
            event_dates.append(parsed)
    return event_dates, deadlines


def is_expired(text, event_dates, deadlines, today):
    if CLOSED_PATTERN.search(text) or PAST_EVENT_PATTERN.search(text):
        return True
    if deadlines and max(deadlines) < today:
        return True
    return bool(event_dates) and max(event_dates) < today


def has_event_date_in_window(event_dates, cutoff):
    return bool(event_dates) and min(event_dates) <= cutoff


def eligibility_text(text):
    lines = [line.strip(" |-*#\t") for line in text.splitlines()]
    matches = []
    for index, line in enumerate(lines):
        if not line:
            continue
        if ELIGIBILITY_HEADING.fullmatch(line):
            matches.append(line)
            for following in lines[index + 1:index + 4]:
                if (
                    not following
                    or ELIGIBILITY_HEADING.fullmatch(following)
                    or OTHER_SECTION_HEADING.match(following)
                ):
                    break
                matches.append(following[:240])
            continue
        if ELIGIBILITY_CUE.search(line):
            matches.append(line[:240])
    return "\n".join(dict.fromkeys(matches))[:700]


def profile_mismatch_reason(text, institution="", study_year="Not specified",
                            team_size="Not specified"):
    institution = institution.strip().lower()
    if institution:
        institution_rules = re.findall(
            r"\b(?:students?|participants?)\s+(?:from|at|of)\s+"
            r"([A-Z][A-Za-z0-9&.'-]*(?:\s+[A-Z][A-Za-z0-9&.'-]*){0,4})"
            r"(?:\s+only)?",
            text,
            re.IGNORECASE,
        )
        institution_rules += re.findall(
            r"\b([A-Z]{2,}(?:\s+[A-Z][A-Za-z]+){0,3})\s+students?\s+only\b",
            text,
        )
        for allowed in institution_rules:
            allowed = allowed.lower().removesuffix(" only").strip()
            if institution not in allowed and allowed not in institution:
                return "The source limits participation to a different institution."

    year_patterns = {
        "1st year": r"\b(?:first|1st)[ -]year\b",
        "2nd year": r"\b(?:second|2nd)[ -]year\b",
        "3rd year": r"\b(?:third|3rd)[ -]year\b",
        "4th year": r"\b(?:fourth|4th|final|last)[ -]year\b",
        "Postgraduate": r"\b(?:postgraduate|post-graduate|master'?s|ph\.?d\.?)\b",
    }
    allowed_years = [
        year for year, pattern in year_patterns.items()
        if re.search(pattern, text, re.IGNORECASE)
    ]
    if (
        study_year != "Not specified"
        and allowed_years
        and study_year not in allowed_years
    ):
        return "The source's stated study-year restriction does not match your profile."

    if team_size.isdigit():
        team_rules = re.findall(
            r"\bteam(?:s)?(?:\s+size)?\s*(?:of|:|=)?\s*"
            r"(\d+)\s*(?:to|-|–|—)\s*(\d+)",
            text,
            re.IGNORECASE,
        )
        for minimum, maximum in team_rules:
            if not int(minimum) <= int(team_size) <= int(maximum):
                return "Your team size is outside the source's stated team-size range."
        exact_sizes = re.findall(
            r"\b(?:team(?:s)?\s+of|team size\s*(?::|=)?)\s*(\d+)\b",
            text,
            re.IGNORECASE,
        )
        if exact_sizes and not team_rules and int(team_size) not in map(int, exact_sizes):
            return "Your team size does not match the source's stated team size."
    return ""


def classify_eligibility(text, institution="", study_year="Not specified",
                         team_size="Not specified"):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return "Unclear"

    if any(STUDENT_EXCLUSION.search(line) for line in lines):
        return "Not eligible"
    if profile_mismatch_reason(text, institution, study_year, team_size):
        return "Not eligible"

    profile_restricted = any(
        ELIGIBILITY_RESTRICTION.search(line)
        or PERSONAL_RESTRICTION.search(line)
        or NAMED_STUDENT_GROUP.search(line)
        for line in lines
    )
    if any(OPEN_TO_ALL.search(line) for line in lines):
        if profile_restricted:
            return "Unclear"
        return "Eligible"
    if any(STUDENT_CRITERION.search(line) for line in lines):
        if not profile_restricted:
            return "Likely eligible"
        return "Unclear"
    return "Unclear"


def eligibility_reason(text, label, profile_reason=""):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if label == "Eligible":
        return "The source says the event is open to all, with no restriction found."
    if label == "Not eligible":
        if profile_reason:
            return profile_reason
        return "The source explicitly says students may not participate."
    if label == "Likely eligible":
        return "The source mentions students and no profile-specific restriction was found."
    if any(OPEN_TO_ALL.search(line) for line in lines):
        return "The source says open to all but also lists a profile-specific restriction."
    if any(STUDENT_CRITERION.search(line) for line in lines):
        return "The source mentions students but also lists a profile-specific restriction."
    if lines:
        return "The source does not provide enough detail to determine student eligibility."
    return "No eligibility wording was found on the event or registration page."


def merge_eligibility_labels(first, second):
    if first == second:
        return first
    if "Unclear" in {first, second}:
        return "Unclear"
    if {first, second} == {"Eligible", "Likely eligible"}:
        return "Eligible"
    return "Unclear"


def page_text(page):
    parts = []
    for key in ("text", "markdown", "content"):
        value = page.get(key, "")
        if isinstance(value, str) and value.strip():
            parts.append(value)
    return "\n".join(parts)


def registration_link(page, source_url):
    candidates = []

    def add_candidate(url, label=""):
        if not isinstance(url, str):
            return
        url = html.unescape(url.strip().rstrip(".,;:"))
        url = urljoin(source_url, url)
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return
        if url.rstrip("/") == source_url.rstrip("/"):
            return
        cue = f"{label} {parsed.path}".lower()
        if re.search(r"\b(?:register|registration|apply|application|sign[- ]?up)\b", cue):
            if url not in candidates:
                candidates.append(url)

    for key in ("links", "outlinks", "out_links"):
        links = page.get(key, [])
        if isinstance(links, list):
            for link in links:
                if isinstance(link, dict):
                    add_candidate(
                        link.get("url") or link.get("href"),
                        link.get("text") or link.get("label") or link.get("title", ""),
                    )
                elif isinstance(link, str):
                    add_candidate(link)

    content = page_text(page)
    for label, url in MARKDOWN_LINK.findall(content):
        add_candidate(url, label)
    for url, label in HTML_LINK.findall(content):
        add_candidate(url, re.sub(r"<[^>]+>", " ", label))
    for match in URL_PATTERN.finditer(content):
        context = content[max(0, match.start() - 100):match.start()]
        add_candidate(match.group(), context)
    return candidates[0] if candidates else ""


def is_event_detail(site, url, title=""):
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    parts = [part for part in parsed.path.lower().split("/") if part]
    if parsed.scheme not in ("http", "https") or not host:
        return False
    if LISTING_TITLE.fullmatch(title.strip()):
        return False

    if site == "devfolio.co":
        if host == site:
            return (
                len(parts) >= 2
                and parts[0] == "hackathons"
                and parts[1] not in LISTING_SEGMENTS
            )
        if not host.endswith("." + site):
            return False
        if parts[:1] == ["hackathons"] and (
            len(parts) == 1 or parts[1] in LISTING_SEGMENTS
        ):
            return False
        return True
    if site == "unstop.com":
        return (
            host == site
            and len(parts) >= 2
            and parts[0] == "hackathons"
            and parts[1] not in LISTING_SEGMENTS
        )
    if site == "luma.com":
        return (
            host == site
            and (
                (len(parts) == 1 and parts[0] not in LISTING_SEGMENTS)
                or (len(parts) >= 2 and parts[0] in {"event", "events"})
            )
        )
    if site == "gdg.community.dev":
        return (
            host == site
            and len(parts) >= 3
            and parts[:2] == ["events", "details"]
        )
    if site == "vit.ac.in":
        return bool(
            (host == site or host.endswith("." + site))
            and len(parts) >= 2
            and (
                parts[0] not in LISTING_SEGMENTS
                or (parts[0] == "events" and len(parts) >= 2)
            )
            and HACK_EVENT.search(parsed.path + " " + title)
        )
    if site == "reskilll.com":
        return (
            host.endswith("reskilll.com")
            and len(parts) >= 2
            and parts[0] == "events"
        )
    return False


def fetched_page_is_event_detail(site, requested_url, page, title=""):
    if not is_event_detail(site, requested_url, title):
        return False
    final_url = page.get("final_url")
    if final_url and not is_event_detail(site, final_url, title):
        return False
    metadata = page.get("page_metadata")
    canonical = metadata.get("canonical") if isinstance(metadata, dict) else ""
    if canonical and not is_event_detail(site, urljoin(requested_url, canonical), title):
        return False
    return True


def merge_duplicates(events):
    merged = []
    for event in events:
        name = re.sub(r"[^a-z0-9]", "", event["name"].lower())
        event_dates = set(event["event_dates"])
        duplicate = None
        for saved in merged:
            saved_name = re.sub(r"[^a-z0-9]", "", saved["name"].lower())
            same_name = difflib.SequenceMatcher(None, name, saved_name).ratio() >= 0.86
            same_date = not event_dates or not saved["event_dates"] or bool(
                event_dates.intersection(saved["event_dates"])
            )
            if event["source_url"] in saved["sources"] or (same_name and same_date):
                duplicate = saved
                break
        if duplicate:
            if event["source_url"] not in duplicate["sources"]:
                duplicate["sources"].append(event["source_url"])
            if event["eligibility_text"] and event["eligibility_text"] != duplicate["eligibility_text"]:
                duplicate["eligibility_text"] = "\n".join(dict.fromkeys(
                    (duplicate["eligibility_text"], event["eligibility_text"])
                ))[:500]
            duplicate["eligibility_label"] = merge_eligibility_labels(
                duplicate["eligibility_label"], event["eligibility_label"]
            )
            duplicate["eligibility_reason"] = eligibility_reason(
                duplicate["eligibility_text"], duplicate["eligibility_label"]
            )
            if not duplicate.get("registration_url") and event.get("registration_url"):
                duplicate["registration_url"] = event["registration_url"]
                duplicate["registration_status"] = event["registration_status"]
            elif event.get("registration_status") == "Page fetched":
                duplicate["registration_status"] = "Page fetched"
            if not duplicate["date_text"] and event["date_text"]:
                duplicate["date_text"] = event["date_text"]
            duplicate["event_dates"] = sorted(set(
                duplicate["event_dates"] + event["event_dates"]
            ))
        else:
            event["event_dates"] = sorted(event_dates)
            event["sources"] = [event["source_url"]]
            merged.append(event)
    return merged


def search_site(site, query, headers):
    response = requests.get(
        SEARCH_URL,
        headers=headers,
        params={
            "query": query,
            "include_domains": site,
            "language": "en",
            "purpose": "Find individual event pages with published dates and registration details.",
        },
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()
    return body.get("results", []) if isinstance(body, dict) else []


def fetch_pages(urls, headers):
    pages = {}
    errors = []
    for start in range(0, len(urls), 10):
        batch = urls[start:start + 10]
        try:
            response = requests.post(
                FETCH_URL,
                headers=headers,
                json={
                    "urls": batch,
                    "links": True,
                    "page_metadata": True,
                    "ttl": 0,
                    "purpose": (
                        "Verify event dates, eligibility, and registration links "
                        "from the current event page."
                    ),
                },
                timeout=150,
            )
            response.raise_for_status()
            body = response.json()
        except (requests.RequestException, ValueError) as error:
            errors.append(f"Could not fetch batch starting at {batch[0]}: {error}")
            continue
        if not isinstance(body, dict):
            errors.append(f"Unexpected TinyFetch response for {batch[0]}")
            continue
        for page in body.get("results", []):
            if isinstance(page, dict):
                for page_url in (page.get("url"), page.get("final_url")):
                    if page_url:
                        pages[page_url] = page
        for error in body.get("errors", []):
            errors.append(str(error))
    return pages, errors


def make_csv(events):
    output = io.StringIO(newline="")
    fields = [
        "event_name", "organiser", "type", "dates_found", "registration_deadline",
        "mode", "venue", "region", "eligibility", "eligibility_label",
        "eligibility_reason", "team_size", "fee", "prize_pool", "themes",
        "status", "source_url", "registration_url", "registration_status",
        "all_source_urls", "retrieved_at", "ranking_reason",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for event in events:
        writer.writerow({
            "event_name": event["name"],
            "organiser": event["organiser"],
            "type": event["event_type"],
            "dates_found": event["date_text"],
            "registration_deadline": event["registration_deadline"],
            "mode": event["mode"],
            "venue": event["venue"],
            "region": event["region"],
            "eligibility": event["eligibility_text"] or "Not found",
            "eligibility_label": event["eligibility_label"],
            "eligibility_reason": event["eligibility_reason"],
            "team_size": event["team_size_requirement"],
            "fee": event["fee"],
            "prize_pool": event["prize_pool"],
            "themes": event["themes"],
            "status": event["status"],
            "source_url": event["source_url"],
            "registration_url": event.get("registration_url", ""),
            "registration_status": event.get("registration_status", "Not found"),
            "all_source_urls": " ".join(event["sources"]),
            "retrieved_at": event["retrieved_at"],
            "ranking_reason": event.get("ranking_reason", ""),
        })
    return output.getvalue().encode("utf-8-sig")


def make_digest(events):
    return "\n\n".join(
        f"{event['name']} — {event['date_text']}\n"
        f"Eligibility: {event['eligibility_label']} — {event['eligibility_reason']}\n"
        f"Registration: {event['registration_status']}\n{event['source_url']}"
        for event in events
    ).encode("utf-8")


def make_json(events):
    export = []
    for event in events:
        export.append({
            "event_name": event["name"],
            "organiser": event["organiser"],
            "type": event["event_type"],
            "event_dates": [value.isoformat() for value in event["event_dates"]],
            "registration_deadline": event["registration_deadline"],
            "mode": event["mode"],
            "venue": event["venue"],
            "region": event["region"],
            "eligibility_text": event["eligibility_text"] or "Not stated",
            "eligibility_label": event["eligibility_label"],
            "eligibility_reason": event["eligibility_reason"],
            "team_size": event["team_size_requirement"],
            "fee": event["fee"],
            "prize_pool": event["prize_pool"],
            "themes": event["themes"],
            "status": event["status"],
            "event_url": event["source_url"],
            "registration_url": event.get("registration_url", ""),
            "registration_status": event.get("registration_status", "Not found"),
            "sources": event["sources"],
            "retrieved_at": event["retrieved_at"],
            "ranking_reason": event.get("ranking_reason", ""),
        })
    return json.dumps(export, ensure_ascii=False, indent=2).encode("utf-8")


def labeled_value(text, label_pattern):
    for line in text.splitlines():
        match = re.match(
            rf"\s*(?:{label_pattern})\s*[:\-]\s*(.+?)\s*$",
            line,
            re.IGNORECASE,
        )
        if match:
            return match.group(1).strip(" -*|")[:160]
    return "Not stated"


def extract_event_type(name, text):
    combined = f"{name} {text}".lower()
    for event_type in ("hackathon", "workshop", "conference", "competition"):
        if event_type in combined:
            return event_type.title()
    return "Other" if any(word in combined for word in ("event", "summit", "challenge")) else "Not stated"


def rank_events(events, interest):
    terms = [term.lower() for term in re.findall(r"[\w+#.-]+", interest) if len(term) > 1]
    for event in events:
        searchable = " ".join(
            (event["name"], event["themes"], event["eligibility_text"])
        ).lower()
        matched = list(dict.fromkeys(term for term in terms if term in searchable))
        urgency = 0
        deadline = event.get("registration_deadline_date")
        if deadline:
            days_left = (deadline - date.today()).days
            urgency = 2 if days_left <= 7 else 1 if days_left <= 30 else 0
        event["ranking_score"] = len(matched) + urgency
        reasons = []
        if matched:
            reasons.append("topic match: " + ", ".join(matched))
        if urgency:
            reasons.append("registration deadline is approaching")
        if not reasons:
            reasons.append("no exact topic or deadline match found")
        reasons.append("prize and effort are not ranked unless clearly stated")
        event["ranking_reason"] = "; ".join(reasons)
    return sorted(events, key=lambda event: event["ranking_score"], reverse=True)


def make_calendar(events):
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hackathon Radar//EN"]
    for event in events:
        if not event["event_dates"]:
            continue
        start = event["event_dates"][0]
        end = event["event_dates"][-1]
        uid = hashlib.sha1(
            (event["name"] + start.isoformat()).encode("utf-8")
        ).hexdigest()
        summary = event["name"].replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}@hackathon-radar",
            f"DTSTAMP:{now}",
            f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
            f"DTEND;VALUE=DATE:{(end + timedelta(days=1)):%Y%m%d}",
            f"SUMMARY:{summary}",
            f"URL:{event['source_url']}",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines).encode("utf-8")


st.set_page_config(page_title="Hackathon Radar", layout="wide")
if st.session_state.get("app_state_version") != 6:
    st.session_state["events"] = []
    st.session_state["search_errors"] = []
    st.session_state["fetch_errors"] = []
    st.session_state["search_ran"] = False
    st.session_state["app_state_version"] = 6
st.markdown(
    """
    <style>
    :root { --ink:#edf5f2; --muted:#9fb3b2; --line:rgba(179,214,204,.14); --mint:#78e2bd; }
    .stApp { color:var(--ink); background:linear-gradient(145deg,#0b151b,#102027 55%,#0b171d); }
    [data-testid="stHeader"] { background:transparent; }
    .main .block-container { width:100%; max-width:1320px; box-sizing:border-box; padding:clamp(1.25rem,3vw,2rem) clamp(1rem,3vw,2rem) 3rem; position:relative; z-index:1; }
    h1,h2,h3,p,label { color:var(--ink); }
    [data-testid="stVerticalBlockBorderWrapper"] { background:rgba(18,35,42,.8); border-color:var(--line); border-radius:16px; }
    [data-testid="stTextInput"] input { background:#0c191f; border-color:var(--line); border-radius:10px; }
    [data-testid="stFormSubmitButton"] button { color:#082019; background:var(--mint); border:0; border-radius:10px; font-weight:700; }
    [data-testid="stDownloadButton"] button { color:var(--ink); background:#19313a; border:1px solid var(--line); border-radius:10px; }
    [data-testid="stMetric"] { padding:.7rem; background:rgba(18,35,42,.7); border:1px solid var(--line); border-radius:12px; }
    [data-testid="stMetricLabel"] { color:var(--muted); }
    .sea { position:fixed; inset:0; overflow:hidden; pointer-events:none; z-index:0; }
    .bubble { position:absolute; bottom:-20px; border:1px solid rgba(120,226,189,.24); border-radius:50%; animation:rise 20s linear infinite; }
    .b1 { left:12%; width:10px; height:10px; animation-delay:-2s; }
    .b2 { left:31%; width:5px; height:5px; animation-delay:-13s; }
    .b3 { left:68%; width:8px; height:8px; animation-delay:-7s; }
    .b4 { left:88%; width:13px; height:13px; animation-delay:-17s; }
    .sea-fish { position:absolute; width:48px; opacity:.34; animation:drift 9s ease-in-out infinite alternate; }
    .f1 { left:4%; top:28%; }
    .f2 { right:5%; top:65%; transform:scaleX(-1); animation-delay:-4s; }
    .f3 { right:18%; top:16%; width:30px; opacity:.2; animation-delay:-2s; }
    @keyframes rise { to { transform:translateY(-110vh); } }
    @keyframes drift { to { margin-top:14px; } }
    .radar-topline { margin:.2rem 0 1rem; color:var(--muted); font-size:.75rem; letter-spacing:.12em; text-transform:uppercase; }
    .radar-hero { padding:clamp(1.1rem,3vw,1.6rem) clamp(1rem,4vw,2rem); margin-bottom:1.3rem; border:1px solid var(--line); border-radius:18px; background:rgba(18,35,42,.82); }
    .radar-hero .eyebrow,.panel-kicker { color:var(--mint); font-size:.7rem; font-weight:700; letter-spacing:.12em; text-transform:uppercase; }
    .radar-hero h1 { margin:.45rem 0; font-size:clamp(2rem,4vw,3rem); line-height:1.08; }
    .radar-hero h1 span { color:var(--mint); }
    .radar-hero p,.quiet { color:var(--muted); }
    .section-heading { margin:.15rem 0 1rem; }
    .section-heading h2 { margin:0; font-size:1.5rem; }
    .status-tag { padding:.3rem .6rem; border:1px solid rgba(120,226,189,.25); border-radius:99px; color:var(--mint); font-size:.72rem; text-transform:uppercase; }
    .status-tag.unverified { color:#e8c987; border-color:rgba(232,201,135,.28); }
    .empty-state { padding:2rem 1rem; border:1px dashed var(--line); border-radius:16px; text-align:center; }
    .empty-state .glyph { color:var(--mint); font-size:2rem; }
    .empty-state p { color:var(--muted); }
    .site-footer { margin-top:2rem; padding:1rem 0; border-top:1px solid var(--line); color:var(--muted); text-align:center; font-size:.85rem; }
    .site-footer a { color:var(--mint); text-decoration:none; }
    .stDeployButton,#MainMenu,footer { visibility:hidden; }
    @media (max-width:800px) { .main .block-container { padding:1rem .75rem 2rem; } .radar-hero { padding:1.2rem 1rem; } .sea-fish { opacity:.16; } }
    @media (max-width:560px) { .main .block-container { padding:.75rem; } .radar-topline { font-size:.65rem; letter-spacing:.08em; } .radar-hero h1 { font-size:clamp(1.75rem,8vw,2.3rem); } [data-testid="stMetric"] { padding:.55rem .6rem; } [data-testid="stLinkButton"] a { width:100%; } }
    @media (prefers-reduced-motion:reduce) { .bubble,.sea-fish { animation:none; } }
    </style>
    """,
    unsafe_allow_html=True,
)
fish = """
<svg viewBox="0 0 64 32" aria-hidden="true">
  <path d="M10 16C20 3 42 3 53 16 42 29 20 29 10 16Z" fill="#78e2bd"/>
  <path d="m11 16-10-9v18z" fill="#79b9ce"/>
  <circle cx="43" cy="13" r="2" fill="#102027"/>
</svg>
"""
st.markdown(
    f'<div class="sea" aria-hidden="true">'
    f'<i class="bubble b1"></i><i class="bubble b2"></i><i class="bubble b3"></i><i class="bubble b4"></i>'
    f'<div class="sea-fish f1">{fish}</div><div class="sea-fish f2">{fish}</div><div class="sea-fish f3">{fish}</div>'
    '</div><div class="radar-topline">STUDENT EVENTS / LIVE WEB</div>'
    '<section class="radar-hero"><div class="eyebrow">Hackathons worth showing up for</div>'
    '<h1>Find your next <span>big idea.</span></h1>'
    '<p>Live event listings, source evidence, and dates you can trust.</p></section>',
    unsafe_allow_html=True,
)

search_column, results_column = st.columns([1, 2], gap="large")

with search_column:
    with st.container(border=True):
        st.subheader("Search setup")
        with st.form("search_form"):
            api_key = st.text_input(
                "TinyFish API key",
                value=os.getenv("TINYFISH_API_KEY", ""),
                type="password",
            )
            interest = st.text_input(
                "What are you interested in?",
                placeholder="Add one or more areas",
            )
            st.caption(
                "Ideas: AI, climate tech, Web3, cybersecurity, robotics, or design."
            )
            with st.expander("Student profile and preferences"):
                st.caption(
                    "These details guide discovery. Eligibility stays unclear when "
                    "the event page does not provide enough evidence."
                )
                institution = st.text_input("Institution (any college)")
                study_year = st.selectbox(
                    "Year of study",
                    ["Not specified", "1st year", "2nd year", "3rd year", "4th year", "Postgraduate"],
                )
                team_size = st.selectbox(
                    "Team size",
                    ["Not specified", "1", "2", "3", "4", "5+"],
                )
                preferred_mode = st.selectbox(
                    "Preferred mode", ["Any", "Online", "Hybrid", "On-site"]
                )
                preferred_region = st.text_input("Preferred region (optional)")
            days_ahead = st.slider("Time window (days)", 1, 180, 60)
            submitted = st.form_submit_button(
                "Search the live web", type="primary", use_container_width=True
            )

with results_column:
    st.markdown(
        """
        <div class="section-heading">
            <h2>Your radar</h2>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if submitted:
        st.session_state["events"] = []
        st.session_state["search_errors"] = []
        st.session_state["fetch_errors"] = []
        st.session_state["search_ran"] = False
        if not api_key.strip():
            st.error("Enter your TinyFish API key to run a live search.")
        elif not interest.strip():
            st.error("Add at least one topic to search.")
        else:
            headers = {"X-API-Key": api_key.strip()}
            query = (
                f"upcoming {interest.strip()} hackathon or tech event "
                "official event page dates eligibility registration"
            )
            preferences = []
            if institution.strip():
                preferences.append(f"for students at {institution.strip()}")
            if study_year != "Not specified":
                preferences.append(study_year)
            if team_size != "Not specified":
                preferences.append(f"team size {team_size}")
            if preferred_mode != "Any":
                preferences.append(preferred_mode)
            if preferred_region.strip():
                preferences.append(preferred_region.strip())
            if preferences:
                query += " " + " ".join(preferences)
            found = []
            search_errors = []
            progress = st.progress(0, text="Searching live event pages...")
            for index, site in enumerate(SITES):
                try:
                    site_events = 0
                    for result in search_site(site, query, headers)[
                        :SEARCH_RESULTS_PER_SITE
                    ]:
                        if not isinstance(result, dict) or not result.get("url"):
                            continue
                        title = result.get("title") or result["url"]
                        if not is_event_detail(site, result["url"], title):
                            continue
                        found.append({
                            "name": title,
                            "snippet": result.get("snippet", ""),
                            "source_url": result["url"],
                            "site": site,
                        })
                        site_events += 1
                        if site_events == EVENTS_PER_SITE:
                            break
                except (requests.RequestException, ValueError) as error:
                    search_errors.append(f"{site}: {error}")
                progress.progress((index + 1) / len(SITES), text=f"Searched {site}")

            unique_results = []
            seen_urls = set()
            for result in found:
                if result["source_url"] not in seen_urls:
                    seen_urls.add(result["source_url"])
                    unique_results.append(result)

            if unique_results:
                urls = [result["source_url"] for result in unique_results]
                try:
                    pages, fetch_errors = fetch_pages(urls, headers)
                    st.session_state["fetch_errors"] = fetch_errors
                except (requests.RequestException, ValueError) as error:
                    pages = {}
                    st.session_state["fetch_errors"] = [str(error)]

                today = date.today()
                cutoff = today + timedelta(days=days_ahead)
                events = []
                for result in unique_results:
                    page = pages.get(result["source_url"], {})
                    title = page.get("title") or result["name"]
                    if not fetched_page_is_event_detail(
                        result["site"], result["source_url"], page, title
                    ):
                        st.session_state["fetch_errors"].append(
                            f"Skipped because the fetched page is not an event detail page: "
                            f"{result['source_url']}"
                        )
                        continue
                    text = page_text(page)
                    if not text:
                        st.session_state["fetch_errors"].append(
                            f"Could not read the event detail page: {result['source_url']}"
                        )
                        continue
                    evidence = text
                    mentions = date_mentions(evidence)
                    event_dates, deadlines = get_event_dates(mentions)
                    if not event_dates:
                        st.session_state["fetch_errors"].append(
                            f"Skipped because no event date could be verified: "
                            f"{result['source_url']}"
                        )
                        continue
                    if not has_event_date_in_window(event_dates, cutoff):
                        continue
                    if is_expired(evidence, event_dates, deadlines, today):
                        continue

                    date_lines = list(dict.fromkeys(line for line, _ in mentions))
                    status = "open" if OPEN_PATTERN.search(evidence) else "unverified"
                    eligibility_evidence = eligibility_text(evidence)
                    eligibility_label = classify_eligibility(
                        eligibility_evidence, institution, study_year, team_size
                    )
                    future_deadlines = [deadline for deadline in deadlines if deadline >= today]
                    registration_deadline = min(future_deadlines) if future_deadlines else None
                    team_requirement = re.search(
                        r"\bteam(?:s)?(?:\s+size)?\s*(?:of|:|=)?\s*"
                        r"\d+\s*(?:to|-|–|—)\s*\d+\b|"
                        r"\bteam(?:s)?\s+of\s+\d+\b",
                        evidence,
                        re.IGNORECASE,
                    )
                    mode = (
                        "Hybrid" if re.search(r"\bhybrid\b", evidence, re.IGNORECASE)
                        else "Online" if re.search(r"\b(?:online|virtual)\b", evidence, re.IGNORECASE)
                        else "On-site" if re.search(r"\b(?:in-person|on-site|onsite)\b", evidence, re.IGNORECASE)
                        else "Not stated"
                    )
                    link = registration_link(page, result["source_url"])
                    events.append({
                        "name": title,
                        "organiser": labeled_value(
                            evidence, r"organis[ez]er|host|organis[ez]ed by"
                        ),
                        "event_type": extract_event_type(title, evidence),
                        "date_text": " | ".join(date_lines[:3]) or "Not found on the page",
                        "event_dates": event_dates,
                        "registration_deadline": (
                            registration_deadline.isoformat()
                            if registration_deadline else "Not stated"
                        ),
                        "registration_deadline_date": registration_deadline,
                        "mode": mode,
                        "venue": labeled_value(evidence, r"venue|address"),
                        "region": labeled_value(evidence, r"region|country"),
                        "eligibility_text": eligibility_evidence,
                        "eligibility_label": eligibility_label,
                        "eligibility_reason": eligibility_reason(
                            eligibility_evidence,
                            eligibility_label,
                            profile_mismatch_reason(
                                eligibility_evidence, institution, study_year, team_size
                            ),
                        ),
                        "team_size_requirement": (
                            team_requirement.group(0) if team_requirement else "Not stated"
                        ),
                        "fee": labeled_value(
                            evidence, r"registration fee|entry fee|participation fee"
                        ),
                        "prize_pool": labeled_value(evidence, r"prize pool|total prizes?"),
                        "themes": labeled_value(evidence, r"themes?|tracks?|topics?"),
                        "status": status,
                        "source_url": result["source_url"],
                        "registration_url": link,
                        "registration_status": "Not found" if not link else "Not checked",
                        "domain": urlparse(result["source_url"]).netloc,
                        "retrieved_at": datetime.now().astimezone().isoformat(
                            timespec="minutes"
                        ),
                    })

                links = list(dict.fromkeys(
                    event["registration_url"] for event in events
                    if event["registration_url"]
                ))
                registration_pages = {}
                if links:
                    try:
                        registration_pages, link_errors = fetch_pages(links, headers)
                        st.session_state["fetch_errors"].extend(link_errors)
                    except (requests.RequestException, ValueError) as error:
                        st.session_state["fetch_errors"].append(
                            f"Could not check registration pages: {error}"
                        )

                for event in events:
                    if not event["registration_url"]:
                        if event["status"] == "open":
                            event["status"] = "unverified"
                        continue
                    page = registration_pages.get(event["registration_url"])
                    if not page or not page_text(page):
                        event["registration_status"] = "Could not verify"
                        if event["status"] == "open":
                            event["status"] = "unverified"
                        continue
                    registration_evidence = page_text(page)
                    extra_eligibility = eligibility_text(registration_evidence)
                    if extra_eligibility:
                        event["eligibility_text"] = "\n".join(dict.fromkeys(
                            (event["eligibility_text"], extra_eligibility)
                        ))[:500]
                        event["eligibility_label"] = classify_eligibility(
                            event["eligibility_text"]
                        )
                        event["eligibility_reason"] = eligibility_reason(
                            event["eligibility_text"], event["eligibility_label"]
                        )
                    if CLOSED_PATTERN.search(registration_evidence):
                        event["status"] = "closed"
                        event["registration_status"] = "Closed"
                    elif PAST_EVENT_PATTERN.search(registration_evidence):
                        event["status"] = "closed"
                        event["registration_status"] = "Past event"
                    elif (
                        OPEN_PATTERN.search(registration_evidence)
                        or REGISTRATION_ACTIVE_PATTERN.search(registration_evidence)
                    ):
                        event["status"] = "open"
                        event["registration_status"] = "Verified open"
                    else:
                        event["status"] = "unverified"
                        event["registration_status"] = "Page fetched; status unclear"

                merged_events = merge_duplicates(
                    [event for event in events if event["status"] != "closed"]
                )
                for event in merged_events:
                    profile_reason = profile_mismatch_reason(
                        event["eligibility_text"], institution, study_year, team_size
                    )
                    event["eligibility_label"] = classify_eligibility(
                        event["eligibility_text"], institution, study_year, team_size
                    )
                    event["eligibility_reason"] = eligibility_reason(
                        event["eligibility_text"],
                        event["eligibility_label"],
                        profile_reason,
                    )
                st.session_state["events"] = rank_events(merged_events, interest)
            else:
                st.session_state["fetch_errors"] = []
            st.session_state["search_errors"] = search_errors
            progress.empty()
            st.session_state["search_ran"] = True

    issues = (
        st.session_state.get("search_errors", [])
        + st.session_state.get("fetch_errors", [])
    )
    if issues:
        with st.expander(f"{len(issues)} source issue(s)"):
            for issue in issues:
                st.caption(issue)

    events = st.session_state.get("events", [])
    if events:
        status_filter = st.selectbox(
            "Registration status", ["All", "Open", "Unverified"]
        )
        available_sources = sorted({event["domain"] for event in events})
        selected_sources = st.multiselect(
            "Sources", available_sources, default=available_sources
        )
        view_mode = st.radio(
            "Results view", ["List", "Calendar agenda"], horizontal=True
        )
        visible_events = [
            event for event in events
            if (status_filter == "All" or event["status"].title() == status_filter)
            and event["domain"] in selected_sources
        ]
        open_count = sum(event["status"] == "open" for event in events)
        metrics = st.columns(3)
        metrics[0].metric("Distinct events", len(events))
        metrics[1].metric("Registration verified open", open_count)
        metrics[2].metric("Needs a check", len(events) - open_count)
        st.caption(
            "Unverified means the event page was found, but registration was not "
            "confirmed open. It does not mean the source is fake."
        )
        st.caption(
            "Ranking uses topic matches and a stated approaching registration deadline. "
            "Prize and effort are not guessed when sources do not state them."
        )

        export_columns = st.columns(4)
        with export_columns[0]:
            st.download_button(
                "Download CSV", make_csv(events), "hackathons.csv", "text/csv",
                use_container_width=True,
            )
        with export_columns[1]:
            st.download_button(
                "Download JSON", make_json(events), "hackathons.json",
                "application/json", use_container_width=True,
            )
        with export_columns[2]:
            st.download_button(
                "Shareable digest", make_digest(events), "hackathon-digest.txt",
                "text/plain", use_container_width=True,
            )
        calendar = make_calendar(events)
        if b"BEGIN:VEVENT" in calendar:
            with export_columns[3]:
                st.download_button(
                    "Download calendar (.ics)", calendar, "hackathons.ics",
                    "text/calendar", use_container_width=True,
                )
        else:
            st.caption("Calendar export appears when a clear event date is found.")

        if len(events) < 15:
            st.info(
                f"Only {len(events)} verified event(s) found. Search checks six "
                "sources, considers up to three event pages per source, and excludes "
                "closed events or pages without a verifiable date. See source issues "
                "above for fetch failures."
            )

        if not visible_events:
            st.info("No events match these filters.")
        elif view_mode == "Calendar agenda":
            st.dataframe(
                [
                    {
                        "Date": event["event_dates"][0].isoformat(),
                        "Event": event["name"],
                        "Registration": event["registration_status"],
                        "Eligibility": event["eligibility_label"],
                        "Source": event["source_url"],
                    }
                    for event in visible_events
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            for rank, event in enumerate(visible_events, 1):
                with st.container(border=True):
                    title_column, tag_column = st.columns([4, 1])
                    title_column.markdown(f"### {rank}. {event['name']}")
                    tag_class = (
                        "status-tag" if event["status"] == "open"
                        else "status-tag unverified"
                    )
                    tag_column.markdown(
                        f'<div class="{tag_class}">Registration {event["status"]}</div>',
                        unsafe_allow_html=True,
                    )
                    detail_columns = st.columns([1.5, 1.2, 1, 1.2])
                    detail_columns[0].markdown(
                        f"**Dates found**  \n{event['date_text']}"
                    )
                    detail_columns[1].markdown(
                        "**Eligibility**  \n"
                        f"{event['eligibility_label']}"
                    )
                    detail_columns[2].markdown(
                        f"**Source**  \n{event['domain']}"
                    )
                    detail_columns[3].markdown(
                        "**Registration**  \n"
                        f"{event.get('registration_status', 'Not found')}"
                    )
                    st.caption(f"Checked at {event['retrieved_at']}")
                    st.caption(event["eligibility_reason"])
                    st.caption("Ranking: " + event.get("ranking_reason", "Not ranked"))
                    with st.expander("Event details and eligibility evidence"):
                        st.write({
                            "Organiser": event["organiser"],
                            "Type": event["event_type"],
                            "Start date": event["event_dates"][0].isoformat(),
                            "End date": event["event_dates"][-1].isoformat(),
                            "Registration deadline": event["registration_deadline"],
                            "Mode": event["mode"],
                            "Venue": event["venue"],
                            "Region": event["region"],
                            "Team size": event["team_size_requirement"],
                            "Fee": event["fee"],
                            "Prize pool": event["prize_pool"],
                            "Themes": event["themes"],
                            "Eligibility text": event["eligibility_text"] or "Not stated",
                        })
                    links = st.columns(2)
                    links[0].link_button("Open source page", event["source_url"])
                    if event.get("registration_url"):
                        links[1].link_button("Open registration page", event["registration_url"])
                    if len(event["sources"]) > 1:
                        with st.expander(f"Also listed on {len(event['sources']) - 1} other source(s)"):
                            for source in event["sources"][1:]:
                                st.write(source)
    elif st.session_state.get("search_errors") or st.session_state.get("fetch_errors"):
        st.info("No usable upcoming listings yet. Check the source errors above and try again.")
    elif st.session_state.get("search_ran"):
        st.markdown(
            """
            <div class="empty-state">
                <div class="glyph">~</div>
                <h3>No matching events this time</h3>
                <p>Try a different topic or a longer time window. We only show listings returned by live search.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            """
            <div class="empty-state">
                <div class="glyph">+</div>
                <h3>Your next build starts here</h3>
                <p>Choose a topic and search the live web.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

st.markdown(
    '<div class="site-footer">Powered by '
    '<a href="https://tinyfish.ai" target="_blank">tinyfish.ai</a></div>',
    unsafe_allow_html=True,
)
