
import streamlit as st
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

st.set_page_config(
    page_title="SportyClaw AI",
    page_icon="🐾",
    layout="wide"
)

st.title("🐾 SPORTYCLAW AI")
st.caption("Sports statistics, match analysis and score projections")

LAGOS = ZoneInfo("Africa/Lagos")
ESPN = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_V2 = "https://site.api.espn.com/apis/v2/sports"

COMPETITIONS = {
    "Premier League": "soccer/eng.1",
    "La Liga": "soccer/esp.1",
    "Bundesliga": "soccer/ger.1",
    "Serie A": "soccer/ita.1",
    "Ligue 1": "soccer/fra.1",
    "NBA": "basketball/nba",
    "NCAA Basketball": "basketball/mens-college-basketball",
    "NHL": "hockey/nhl"
}

BASKETBALL = ["NBA", "NCAA Basketball"]

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "SportyClawAI/1.0"
})


# =====================================================
# HELPERS
# =====================================================

def get_json(url, params=None, timeout=12):
    try:
        response = SESSION.get(
            url,
            params=params,
            timeout=timeout
        )
        response.raise_for_status()
        return response.json(), None
    except Exception as error:
        return None, str(error)


def parse_date(value):
    if not value:
        return None

    try:
        dt = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(LAGOS)

    except Exception:
        return None


def event_status(event):
    status = (
        event.get("status", {})
        .get("type", {})
        .get("name", "")
        .lower()
    )

    completed = (
        event.get("status", {})
        .get("type", {})
        .get("completed", False)
    )

    if completed or "final" in status:
        return "Finished"

    if "progress" in status:
        return "Live"

    if "scheduled" in status or "pre" in status:
        return "Upcoming"

    return status.title() if status else "Unknown"


def extract_event(event, competition_name):
    try:
        competitions = event.get("competitions", [])

        if not competitions:
            return None

        comp = competitions[0]
        competitors = comp.get("competitors", [])

        home = None
        away = None

        for team in competitors:
            if team.get("homeAway") == "home":
                home = team
            elif team.get("homeAway") == "away":
                away = team

        if not home or not away:
            return None

        home_team = home.get("team", {})
        away_team = away.get("team", {})

        home_score = home.get("score")
        away_score = away.get("score")

        try:
            home_score = (
                float(home_score)
                if home_score is not None else None
            )
            away_score = (
                float(away_score)
                if away_score is not None else None
            )
        except Exception:
            home_score = None
            away_score = None

        venue = comp.get(
            "venue", {}
        ).get("fullName", "Not supplied")

        return {
            "ID": str(event.get("id", "")),
            "Sport": competition_name,
            "Competition": competition_name,
            "Date": parse_date(event.get("date")),
            "Home": home_team.get("displayName", "Home"),
            "Away": away_team.get("displayName", "Away"),
            "Home ID": str(home_team.get("id", "")),
            "Away ID": str(away_team.get("id", "")),
            "Home Score": home_score,
            "Away Score": away_score,
            "Status": event_status(event),
            "Venue": venue
        }

    except Exception:
        return None


# =====================================================
# FIXTURE DATA
# =====================================================

@st.cache_data(ttl=300, show_spinner=False)
def get_competition_matches(name, path):
    now = datetime.now(timezone.utc)

    start = now - timedelta(days=2)
    end = now + timedelta(days=10)

    params = {
        "dates": (
            start.strftime("%Y%m%d")
            + "-"
            + end.strftime("%Y%m%d")
        ),
        "limit": 500
    }

    if name == "NCAA Basketball":
        params["groups"] = "50"

    url = f"{ESPN}/{path}/scoreboard"

    data, error = get_json(url, params)

    if error or not data:
        return [], error or "No response"

    matches = []

    for event in data.get("events", []):
        match = extract_event(event, name)

        if match:
            matches.append(match)

    return matches, None


@st.cache_data(ttl=1800, show_spinner=False)
def get_all_matches():
    all_matches = []
    feed_status = {}

    with ThreadPoolExecutor(max_workers=6) as executor:
        jobs = {
            executor.submit(
                get_competition_matches,
                name,
                path
            ): name
            for name, path in COMPETITIONS.items()
        }

        for job in as_completed(jobs):
            name = jobs[job]

            try:
                matches, error = job.result()
                all_matches.extend(matches)

                feed_status[name] = {
                    "status": (
                        "Working" if matches
                        else "No matches returned"
                    ),
                    "matches": len(matches),
                    "error": error
                }

            except Exception as error:
                feed_status[name] = {
                    "status": "Failed",
                    "matches": 0,
                    "error": str(error)
                }

    return all_matches, feed_status


# =====================================================
# BASKETBALL HISTORICAL DATA
# =====================================================

@st.cache_data(ttl=1800, show_spinner=False)
def get_basketball_history(name):
    path = COMPETITIONS[name]

    now = datetime.now(timezone.utc)
    start = now - timedelta(days=180)
    end = now

    date_ranges = []
    cursor = start

    while cursor < end:
        chunk_end = min(
            cursor + timedelta(days=29),
            end
        )

        date_ranges.append((
            cursor.strftime("%Y%m%d"),
            chunk_end.strftime("%Y%m%d")
        ))

        cursor = chunk_end + timedelta(days=1)

    def fetch_range(date_range):
        first, last = date_range

        params = {
            "dates": f"{first}-{last}",
            "limit": 500
        }

        if name == "NCAA Basketball":
            params["groups"] = "50"

        url = f"{ESPN}/{path}/scoreboard"

        data, error = get_json(
            url,
            params,
            timeout=15
        )

        if error or not data:
            return []

        found = []

        for event in data.get("events", []):
            match = extract_event(event, name)

            if not match:
                continue

            if match["Status"] != "Finished":
                continue

            if (
                match["Home Score"] is None
                or match["Away Score"] is None
            ):
                continue

            found.append(match)

        return found

    results = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        jobs = [
            executor.submit(fetch_range, date_range)
            for date_range in date_ranges
        ]

        for job in as_completed(jobs):
            try:
                results.extend(job.result())
            except Exception:
                pass

    unique = {}

    for match in results:
        unique[match["ID"]] = match

    return list(unique.values())


def team_history_stats(history, team_id):
    games = []

    for match in history:
        if match["Home ID"] == team_id:
            scored = match["Home Score"]
            allowed = match["Away Score"]

        elif match["Away ID"] == team_id:
            scored = match["Away Score"]
            allowed = match["Home Score"]

        else:
            continue

        if scored is None or allowed is None:
            continue

        games.append({
            "scored": scored,
            "allowed": allowed,
            "date": match["Date"]
        })

    games.sort(
        key=lambda x: (
            x["date"] or datetime.min.replace(tzinfo=LAGOS)
        ),
        reverse=True
    )

    if not games:
        return None

    recent = games[:5]

    return {
        "games": len(games),
        "season_scored": np.mean([
            x["scored"] for x in games
        ]),
        "season_allowed": np.mean([
            x["allowed"] for x in games
        ]),
        "recent_scored": np.mean([
            x["scored"] for x in recent
        ]),
        "recent_allowed": np.mean([
            x["allowed"] for x in recent
        ]),
        "recent_count": len(recent)
    }


def calculate_basketball_projection(
    name,
    match,
    history
):
    home = team_history_stats(
        history,
        match["Home ID"]
    )

    away = team_history_stats(
        history,
        match["Away ID"]
    )

    if not home or not away:
        return None, (
            "Historical results were not available "
            "for both teams."
        )

    if home["games"] < 3 or away["games"] < 3:
        return None, (
            "At least 3 completed games per team are required."
        )

    home_attack = (
        0.65 * home["season_scored"]
        + 0.35 * home["recent_scored"]
    )

    away_attack = (
        0.65 * away["season_scored"]
        + 0.35 * away["recent_scored"]
    )

    home_defence = (
        0.65 * home["season_allowed"]
        + 0.35 * home["recent_allowed"]
    )

    away_defence = (
        0.65 * away["season_allowed"]
        + 0.35 * away["recent_allowed"]
    )

    home_expected = (
        home_attack + away_defence
    ) / 2

    away_expected = (
        away_attack + home_defence
    ) / 2

    home_advantage = (
        1.5 if name == "NBA" else 2.0
    )

    home_expected += home_advantage

    return {
        "home_score": round(home_expected),
        "away_score": round(away_expected),
        "home_stats": home,
        "away_stats": away
    }, None


# =====================================================
# MATCH SUMMARY
# =====================================================

@st.cache_data(ttl=600, show_spinner=False)
def get_match_summary(competition, event_id):
    path = COMPETITIONS.get(competition)

    if not path:
        return None, "Competition unavailable."

    url = f"{ESPN}/{path}/summary"

    data, error = get_json(
        url,
        {"event": event_id},
        timeout=10
    )

    return data, error


def show_match_details(match):
    st.subheader(
        f"{match['Home']} vs {match['Away']}"
    )

    st.write(f"**Competition:** {match['Competition']}")
    st.write(f"**Status:** {match['Status']}")
    st.write(f"**Venue:** {match['Venue']}")

    if match["Date"]:
        st.write(
            "**Date:** "
            + match["Date"].strftime(
                "%d %B %Y, %I:%M %p"
            )
            + " Nigeria time"
        )

    if match["Home Score"] is not None:
        st.subheader(
            f"{match['Home Score']:g} - "
            f"{match['Away Score']:g}"
        )

    if st.button(
        "Load detailed match summary",
        key=f"summary_{match['ID']}"
    ):
        with st.spinner("Loading match information..."):
            data, error = get_match_summary(
                match["Competition"],
                match["ID"]
            )

        if error:
            st.warning(
                f"Detailed summary unavailable: {error}"
            )

        elif not data:
            st.warning("No summary returned.")

        else:
            sections = [
                "gameInfo",
                "boxscore",
                "leaders",
                "scoringPlays",
                "statistics",
                "plays"
            ]

            shown = False

            for section in sections:
                if data.get(section):
                    st.markdown(
                        f"### {section.title()}"
                    )
                    st.json(data[section])
                    shown = True

            if not shown:
                st.info(
                    "No detailed statistics were supplied "
                    "by the data provider."
                )


# =====================================================
# MATCH CARDS
# =====================================================

def show_matches(matches):
    if not matches:
        st.info("No matches found.")
        return

    for match in matches:
        with st.container(border=True):
            st.markdown(
                f"### {match['Home']} vs {match['Away']}"
            )

            col1, col2, col3 = st.columns(3)

            col1.write(f"**{match['Competition']}**")
            col2.write(f"**{match['Status']}**")

            if match["Home Score"] is not None:
                col3.write(
                    f"**{match['Home Score']:g} - "
                    f"{match['Away Score']:g}**"
                )
            else:
                col3.write("Score pending")

            if match["Date"]:
                st.caption(
                    match["Date"].strftime(
                        "%d %b %Y • %I:%M %p Nigeria time"
                    )
                )


# =====================================================
# STANDINGS
# =====================================================

@st.cache_data(ttl=1800, show_spinner=False)
def get_standings(name):
    path = COMPETITIONS[name]
    url = f"{ESPN_V2}/{path}/standings"

    data, error = get_json(url, timeout=12)

    if error or not data:
        return None

    rows = []

    def scan(node):
        if isinstance(node, dict):
            if (
                "standings" in node
                and isinstance(node["standings"], dict)
            ):
                entries = node["standings"].get(
                    "entries", []
                )

                for entry in entries:
                    team = entry.get("team", {})
                    stats = {}

                    for item in entry.get("stats", []):
                        stats[item.get("name", "")] = (
                            item.get("displayValue")
                        )

                    rows.append({
                        "Team": team.get(
                            "displayName", "Unknown"
                        ),
                        "Wins": stats.get("wins", ""),
                        "Losses": stats.get("losses", ""),
                        "Points": stats.get("points", ""),
                        "Played": stats.get("gamesPlayed", "")
                    })

            for value in node.values():
                scan(value)

        elif isinstance(node, list):
            for value in node:
                scan(value)

    scan(data)

    if rows:
        return pd.DataFrame(rows).drop_duplicates()

    return None
    
# =====================================================
# LOAD DATA
# =====================================================

with st.spinner("Loading competition feeds..."):
    all_matches, feed_status = get_all_matches()

if all_matches:
    df = pd.DataFrame(all_matches)
else:
    df = pd.DataFrame()


# =====================================================
# SIDEBAR NAVIGATION
# =====================================================

st.sidebar.title("🐾 Navigation")

page = st.sidebar.radio(
    "Select page",
    [
        "Dashboard",
        "Upcoming Matches",
        "Live Matches",
        "Results",
        "Match Details",
        "Team Analysis",
        "Basketball Score Model",
        "League Tables",
        "Statistics",
        "Daily Analysis",
        "Feed Health"
    ]
)

competition_filter = st.sidebar.multiselect(
    "Competition filter",
    list(COMPETITIONS.keys()),
    default=list(COMPETITIONS.keys())
)

if all_matches:
    df = pd.DataFrame(all_matches)
else:
    df = pd.DataFrame(columns=[
        "ID",
        "Sport",
        "Competition",
        "Date",
        "Home",
        "Away",
        "Home ID",
        "Away ID",
        "Home Score",
        "Away Score",
        "Status",
        "Venue"
    ])


# =====================================================
# DASHBOARD
# =====================================================

if page == "Dashboard":
    st.header("Dashboard")

    if filtered.empty:
        st.warning("No competition matches were returned.")

    else:
        total = len(filtered)

        live_count = len(
            filtered[
                filtered["Status"] == "Live"
            ]
        )

        upcoming_count = len(
            filtered[
                filtered["Status"] == "Upcoming"
            ]
        )

        finished_count = len(
            filtered[
                filtered["Status"] == "Finished"
            ]
        )

        a, b, c, d = st.columns(4)

        a.metric("Matches loaded", total)
        b.metric("Live", live_count)
        c.metric("Upcoming", upcoming_count)
        d.metric("Finished", finished_count)

        st.subheader("Latest available matches")

        show_matches(
            filtered.sort_values(
                "Date",
                ascending=False,
                na_position="last"
            ).head(12).to_dict("records")
        )


# =====================================================
# UPCOMING MATCHES
# =====================================================

elif page == "Upcoming Matches":
    st.header("Upcoming Matches")

    upcoming = filtered[
        filtered["Status"] == "Upcoming"
    ]

    if not upcoming.empty:
        upcoming = upcoming.sort_values("Date")

    show_matches(
        upcoming.to_dict("records")
    )


# =====================================================
# LIVE MATCHES
# =====================================================

elif page == "Live Matches":
    st.header("Live Matches")

    live = filtered[
        filtered["Status"] == "Live"
    ]

    show_matches(
        live.to_dict("records")
    )


# =====================================================
# RESULTS
# =====================================================

elif page == "Results":
    st.header("Completed Results")

    results = filtered[
        filtered["Status"] == "Finished"
    ]

    if not results.empty:
        results = results.sort_values(
            "Date",
            ascending=False
        )

    show_matches(
        results.to_dict("records")
    )


# =====================================================
# MATCH DETAILS
# =====================================================

elif page == "Match Details":
    st.header("Match Details")

    if filtered.empty:
        st.info("No matches available.")

    else:
        options = {
            (
                f"{m['Competition']} | "
                f"{m['Home']} vs {m['Away']} | "
                f"{m['Status']}"
            ): m
            for m in filtered.to_dict("records")
        }

        selected = st.selectbox(
            "Choose a match",
            list(options.keys())
        )

        show_match_details(
            options[selected]
        )


# =====================================================
# TEAM ANALYSIS
# =====================================================

elif page == "Team Analysis":
    st.header("Team Analysis")

    if filtered.empty:
        st.info("No match data available.")

    else:
        teams = sorted(
            set(filtered["Home"].dropna())
            | set(filtered["Away"].dropna())
        )

        team = st.selectbox(
            "Select team",
            teams
        )

        team_games = filtered[
            (filtered["Home"] == team)
            | (filtered["Away"] == team)
        ].copy()

        completed = team_games[
            team_games["Status"] == "Finished"
        ].copy()

        st.metric(
            "Matches in current feed",
            len(team_games)
        )

        st.metric(
            "Completed matches",
            len(completed)
        )

        if not completed.empty:
            scored = []
            conceded = []

            for _, match in completed.iterrows():
                if match["Home"] == team:
                    scored.append(match["Home Score"])
                    conceded.append(match["Away Score"])

                else:
                    scored.append(match["Away Score"])
                    conceded.append(match["Home Score"])

            valid = [
                (x, y)
                for x, y in zip(scored, conceded)
                if pd.notna(x) and pd.notna(y)
            ]

            if valid:
                st.metric(
                    "Average scored",
                    round(
                        np.mean([x[0] for x in valid]),
                        2
                    )
                )

                st.metric(
                    "Average conceded",
                    round(
                        np.mean([x[1] for x in valid]),
                        2
                    )
                )

        st.subheader("Recent matches")

        show_matches(
            team_games.sort_values(
                "Date",
                ascending=False
            ).head(15).to_dict("records")
        )


# =====================================================
# BASKETBALL SCORE MODEL
# =====================================================

elif page == "Basketball Score Model":
    st.header("🏀 Basketball Score Model")

    st.write(
        "Uses completed ESPN games to estimate scores "
        "from season and recent scoring averages."
    )

    league = st.selectbox(
        "Choose basketball competition",
        BASKETBALL
    )

    basketball_matches = [
        match
        for match in all_matches
        if (
            match["Competition"] == league
            and match["Status"] == "Upcoming"
        )
    ]

    if not basketball_matches:
        st.warning(
            "No upcoming matches were returned for this "
            "competition. Check the fixtures page or try again."
        )

    else:
        basketball_matches.sort(
            key=lambda x: (
                x["Date"]
                or datetime.max.replace(tzinfo=LAGOS)
            )
        )

        choices = {
            (
                f"{m['Home']} vs {m['Away']} — "
                + (
                    m["Date"].strftime("%d %b %I:%M %p")
                    if m["Date"]
                    else "Date unavailable"
                )
            ): m
            for m in basketball_matches
        }

        selected_name = st.selectbox(
            "Select upcoming match",
            list(choices.keys())
        )

        selected_match = choices[selected_name]

        if st.button(
            "Calculate expected score",
            type="primary"
        ):
            with st.spinner(
                f"Retrieving historical {league} results..."
            ):
                history = get_basketball_history(league)

            st.write(
                "Completed historical games retrieved: "
                f"**{len(history)}**"
            )

            projection, error = calculate_basketball_projection(
                league,
                selected_match,
                history
            )

            if error:
                st.warning(error)

                st.info(
                    "The model will not invent a score "
                    "when historical team data is missing."
                )

            else:
                home_stats = projection["home_stats"]
                away_stats = projection["away_stats"]

                st.subheader("Expected score")

                a, b = st.columns(2)

                a.metric(
                    selected_match["Home"],
                    projection["home_score"]
                )

                b.metric(
                    selected_match["Away"],
                    projection["away_score"]
                )

                st.caption(
                    "These are statistical estimates, "
                    "not guaranteed results."
                )

                st.subheader("Home team statistics")

                st.write(
                    f"Completed games: {home_stats['games']}"
                )

                st.write(
                    "Season scoring average: "
                    f"{home_stats['season_scored']:.2f}"
                )

                st.write(
                    "Season points allowed: "
                    f"{home_stats['season_allowed']:.2f}"
                )

                st.write(
                    f"Last {home_stats['recent_count']} games "
                    "scoring average: "
                    f"{home_stats['recent_scored']:.2f}"
                )

                st.write(
                    "Recent points allowed: "
                    f"{home_stats['recent_allowed']:.2f}"
                )

                st.subheader("Away team statistics")

                st.write(
                    f"Completed games: {away_stats['games']}"
                )

                st.write(
                    "Season scoring average: "
                    f"{away_stats['season_scored']:.2f}"
                )

                st.write(
                    "Season points allowed: "
                    f"{away_stats['season_allowed']:.2f}"
                )

                st.write(
                    f"Last {away_stats['recent_count']} games "
                    "scoring average: "
                    f"{away_stats['recent_scored']:.2f}"
                )

                st.write(
                    "Recent points allowed: "
                    f"{away_stats['recent_allowed']:.2f}"
                )
                
# =====================================================
# LEAGUE TABLES
# =====================================================

elif page == "League Tables":
    st.header("League Tables")

    league = st.selectbox(
        "Select competition",
        list(COMPETITIONS.keys())
    )

    with st.spinner("Loading standings..."):
        table = get_standings(league)

    if table is None or table.empty:
        st.warning(
            "Standings are not available from this feed right now."
        )

    else:
        st.dataframe(
            table,
            use_container_width=True,
            hide_index=True
        )


# =====================================================
# STATISTICS
# =====================================================

elif page == "Statistics":
    st.header("Competition Statistics")

    if filtered.empty:
        st.info("No statistics available.")

    else:
        st.subheader("Matches by competition")

        counts = (
            filtered.groupby("Competition")
            .size()
            .reset_index(name="Matches")
        )

        st.bar_chart(
            counts.set_index("Competition")
        )

        st.subheader("Match status distribution")

        statuses = (
            filtered.groupby("Status")
            .size()
            .reset_index(name="Matches")
        )

        st.bar_chart(
            statuses.set_index("Status")
        )

        st.subheader("Available match data")

        st.dataframe(
            filtered[
                [
                    "Competition",
                    "Home",
                    "Away",
                    "Home Score",
                    "Away Score",
                    "Status"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )


# =====================================================
# DAILY ANALYSIS
# =====================================================

elif page == "Daily Analysis":
    st.header("Daily Analysis")

    today = datetime.now(LAGOS).date()

    if filtered.empty:
        st.info("No match data available.")

    else:
        daily = filtered[
            filtered["Date"].apply(
                lambda x: (
                    x.date() == today if x else False
                )
            )
        ]

        st.write(
            f"Matches listed for "
            f"{today.strftime('%d %B %Y')}: "
            f"**{len(daily)}**"
        )

        show_matches(
            daily.to_dict("records")
        )


# =====================================================
# FEED HEALTH
# =====================================================

elif page == "Feed Health":
    st.header("Feed Health")

    st.write(
        "This page reports whether each ESPN competition "
        "feed returned match data during the latest refresh."
    )

    health_rows = []

    for name, info in feed_status.items():
        health_rows.append({
            "Competition": name,
            "Feed status": info["status"],
            "Matches returned": info["matches"],
            "Error": info["error"] or ""
        })

    if health_rows:
        st.dataframe(
            pd.DataFrame(health_rows),
            use_container_width=True,
            hide_index=True
        )

    st.subheader("Basketball historical feed")

    st.write(
        "NBA and NCAA historical results are retrieved "
        "separately when the score model is run."
    )

    st.info(
        "ITF tennis is not connected in this version because "
        "a verified working ITF endpoint and API credentials "
        "are not configured. No ITF results are fabricated."
    )


# =====================================================
# FOOTER
# =====================================================

st.divider()

st.caption(
    "SportyClaw AI | Statistical analysis only | "
    "Data availability depends on the source provider."
)
