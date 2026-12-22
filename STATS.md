# Public telemetry pipeline

Generated files: assets/github-stats.json, assets/stats.svg, assets/stats-mobile.svg, assets/activity.svg, assets/activity-mobile.svg.

Initial staging is unmeasured, not simulated. Run the "Refresh public profile telemetry" workflow manually after publication; it also runs daily at 03:17 UTC. GitHub may disable scheduled workflows in inactive public repositories, so the date is shown. No PAT, package installation, or outside widget service is required. Public REST API requests are unauthenticated. The repository-scoped GitHub Actions token is used only for the public repository's GraphQL calendar and checkout/push. The job skips private repositories. It never outputs token material. On insufficient GraphQL permissions or restricted contributions, it falls back to public events when no verified calendar can be retained. No private contribution counts are stored, and the calendar is accepted only when GitHub reports zero restricted contributions and the full distinct-date sum matches.

Repository count: enumerated public repos owned by the profile, including forks. Stars received: sum of those repositories' stargazer counts (not stars awarded by the profile). Public calendar: GitHub's non-restricted contribution calendar, not commit count. Public-events fallback: count and chart of observed public API events from the past 90 UTC days; API feed may expose at most 300 recent events and is not a full activity history. Blank event cells are unknown, not zero. Mobile calendar shows latest 26 weeks, but headline total is the complete verified calendar period.

If an API request fails, previously verified data remains with its original verification date. Successful verification refreshes the date even if counts are identical. Same-date identical data generates no commit. The workflow runs offline fixture tests first, then commits only the generated assets if changed. No actual network calls during fixture tests.

Local validation:
    python -m unittest discover -s tests -p test_profile_stats.py
    python scripts/update_stats.py --render-only

Official docs:
- https://docs.github.com/en/graphql/reference/users
- https://docs.github.com/en/rest/activity/events
- https://docs.github.com/en/rest/repos/repos
- https://docs.github.com/en/actions/concepts/security/github_token
- https://github.com/actions/checkout/releases/tag/v4.2.2

