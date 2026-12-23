
import streamlit as st
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

# =====================================================
# SPORTYCLAW AI
# =====================================================

st.set_page_config(
    page_title="SportyClaw AI",
    page_icon="🐾",
    layout="wide"
)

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

st.title("🐾 SPORTYCLAW AI")
st.caption("Sports statistics and match analysis")


# =====================================================
# HTTP REQUESTS
# =====================================================

def get_json(url, params=None, timeout=12):
    try:
        response = requests.get(
            url,
            params=params,
            headers={"User-Agent": "SportyClawAI/1.0"},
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


# =====================================================
# MATCH STATUS
# =====================================================

def get_status(event):
    status = (
        event.get("status", {})
        .get("type", {})
    )

    name = status.get("name", "").lower()

    if status.get("completed") or "final" in name:
        return "Finished"

    if "progress" in name or "in progress" in name:
        return "Live"

    if "scheduled" in name or "pre" in name:
        return "Upcoming"

    return status.get("description", "Unknown")


# =====================================================
# EXTRACT MATCH INFORMATION
# =====================================================

def extract_event(event, competition):
    try:
        competitions = event.get("competitions", [])

        if not competitions:
            return None

        comp = competitions[0]
        competitors = comp.get("competitors", [])

        home = None
        away = None

        for item in competitors:
            if item.get("homeAway") == "home":
                home = item
            elif item.get("homeAway") == "away":
                away = item

        if home is None or away is None:
            return None

        home_team = home.get("team", {})
        away_team = away.get("team", {})

        def score_value(value):
            try:
                return float(value) if value is not None else None
            except (ValueError, TypeError):
                return None

        venue = comp.get("venue", {}).get(
            "fullName", "Not supplied"
        )

        return {
            "ID": str(event.get("id", "")),
            "Competition": competition,
            "Date": parse_date(event.get("date")),
            "Home": home_team.get("displayName", "Home"),
            "Away": away_team.get("displayName", "Away"),
            "Home ID": str(home_team.get("id", "")),
            "Away ID": str(away_team.get("id", "")),
            "Home Score": score_value(home.get("score")),
            "Away Score": score_value(away.get("score")),
            "Status": get_status(event),
            "Venue": venue
        }

    except Exception:
        return None


# =====================================================
# FIXTURE FEED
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
        return [], error or "No data returned"

    matches = []

    for event in data.get("events", []):
        match = extract_event(event, name)

        if match:
            matches.append(match)

    return matches, None


@st.cache_data(ttl=300, show_spinner=False)
def load_all_matches():
    matches = []
    health = {}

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
                found, error = job.result()
                matches.extend(found)

                health[name] = {
                    "status": "Working" if found else "No matches returned",
                    "count": len(found),
                    "error": error or ""
                }

            except Exception as error:
                health[name] = {
                    "status": "Failed",
                    "count": 0,
                    "error": str(error)
                }

    return matches, health


# =====================================================
# BASKETBALL HISTORICAL RESULTS
# =====================================================

@st.cache_data(ttl=1800, show_spinner=False)
def get_basketball_history(name):
    path = COMPETITIONS[name]

    now = datetime.now(timezone.utc)
    start = now - timedelta(days=180)

    ranges = []
    cursor = start

    while cursor < now:
        end = min(
            cursor + timedelta(days=29),
            now
        )

        ranges.append((
            cursor.strftime("%Y%m%d"),
            end.strftime("%Y%m%d")
        ))

        cursor = end + timedelta(days=1)

    def fetch_range(date_range):
        first, last = date_range

        params = {
            "dates": f"{first}-{last}",
            "limit": 500
        }

        if name == "NCAA Basketball":
            params["groups"] = "50"

        data, error = get_json(
            f"{ESPN}/{path}/scoreboard",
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
            executor.submit(fetch_range, item)
            for item in ranges
        ]

        for job in as_completed(jobs):
            try:
                results.extend(job.result())
            except Exception:
                pass

    unique = {
        match["ID"]: match
        for match in results
    }

    return list(unique.values())


# =====================================================
# TEAM STATISTICS AND SCORE MODEL
# =====================================================

def team_history_stats(history, team_id):
    games = []

    for match in history:
        if match["Home ID"] == team_id:
            scored = match["Home Score"]
            conceded = match["Away Score"]

        elif match["Away ID"] == team_id:
            scored = match["Away Score"]
            conceded = match["Home Score"]

        else:
            continue

        if scored is None or conceded is None:
            continue

        games.append({
            "scored": scored,
            "conceded": conceded,
            "date": match["Date"]
        })

    games.sort(
        key=lambda x: (
            x["date"]
            or datetime.min.replace(tzinfo=LAGOS)
        ),
        reverse=True
    )

    if not games:
        return None

    recent = games[:5]

    return {
        "games": len(games),
        "season_scored": float(np.mean([
            x["scored"] for x in games
        ])),
        "season_conceded": float(np.mean([
            x["conceded"] for x in games
        ])),
        "recent_scored": float(np.mean([
            x["scored"] for x in recent
        ])),
        "recent_conceded": float(np.mean([
            x["conceded"] for x in recent
        ])),
        "recent_count": len(recent)
    }


def calculate_projection(name, match, history):
    home = team_history_stats(
        history,
        match["Home ID"]
    )

    away = team_history_stats(
        history,
        match["Away ID"]
    )

    if home is None or away is None:
        return None, "Historical data is missing for one or both teams."

    if home["games"] < 3 or away["games"] < 3:
        return None, "At least 3 completed games per team are required."

    home_attack = (
        0.65 * home["season_scored"]
        + 0.35 * home["recent_scored"]
    )

    away_attack = (
        0.65 * away["season_scored"]
        + 0.35 * away["recent_scored"]
    )

    home_defence = (
        0.65 * home["season_conceded"]
        + 0.35 * home["recent_conceded"]
    )

    away_defence = (
        0.65 * away["season_conceded"]
        + 0.35 * away["recent_conceded"]
    )

    advantage = 1.5 if name == "NBA" else 2.0

    home_score = (
        (home_attack + away_defence) / 2
    ) + advantage

    away_score = (
        (away_attack + home_defence) / 2
    )

    return {
        "home_score": round(home_score),
        "away_score": round(away_score),
        "home_stats": home,
        "away_stats": away
    }, None


# =====================================================
# MATCH DETAILS AND DISPLAY
# =====================================================

@st.cache_data(ttl=600, show_spinner=False)
def get_match_summary(competition, event_id):
    path = COMPETITIONS[competition]

    return get_json(
        f"{ESPN}/{path}/summary",
        {"event": event_id},
        timeout=10
    )


def show_matches(matches):
    if not matches:
        st.info("No matches found.")
        return

    for match in matches:
        with st.container(border=True):
            st.markdown(
                f"### {match['Home']} vs {match['Away']}"
            )

            a, b, c = st.columns(3)

            a.write(match["Competition"])
            b.write(match["Status"])

            if match["Home Score"] is not None:
                c.write(
                    f"{match['Home Score']:g} - "
                    f"{match['Away Score']:g}"
                )
            else:
                c.write("Score pending")

            if match["Date"]:
                st.caption(
                    match["Date"].strftime(
                        "%d %b %Y • %I:%M %p Nigeria time"
                    )
                )


# =====================================================
# INITIAL DATA AND FILTERS
# IMPORTANT: filtered IS ALWAYS CREATED HERE
# =====================================================

with st.spinner("Loading sports data..."):
    all_matches, feed_health = load_all_matches()

COLUMNS = [
    "ID",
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
]

df = pd.DataFrame(
    all_matches,
    columns=COLUMNS
)

st.sidebar.title("🐾 Navigation")

page = st.sidebar.radio(
    "Choose page",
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

selected_competitions = st.sidebar.multiselect(
    "Competitions",
    list(COMPETITIONS.keys()),
    default=list(COMPETITIONS.keys())
)

filtered = df[
    df["Competition"].isin(selected_competitions)
].copy()


# =====================================================
# COMMON MATCH DETAILS
# =====================================================

def display_match_details(match):
    st.subheader(
        f"{match['Home']} vs {match['Away']}"
    )

    st.write(f"Competition: {match['Competition']}")
    st.write(f"Status: {match['Status']}")
    st.write(f"Venue: {match['Venue']}")

    if match["Date"]:
        st.write(
            match["Date"].strftime(
                "%d %B %Y, %I:%M %p Nigeria time"
            )
        )

    if match["Home Score"] is not None:
        st.subheader(
            f"{match['Home Score']:g} - "
            f"{match['Away Score']:g}"
        )

    if st.button(
        "Load detailed match summary",
        key=f"detail_{match['ID']}"
    ):
        with st.spinner("Loading summary..."):
            data, error = get_match_summary(
                match["Competition"],
                match["ID"]
            )

        if error:
            st.warning(f"Summary unavailable: {error}")

        elif data:
            shown = False

            for section in [
                "gameInfo",
                "boxscore",
                "leaders",
                "scoringPlays",
                "statistics"
            ]:
                if data.get(section):
                    st.markdown(f"#### {section.title()}")
                    st.json(data[section])
                    shown = True

            if not shown:
                st.info("No detailed statistics were supplied.")

        else:
            st.info("No summary returned.")
            
# =====================================================
# PART 2 — MAIN PAGES AND BASKETBALL SCORE MODEL
# =====================================================

def get_standings(competition):
    """Retrieve league standings from the ESPN API."""
    sport, league = competition.split("/", 1)

    urls = [
        f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard",
        f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/standings"
    ]

    for url in urls:
        try:
            data = get_json(url)
            if not data:
                continue

            standings = data.get("standings", {})
            entries = standings.get("entries", [])

            if not entries:
                groups = standings.get("groups", [])
                for group in groups:
                    entries.extend(group.get("standings", {}).get("entries", []))

            rows = []
            for entry in entries:
                team = entry.get("team", {})
                stats = {}

                for stat in entry.get("stats", []):
                    stats[stat.get("name", "")] = stat.get("displayValue", stat.get("value", ""))

                rows.append({
                    "Team": team.get("displayName", "Unknown"),
                    "Wins": stats.get("wins", ""),
                    "Losses": stats.get("losses", ""),
                    "Points": stats.get("points", ""),
                    "Win %": stats.get("winPercent", ""),
                    "Rank": stats.get("rank", "")
                })

            if rows:
                return pd.DataFrame(rows)

        except Exception:
            continue

    return pd.DataFrame()


def safe_number(value):
    try:
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def get_team_scoring_history(team, competition, matches):
    """Calculate scoring averages from completed matches in loaded data."""
    records = []

    for match in matches:
        if match.get("Competition") != competition:
            continue

        if match.get("Status") != "Finished":
            continue

        home = str(match.get("Home", ""))
        away = str(match.get("Away", ""))

        home_score = safe_number(match.get("Home Score"))
        away_score = safe_number(match.get("Away Score"))

        if home_score is None or away_score is None:
            continue

        if home.lower() == team.lower():
            records.append({
                "Scored": home_score,
                "Conceded": away_score
            })
        elif away.lower() == team.lower():
            records.append({
                "Scored": away_score,
                "Conceded": home_score
            })

    return pd.DataFrame(records)


# =====================================================
# DASHBOARD
# =====================================================

if page == "Dashboard":

    st.title("🐾 SportyClaw AI")
    st.caption("Sports statistics and match analysis dashboard")

    total_matches = len(filtered)
    upcoming_count = len(filtered[filtered["Status"] == "Upcoming"])
    live_count = len(filtered[filtered["Status"] == "Live"])
    finished_count = len(filtered[filtered["Status"] == "Finished"])

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Matches", total_matches)
    c2.metric("Upcoming", upcoming_count)
    c3.metric("Live", live_count)
    c4.metric("Finished", finished_count)

    st.divider()

    st.subheader("Live Matches")

    live = filtered[filtered["Status"] == "Live"]

    if live.empty:
        st.info("No live matches currently available.")
    else:
        show_matches(live)

    st.subheader("Upcoming Matches")

    upcoming = filtered[filtered["Status"] == "Upcoming"]

    if upcoming.empty:
        st.info("No upcoming matches currently available.")
    else:
        show_matches(upcoming.head(15))

    st.subheader("Competition Overview")

    if not filtered.empty:
        overview = filtered.groupby(
            "Competition"
        ).size().reset_index(name="Matches")

        st.dataframe(
            overview,
            use_container_width=True,
            hide_index=True
        )


# =====================================================
# UPCOMING MATCHES
# =====================================================

elif page == "Upcoming Matches":

    st.title("📅 Upcoming Matches")

    upcoming = filtered[
        filtered["Status"] == "Upcoming"
    ].copy()

    if upcoming.empty:
        st.info("No upcoming matches found for the selected competitions.")
    else:
        upcoming = upcoming.sort_values(
            "Date",
            ascending=True,
            na_position="last"
        )

        st.metric("Upcoming Matches", len(upcoming))
        show_matches(upcoming)


# =====================================================
# LIVE MATCHES
# =====================================================

elif page == "Live Matches":

    st.title("🔴 Live Matches")

    live = filtered[
        filtered["Status"] == "Live"
    ].copy()

    if live.empty:
        st.info("No live matches are currently available.")
    else:
        st.metric("Live Matches", len(live))
        show_matches(live)


# =====================================================
# RESULTS
# =====================================================

elif page == "Results":

    st.title("🏁 Completed Matches")

    results = filtered[
        filtered["Status"] == "Finished"
    ].copy()

    if results.empty:
        st.info("No completed matches found.")
    else:
        results = results.sort_values(
            "Date",
            ascending=False,
            na_position="last"
        )

        st.metric("Completed Matches", len(results))
        show_matches(results)


# =====================================================
# MATCH DETAILS
# =====================================================

elif page == "Match Details":

    st.title("📋 Detailed Match Summary")

    if filtered.empty:
        st.info("No matches available. Try selecting another competition.")
    else:
        options = []

        for index, match in filtered.iterrows():
            label = (
                f"{match.get('Home', 'Home')} vs "
                f"{match.get('Away', 'Away')} — "
                f"{match.get('Competition', '')}"
            )
            options.append((label, index))

        selected_label = st.selectbox(
            "Select a match",
            [item[0] for item in options]
        )

        selected_index = dict(options)[selected_label]
        selected_match = filtered.loc[selected_index]

        display_match_details(selected_match.to_dict())

        st.divider()

        st.subheader("Match Information")

        info1, info2 = st.columns(2)

        info1.write("**Competition:**")
        info1.write(selected_match.get("Competition", "Unavailable"))

        info2.write("**Status:**")
        info2.write(selected_match.get("Status", "Unavailable"))

        info1.write("**Date:**")
        info1.write(str(selected_match.get("Date", "Unavailable")))

        info2.write("**Venue:**")
        info2.write(selected_match.get("Venue", "Unavailable"))


# =====================================================
# TEAM ANALYSIS
# =====================================================

elif page == "Team Analysis":

    st.title("📊 Team Analysis")

    if filtered.empty:
        st.info("No team data available.")
    else:
        teams = sorted(set(
            filtered["Home"].dropna().astype(str).tolist()
            + filtered["Away"].dropna().astype(str).tolist()
        ))

        selected_team = st.selectbox(
            "Select a team",
            teams
        )

        team_matches = filtered[
            (filtered["Home"] == selected_team)
            | (filtered["Away"] == selected_team)
        ]

        st.subheader(selected_team)

        st.metric("Matches in selected competitions", len(team_matches))

        st.subheader("Recent Matches")

        if team_matches.empty:
            st.info("No matches found for this team.")
        else:
            show_matches(team_matches.tail(10))

        st.subheader("Scoring Statistics")

        completed = get_team_scoring_history(
            selected_team,
            team_matches.iloc[0]["Competition"],
            all_matches
        )

        if completed.empty:
            st.info("Not enough completed match data to calculate scoring averages.")
        else:
            a, b, c = st.columns(3)

            a.metric(
                "Matches analysed",
                len(completed)
            )

            b.metric(
                "Average scored",
                round(completed["Scored"].mean(), 2)
            )

            c.metric(
                "Average conceded",
                round(completed["Conceded"].mean(), 2)
            )

            st.dataframe(
                completed.tail(10),
                use_container_width=True,
                hide_index=True
            )


# =====================================================
# BASKETBALL SCORE MODEL
# =====================================================

elif page == "Basketball Score Model":

    st.title("🏀 Basketball Score Model")

    st.caption(
        "An educational projection based on available completed NBA "
        "and NCAA matches. Projections are estimates, not guaranteed scores."
    )

    basketball_competitions = [
        competition for competition in BASKETBALL
    ]

    selected_basketball = st.selectbox(
        "Select basketball competition",
        basketball_competitions
    )

    basketball_matches = [
        match for match in all_matches
        if match.get("Competition") == selected_basketball
        and match.get("Status") == "Upcoming"
    ]

    if not basketball_matches:
        st.warning(
            "No upcoming basketball matches are currently available "
            "for this competition."
        )
    else:

        match_labels = [
            f"{match.get('Home', 'Home')} vs {match.get('Away', 'Away')}"
            for match in basketball_matches
        ]

        selected_match_label = st.selectbox(
            "Choose a basketball match",
            match_labels
        )

        selected_match = basketball_matches[
            match_labels.index(selected_match_label)
        ]

        home_team = selected_match.get("Home", "")
        away_team = selected_match.get("Away", "")

        st.subheader("Selected Match")

        st.write(f"**{home_team} vs {away_team}**")

        home_history = get_team_scoring_history(
            home_team,
            selected_basketball,
            all_matches
        )

        away_history = get_team_scoring_history(
            away_team,
            selected_basketball,
            all_matches
        )

        st.divider()

        if len(home_history) < 3 or len(away_history) < 3:

            st.warning(
                "Insufficient completed-match history for both teams. "
                "At least 3 completed matches per team are required."
            )

            st.write(
                f"{home_team}: {len(home_history)} completed matches found."
            )

            st.write(
                f"{away_team}: {len(away_history)} completed matches found."
            )

        else:

            home_scored = home_history["Scored"].mean()
            home_conceded = home_history["Conceded"].mean()

            away_scored = away_history["Scored"].mean()
            away_conceded = away_history["Conceded"].mean()

            expected_home = (
                home_scored + away_conceded
            ) / 2

            expected_away = (
                away_scored + home_conceded
            ) / 2

            expected_home = round(expected_home, 1)
            expected_away = round(expected_away, 1)

            expected_total = round(
                expected_home + expected_away,
                1
            )

            st.subheader("Projected Score")

            score1, score2, score3 = st.columns(3)

            score1.metric(
                home_team,
                expected_home
            )

            score2.metric(
                away_team,
                expected_away
            )

            score3.metric(
                "Projected Total",
                expected_total
            )

            st.info(
                "This projection averages each team's scoring with "
                "the opponent's average points conceded. It does not "
                "account for every factor that can affect a game."
            )

            st.subheader("Recent Scoring Averages")

            stats = pd.DataFrame({
                "Team": [home_team, away_team],
                "Average Points Scored": [
                    round(home_scored, 2),
                    round(away_scored, 2)
                ],
                "Average Points Conceded": [
                    round(home_conceded, 2),
                    round(away_conceded, 2)
                ],
                "Matches Analysed": [
                    len(home_history),
                    len(away_history)
                ]
            })

            st.dataframe(
                stats,
                use_container_width=True,
                hide_index=True
            )

            st.subheader("Recent Team Results")

            left, right = st.columns(2)

            with left:
                st.write(f"**{home_team}**")
                st.dataframe(
                    home_history.tail(5),
                    use_container_width=True,
                    hide_index=True
                )

            with right:
                st.write(f"**{away_team}**")
                st.dataframe(
                    away_history.tail(5),
                    use_container_width=True,
                    hide_index=True
                )
                
# =====================================================
# PART 3 — TABLES, STATISTICS AND FEED HEALTH
# =====================================================

elif page == "League Tables":

    st.title("🏆 League Tables")

    football_competitions = [
        competition for competition in COMPETITIONS
    ]

    selected_league = st.selectbox(
        "Select competition",
        football_competitions
    )

    with st.spinner("Loading league standings..."):
        standings_df = get_standings(selected_league)

    if standings_df.empty:
        st.warning(
            "Official standings are not currently available "
            "from this competition feed."
        )
    else:
        st.dataframe(
            standings_df,
            use_container_width=True,
            hide_index=True
        )


# =====================================================
# STATISTICS
# =====================================================

elif page == "Statistics":

    st.title("📈 Sports Statistics")

    if filtered.empty:
        st.info("No statistics available for the selected competitions.")
    else:

        finished = filtered[
            filtered["Status"] == "Finished"
        ].copy()

        st.subheader("Competition Statistics")

        a, b, c = st.columns(3)

        a.metric("Matches loaded", len(filtered))
        b.metric("Completed", len(finished))
        c.metric(
            "Competitions",
            filtered["Competition"].nunique()
        )

        if not finished.empty:

            st.subheader("Score Distribution")

            finished["Home Score Numeric"] = pd.to_numeric(
                finished["Home Score"],
                errors="coerce"
            )

            finished["Away Score Numeric"] = pd.to_numeric(
                finished["Away Score"],
                errors="coerce"
            )

            finished["Total Score"] = (
                finished["Home Score Numeric"]
                + finished["Away Score Numeric"]
            )

            valid_scores = finished.dropna(
                subset=["Total Score"]
            )

            if not valid_scores.empty:

                st.bar_chart(
                    valid_scores.set_index("Home")["Total Score"]
                )

                st.metric(
                    "Average combined score",
                    round(valid_scores["Total Score"].mean(), 2)
                )

            st.subheader("Completed Match Data")

            st.dataframe(
                finished,
                use_container_width=True,
                hide_index=True
            )

        else:
            st.info(
                "Completed match scores are not available "
                "for the selected competitions."
            )


# =====================================================
# DAILY ANALYSIS
# =====================================================

elif page == "Daily Analysis":

    st.title("📅 Daily Sports Analysis")

    today = datetime.now(
        ZoneInfo("Africa/Lagos")
    ).date()

    st.write(
        f"Date: {today.strftime('%A, %d %B %Y')}"
    )

    if filtered.empty:
        st.info("No matches available for analysis.")
    else:

        daily_matches = filtered.copy()

        daily_matches["Parsed Date"] = pd.to_datetime(
            daily_matches["Date"],
            errors="coerce",
            utc=True
        )

        daily_matches = daily_matches[
            daily_matches["Parsed Date"].dt.date == today
        ]

        if daily_matches.empty:
            st.info(
                "No matches dated today were returned by the selected feeds."
            )
        else:

            st.metric(
                "Matches today",
                len(daily_matches)
            )

            st.subheader("Today's Fixtures")

            show_matches(daily_matches)

            st.subheader("Competition Breakdown")

            breakdown = daily_matches.groupby(
                "Competition"
            ).size().reset_index(name="Matches")

            st.dataframe(
                breakdown,
                use_container_width=True,
                hide_index=True
            )


# =====================================================
# FEED HEALTH
# =====================================================

elif page == "Feed Health":

    st.title("🩺 Feed Health")

    st.caption(
        "Shows whether each competition data source returned usable data."
    )

    if not feed_health:
        st.warning("No feed health information was returned.")
    else:

        health_rows = []

        for competition, details in feed_health.items():

            if isinstance(details, dict):

                health_rows.append({
                    "Competition": competition,
                    "Status": details.get("status", "Unknown"),
                    "Matches Returned": details.get("matches", 0),
                    "Message": details.get("message", "")
                })

            else:

                health_rows.append({
                    "Competition": competition,
                    "Status": str(details),
                    "Matches Returned": 0,
                    "Message": ""
                })

        health_df = pd.DataFrame(health_rows)

        st.dataframe(
            health_df,
            use_container_width=True,
            hide_index=True
        )

        successful = health_df[
            health_df["Status"].astype(str).str.lower().isin(
                ["ok", "success", "working", "healthy"]
            )
        ]

        failed = len(health_df) - len(successful)

        col1, col2 = st.columns(2)

        col1.metric(
            "Healthy feeds",
            len(successful)
        )

        col2.metric(
            "Other feeds",
            failed
        )

        st.info(
            "A feed can respond successfully while returning no fixtures. "
            "That does not necessarily mean the competition has no matches."
        )


# =====================================================
# APP FOOTER
# =====================================================

st.divider()

st.caption(
    "🐾 SportyClaw AI | Sports statistics and educational analysis"
)

st.caption(
    "Data availability depends on the external competition feeds. "
    "Missing information is not fabricated."
)

st.caption(
    "ITF tennis is not connected because a verified data endpoint "
    "has not yet been configured."
)
