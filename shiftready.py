#!/usr/bin/env python3
"""ShiftReady -- a personal training agent for a firefighter/EMT.

ShiftReady runs a small, steady training rhythm for a fire/EMS crew:

  * a daily shift briefing (one safety topic + one five-minute drill,
    chosen deterministically from the date, so the whole crew sees the
    same pick all day and it never repeats back-to-back),
  * a drill log (completed drills with dates and crew notes),
  * a weekly training summary (what was covered, and which topics have
    gone untouched for 30+ days),
  * a keyword Q&A over the built-in safety content bank.

Design constraints, on purpose:
  * Python standard library only -- runs anywhere, including a fresh
    Fly.io Sprite, with nothing to install.
  * $0 runtime: no network calls, no API keys, no external AI services.
    All logic is deterministic rules over the built-in content bank.
  * Storage is one JSON file in a folder; point BOX_PATH at a
    Box-connector-synced folder on the Sprite and the log and summaries
    sync to Box automatically (see storage.py). Without it, everything
    falls back to a local data folder.

Usage:
    python3 shiftready.py briefing
    python3 shiftready.py drill --notes "Crew of 4, station bay"
    python3 shiftready.py log
    python3 shiftready.py summary
    python3 shiftready.py ask ladder
    python3 shiftready.py --demo
"""

import argparse
import datetime as dt
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from content_bank import AUTHOR_LINE, DISCLAIMER, TOPICS  # noqa: E402
import storage  # noqa: E402

BY_ID = {topic["id"]: topic for topic in TOPICS}
GAP_DAYS = 30  # a topic untouched this long is flagged as a gap


# --------------------------------------------------------------------------
# Deterministic daily picks
# --------------------------------------------------------------------------

def daily_picks(day: dt.date):
    """Return (topic, drill_topic) for a date.

    The topic index advances by one each day through the bank, so topics
    cycle evenly and never repeat on consecutive days. The drill index
    uses a stride coprime with the bank size, so the drill is usually a
    *different* topic than the reading -- variety without randomness.
    Same date in, same picks out: stable for the whole shift.
    """
    n = len(TOPICS)
    ordinal = day.toordinal()
    topic = TOPICS[ordinal % n]
    stride = 7 if n % 7 else 5
    drill = TOPICS[(ordinal * stride + 3) % n]
    if drill["id"] == topic["id"]:
        drill = TOPICS[(ordinal * stride + 4) % n]
    return topic, drill


# --------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------

def _wrap(text, width=76, indent="  "):
    """Simple word wrap so output reads well in any terminal."""
    words, lines, current = text.split(), [], ""
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return "\n".join(indent + line for line in lines)


def format_topic(topic, heading):
    lines = [heading, f"  {topic['title']}  ({topic['category']})", ""]
    for point in topic["points"]:
        lines.append(_wrap(f"- {point}"))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_briefing(day=None):
    day = day or dt.date.today()
    topic, drill = daily_picks(day)
    out = [
        "=" * 64,
        f"SHIFTREADY BRIEFING -- {day.strftime('%A, %B %d, %Y')}",
        "=" * 64,
        "",
        format_topic(topic, "TODAY'S SAFETY TOPIC"),
        "",
        "FIVE-MINUTE DRILL",
        f"  {drill['title']}",
        _wrap(drill["drill"]),
        "",
        "CLOSE WITH THIS QUESTION",
        _wrap(drill["prompt"]),
        "",
        DISCLAIMER,
    ]
    return "\n".join(out)


def record_drill(data_dir, day, topic, notes, source="manual"):
    entry = {
        "date": day.isoformat(),
        "topic_id": topic["id"],
        "topic": topic["title"],
        "crew_notes": notes or "",
        "source": source,
    }
    storage.append_entry(data_dir, entry)
    return entry


def cmd_drill(data_dir, notes="", day=None, topic_id=None):
    day = day or dt.date.today()
    if topic_id:
        topic = BY_ID.get(topic_id)
        if topic is None:
            valid = ", ".join(sorted(BY_ID))
            return f"Unknown topic id '{topic_id}'. Known ids: {valid}"
    else:
        _, topic = daily_picks(day)
    entry = record_drill(data_dir, day, topic, notes)
    return (
        f"Drill logged for {entry['date']}: {entry['topic']}\n"
        f"  Notes: {entry['crew_notes'] or '(none)'}\n"
        f"  {DISCLAIMER}"
    )


def cmd_log(data_dir, limit=10):
    entries = storage.load_log(data_dir)
    if not entries:
        return "No drills logged yet. Run `drill` after today's five-minute drill."
    lines = [f"DRILL LOG -- last {min(limit, len(entries))} of {len(entries)} entries"]
    for entry in entries[-limit:]:
        notes = f" -- {entry['crew_notes']}" if entry.get("crew_notes") else ""
        lines.append(f"  {entry['date']}  {entry['topic']}{notes}")
    return "\n".join(lines)


def build_summary(data_dir, today=None):
    """One-page roll-up: coverage, this week's work, and 30+ day gaps."""
    today = today or dt.date.today()
    entries = storage.load_log(data_dir)
    last_done = {}
    for entry in entries:
        try:
            when = dt.date.fromisoformat(entry["date"])
        except (KeyError, ValueError):
            continue
        if entry["topic_id"] not in last_done or when > last_done[entry["topic_id"]]:
            last_done[entry["topic_id"]] = when

    week_start = today - dt.timedelta(days=6)
    this_week = [
        e for e in entries
        if _parse_date(e) and week_start <= _parse_date(e) <= today
    ]

    gaps = []
    for topic in TOPICS:
        last = last_done.get(topic["id"])
        if last is None:
            gaps.append((topic, None))
        elif (today - last).days >= GAP_DAYS:
            gaps.append((topic, last))

    lines = [
        "=" * 64,
        f"SHIFTREADY WEEKLY SUMMARY -- week ending {today.isoformat()}",
        "=" * 64,
        f"Total drills logged: {len(entries)}   "
        f"Topics covered all-time: {len(last_done)} of {len(TOPICS)}",
        "",
        f"THIS WEEK ({len(this_week)} drill(s)):",
    ]
    if this_week:
        for e in this_week:
            lines.append(f"  {e['date']}  {e['topic']}")
    else:
        lines.append("  (none logged -- today's briefing is a good start)")

    lines += ["", f"COVERAGE GAPS -- untouched for {GAP_DAYS}+ days:"]
    if gaps:
        for topic, last in gaps:
            when = "never covered" if last is None else f"last done {last.isoformat()}"
            lines.append(f"  * {topic['title']} ({when})")
    else:
        lines.append("  None. Full rotation is current.")

    lines += [
        "",
        "SUGGESTED NEXT DRILL (oldest gap first): "
        + (gaps[0][0]["title"] if gaps else daily_picks(today)[1]["title"]),
        "",
        DISCLAIMER,
    ]
    return "\n".join(lines)


def _parse_date(entry):
    try:
        return dt.date.fromisoformat(entry["date"])
    except (KeyError, ValueError, TypeError):
        return None


def cmd_summary(data_dir, today=None):
    text = build_summary(data_dir, today)
    # Keep a copy beside the log -- in the Box folder when connected.
    stamp = (today or dt.date.today()).isoformat()
    (data_dir / f"summary-{stamp}.txt").write_text(text + "\n", encoding="utf-8")
    return text


def ask(query):
    """Keyword lookup over the content bank.

    Scores topics by how many query words hit the title, keywords, or
    points (title/keyword hits weigh more), returns the best matches.
    """
    words = [w.strip(".,?!").lower() for w in query.split() if w.strip()]
    if not words:
        return "Ask about a topic -- try: ladder, SCBA, hose, mayday, rehab..."
    scored = []
    for topic in TOPICS:
        title = topic["title"].lower()
        keys = " ".join(topic["keywords"]).lower()
        body = " ".join(topic["points"]).lower()
        score = 0
        for word in words:
            # Word-boundary matching, so "air" finds air management
            # but not "stair chair", and "hose" finds hose lines.
            boundary = re.compile(r"\b" + re.escape(word))
            if boundary.search(title):
                score += 3
            if any(word == k or boundary.search(k) for k in topic["keywords"]):
                score += 3
            if boundary.search(keys):
                score += 2
            if boundary.search(body):
                score += 1
        if score:
            scored.append((score, topic))
    if not scored:
        return (
            f"No match for '{query}'. Covered areas: "
            + ", ".join(sorted({t['category'] for t in TOPICS}))
            + ". Try a tool or task name, e.g. 'ladder' or 'hose'."
        )
    scored.sort(key=lambda pair: -pair[0])
    out = []
    for _, topic in scored[:3]:
        out.append(format_topic(topic, "MATCH"))
        out.append(f"  Drill: {topic['drill']}")
        out.append("")
    out.append(DISCLAIMER)
    return "\n".join(out)


# --------------------------------------------------------------------------
# Scripted demo (contest walkthrough; uses an isolated throwaway log)
# --------------------------------------------------------------------------

def run_demo():
    today = dt.date.today()
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp)
        bar = "#" * 64
        print(bar)
        print("# ShiftReady -- scripted demo (isolated demo log, nothing saved)")
        print(f"# {AUTHOR_LINE}")
        print(bar)

        print("\n--- 1. Daily shift briefing -------------------------------\n")
        print(cmd_briefing(today))

        print("\n--- 2. Ask the content bank -------------------------------\n")
        for question in ("ladder", "SCBA air", "hose"):
            print(f">>> ask {question}")
            print(ask(question))
            print()

        print("--- 3. Log completed drills -------------------------------\n")
        # Seed a small history so the summary has something to roll up:
        # a drill three days ago, one 40 days ago (creates a gap story).
        _, drill_today = daily_picks(today)
        print(cmd_drill(data_dir, notes="Crew of 4, station bay", day=today))
        radio = BY_ID["radio-discipline"]
        print(cmd_drill(data_dir, notes="All members gave a practice report",
                        day=today - dt.timedelta(days=3), topic_id=radio["id"]))
        ladder = BY_ID["ladder-safety"]
        print(cmd_drill(data_dir, notes="Two-person raise, training wall",
                        day=today - dt.timedelta(days=40), topic_id=ladder["id"]))

        print("\n--- 4. The drill log --------------------------------------\n")
        print(cmd_log(data_dir))

        print("\n--- 5. Weekly summary (gaps surface automatically) --------\n")
        print(cmd_summary(data_dir, today))

        print("\nDemo complete. Storage note: with BOX_PATH set to a Box-")
        print("connector folder, the same log and summary files sync to Box;")
        print("without it, they live in the local data/ folder. Either way:")
        print("no network calls, no API keys, $0 runtime.")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="shiftready",
        description="ShiftReady -- a personal training agent for a firefighter/EMT.",
    )
    parser.add_argument("--demo", action="store_true",
                        help="run the scripted end-to-end demo and exit")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("briefing", help="today's safety topic and five-minute drill")

    p_drill = sub.add_parser("drill", help="log a completed drill")
    p_drill.add_argument("--notes", default="", help="crew notes for the log")
    p_drill.add_argument("--topic", default=None,
                         help="topic id to log (default: today's drill pick)")
    p_drill.add_argument("--date", default=None,
                         help="ISO date YYYY-MM-DD (default: today)")

    p_log = sub.add_parser("log", help="show recent drill log entries")
    p_log.add_argument("--limit", type=int, default=10)

    sub.add_parser("summary", help="weekly summary with coverage gaps")

    p_ask = sub.add_parser("ask", help="keyword lookup over the content bank")
    p_ask.add_argument("query", nargs="+", help="keywords, e.g. ask ladder safety")

    args = parser.parse_args(argv)

    if args.demo:
        run_demo()
        return 0

    data_dir = storage.resolve_data_dir()

    if args.command == "briefing":
        print(cmd_briefing())
    elif args.command == "drill":
        day = dt.date.fromisoformat(args.date) if args.date else None
        print(cmd_drill(data_dir, notes=args.notes, day=day, topic_id=args.topic))
    elif args.command == "log":
        print(cmd_log(data_dir, limit=args.limit))
    elif args.command == "summary":
        print(cmd_summary(data_dir))
    elif args.command == "ask":
        print(ask(" ".join(args.query)))
    else:
        parser.print_help()
        print(f"\nData folder: {data_dir} "
              f"({'Box connector' if storage.using_connector() else 'local fallback'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
