# ShiftReady

A personal training-readiness agent for a firefighter/EMT, built for **Hack-mas 2026** (Fly.io Sprites).

ShiftReady lives on a Fly.io Sprite and uses the **GitHub connector** to publish its
own code and weekly training summaries - no API keys on the Sprite; the connector
gateway attaches the credential.

What it does:
- Daily briefing: one drill topic from a 28-topic public-safety training bank
- Drill logging with dates, so coverage gaps are computed, not guessed
- Weekly summary with a coverage-gap list (topics never covered, oldest first)
- Suggested next drill, oldest gap first

The agent itself is deterministic, standard-library-only Python: no network calls,
no API keys, $0 runtime. Data stays local unless a connector path is configured.

Training aid only - follow your department's SOPs.
