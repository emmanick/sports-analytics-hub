
import streamlit as st
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

st.set_page_config(
    page_title="SportyClaw AI",
    page_icon="🐾",
    layout="wide"
)

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_V2 = "https://site.api.espn.com/apis/v2/sports"
CITO = "https://api.citoapi.com/api/v1/tennis"

HEADERS = {"User-Agent": "SportyClawAI/4.0"}

COMPETITIONS = {
    "Premier League": ("Football", "soccer/eng.1"),
    "La Liga": ("Football", "soccer/esp.1"),
    "Bundesliga": ("Football", "soccer/ger.1"),
    "Serie A": ("Football", "soccer/ita.1"),
    "Ligue 1": ("Football", "soccer/fra.1"),
    "NBA": ("Basketball", "basketball/nba"),
    "NCAA Basketball": ("Basketball", "basketball/mens-college-basketball"),
    "NHL": ("Ice Hockey", "hockey/nhl")
}

BASKETBALL = ["NBA", "NCAA Basketball"]
ALL_COMPETITIONS = list(COMPETITIONS) + ["ITF Tennis"]


# ------------------------------
# GENERAL HELPERS
# ------------------------------

def safe_num(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


def safe_text(value, default="Not available"):
    if value is None or value == "":
        return default
    return str(value)


def get_json(url, params=None, timeout=20):
    response = requests.get(
        url,
        headers=HEADERS,
        params=params or {},
        timeout=timeout
    )
    response.raise_for_status()
    return response.json()


def local_time(value):
    if not value:
        return "Not available"
    try:
        return (
            pd.to_datetime(value, utc=True)
            .tz_convert("Africa/Lagos")
            .strftime("%d %b %Y, %I:%M %p")
            + " WAT"
        )
    except Exception:
        return str(value)


def classify_status(description, completed=False, state=""):
    text = f"{description} {state}".lower()

    if completed or any(x in text for x in [
        "final", "finished", "full time", "completed"
    ]):
        return "Finished"

    if any(x in text for x in [
        "in progress", "live", "halftime",
        "half time", "quarter", "overtime", "period"
    ]):
        return "Live"

    return "Upcoming"


def competition_path(name):
    return COMPETITIONS[name][1]


# ------------------------------
# ESPN MATCH PARSER
# ------------------------------

def parse_event(event, competition):
    competitions = event.get("competitions") or []

    if not competitions:
        return None

    game = competitions[0]
    competitors = game.get("competitors") or []

    home = next(
        (x for x in competitors if x.get("homeAway") == "home"),
        None
    )

    away = next(
        (x for x in competitors if x.get("homeAway") == "away"),
        None
    )

    if not home or not away:
        return None

    home_team = home.get("team") or {}
    away_team = away.get("team") or {}

    status = game.get("status") or event.get("status") or {}
    status_type = status.get("type") or {}

    description = (
        status_type.get("description")
        or status_type.get("detail")
        or "Unknown"
    )

    category = classify_status(
        description,
        status_type.get("completed", False),
        status_type.get("state", "")
    )

    venue = game.get("venue") or {}
    address = venue.get("address") or {}

    return {
        "ID": str(event.get("id", "")),
        "Competition": competition,
        "Sport": COMPETITIONS[competition][0],
        "Home": home_team.get("displayName", "Unknown"),
        "Away": away_team.get("displayName", "Unknown"),
        "Home ID": str(home_team.get("id", "")),
        "Away ID": str(away_team.get("id", "")),
        "Home Score": safe_text(home.get("score"), ""),
        "Away Score": safe_text(away.get("score"), ""),
        "Status": description,
        "Category": category,
        "Date": event.get("date", ""),
        "Venue": safe_text(venue.get("fullName")),
        "City": safe_text(address.get("city")),
        "Country": safe_text(address.get("country")),
        "Round": safe_text(
            (event.get("season") or {}).get("name")
        ),
        "Source": "ESPN"
    }


# ------------------------------
# FIXTURE FETCHING
# ------------------------------

@st.cache_data(ttl=240, show_spinner=False)
def get_competition_matches(competition):
    path = competition_path(competition)
    url = f"{ESPN}/{path}/scoreboard"

    today = datetime.now(timezone.utc).date()
    matches = {}
    errors = []

    for offset in range(-2, 9):
        day = today + timedelta(days=offset)

        params = {
            "dates": day.strftime("%Y%m%d"),
            "limit": 500 if competition == "NCAA Basketball" else 100
        }

        if competition == "NCAA Basketball":
            params["groups"] = 50

        try:
            data = get_json(url, params)

            for event in data.get("events") or []:
                parsed = parse_event(event, competition)

                if parsed and parsed["ID"]:
                    matches[parsed["ID"]] = parsed

        except Exception as error:
            errors.append(str(error)[:150])

    return list(matches.values()), errors


# ------------------------------
# TEAM COMPLETED GAME HISTORY
# ------------------------------

@st.cache_data(ttl=600, show_spinner=False)
def get_team_schedule(competition, team_id):
    path = competition_path(competition)

    url = f"{ESPN}/{path}/teams/{team_id}/schedule"

    data = get_json(url, {"limit": 1000})
    games = []

    for event in data.get("events") or []:
        parsed = parse_event(event, competition)

        if not parsed or parsed["Category"] != "Finished":
            continue

        home_score = safe_num(parsed["Home Score"])
        away_score = safe_num(parsed["Away Score"])

        if home_score is None or away_score is None:
            continue

        if parsed["Home ID"] == str(team_id):
            games.append({
                "Date": parsed["Date"],
                "Opponent": parsed["Away"],
                "Scored": home_score,
                "Allowed": away_score,
                "Location": "Home"
            })

        elif parsed["Away ID"] == str(team_id):
            games.append({
                "Date": parsed["Date"],
                "Opponent": parsed["Home"],
                "Scored": away_score,
                "Allowed": home_score,
                "Location": "Away"
            })

    games.sort(
        key=lambda x: x["Date"] or "",
        reverse=True
    )

    return games


# ------------------------------
# BASKETBALL SCORE MODEL
# ------------------------------

def calculate_basketball_model(competition, match):

    if competition not in BASKETBALL:
        return None

    home_id = match.get("Home ID")
    away_id = match.get("Away ID")

    if not home_id or not away_id:
        return {
            "available": False,
            "reason": "Team IDs are missing."
        }

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:

            home_job = executor.submit(
                get_team_schedule, competition, home_id
            )

            away_job = executor.submit(
                get_team_schedule, competition, away_id
            )

            home_games = home_job.result()
            away_games = away_job.result()

    except Exception as error:
        return {
            "available": False,
            "reason": str(error)[:250]
        }

    if len(home_games) < 3 or len(away_games) < 3:
        return {
            "available": False,
            "reason": "Not enough completed games.",
            "home_count": len(home_games),
            "away_count": len(away_games)
        }

    def averages(games):

        recent = games[:5]

        return {
            "games": len(games),
            "scored": np.mean([g["Scored"] for g in games]),
            "allowed": np.mean([g["Allowed"] for g in games]),
            "recent_scored": np.mean([g["Scored"] for g in recent]),
            "recent_allowed": np.mean([g["Allowed"] for g in recent]),
            "home_scored": (
                np.mean([
                    g["Scored"] for g in games
                    if g["Location"] == "Home"
                ])
                if any(g["Location"] == "Home" for g in games)
                else None
            ),
            "away_scored": (
                np.mean([
                    g["Scored"] for g in games
                    if g["Location"] == "Away"
                ])
                if any(g["Location"] == "Away" for g in games)
                else None
            )
        }

    home = averages(home_games)
    away = averages(away_games)

    home_attack = (
        home["scored"] * 0.65
        + home["recent_scored"] * 0.35
    )

    home_defence = (
        home["allowed"] * 0.65
        + home["recent_allowed"] * 0.35
    )

    away_attack = (
        away["scored"] * 0.65
        + away["recent_scored"] * 0.35
    )

    away_defence = (
        away["allowed"] * 0.65
        + away["recent_allowed"] * 0.35
    )

    expected_home = (home_attack + away_defence) / 2
    expected_away = (away_attack + home_defence) / 2

    expected_home += 1.5 if competition == "NBA" else 2.0

    expected_home = round(expected_home)
    expected_away = round(expected_away)

    minimum_games = min(
        home["games"],
        away["games"]
    )

    if minimum_games >= 15:
        quality = "Strong data coverage"
    elif minimum_games >= 8:
        quality = "Moderate data coverage"
    else:
        quality = "Limited data coverage"

    return {
        "available": True,
        "home_score": expected_home,
        "away_score": expected_away,
        "total": expected_home + expected_away,
        "home_stats": home,
        "away_stats": away,
        "quality": quality
    }


# ------------------------------
# FOOTBALL STANDINGS
# ------------------------------

@st.cache_data(ttl=900, show_spinner=False)
def get_standings(competition):

    if COMPETITIONS[competition][0] != "Football":
        return None, "Not a football league."

    url = (
        f"{ESPN_V2}/"
        f"{competition_path(competition)}/standings"
    )

    try:
        data = get_json(url)
        rows = []

        def scan(node):

            if isinstance(node, dict):

                standings = node.get("standings") or {}
                entries = standings.get("entries") or []

                for entry in entries:

                    team = entry.get("team") or {}

                    row = {
                        "Team": team.get(
                            "displayName",
                            team.get("name", "Unknown")
                        )
                    }

                    for stat in entry.get("stats") or []:

                        name = (
                            stat.get("name")
                            or stat.get("abbreviation")
                            or stat.get("displayName")
                        )

                        if name:
                            row[name] = stat.get(
                                "displayValue",
                                stat.get("value", "")
                            )

                    rows.append(row)

                for child in node.get("children") or []:
                    scan(child)

        scan(data)

        if rows:
            return pd.DataFrame(rows), None

        return None, "No usable standings rows returned."

    except Exception as error:
        return None, str(error)


# ------------------------------
# ITF TENNIS
# ------------------------------

def get_cito_key():
    try:
        return st.secrets.get("CITO_API_KEY", "")
    except Exception:
        return ""


def cito_request(endpoint, params=None):

    key = get_cito_key()

    if not key:
        raise ValueError(
            "CITO_API_KEY is missing from Streamlit Secrets."
        )

    response = requests.get(
        f"{CITO}/{endpoint}",
        headers={
            "x-api-key": key,
            "User-Agent": HEADERS["User-Agent"]
        },
        params=params or {},
        timeout=20
    )

    response.raise_for_status()
    return response.json()


def tennis_player_name(value):

    if isinstance(value, dict):
        return (
            value.get("name")
            or value.get("full_name")
            or "Unknown"
        )

    if isinstance(value, str):
        return value

    return "Unknown"


def normalize_itf(item, category):

    players = item.get("players") or []

    if len(players) >= 2:
        player1 = tennis_player_name(players[0])
        player2 = tennis_player_name(players[1])
    else:
        player1 = tennis_player_name(item.get("player1"))
        player2 = tennis_player_name(item.get("player2"))

    return {
        "ID": str(item.get("id", "")),
        "Competition": "ITF Tennis",
        "Sport": "Tennis",
        "Home": player1,
        "Away": player2,
        "Home ID": "",
        "Away ID": "",
        "Home Score": "",
        "Away Score": "",
        "Score": safe_text(item.get("score"), ""),
        "Status": safe_text(item.get("status"), category),
        "Category": category,
        "Date": (
            item.get("scheduled_at")
            or item.get("match_date")
            or item.get("date", "")
        ),
        "Venue": safe_text(item.get("court")),
        "City": safe_text(item.get("tournament_name")),
        "Country": safe_text(item.get("country")),
        "Round": safe_text(item.get("round_name")),
        "Surface": safe_text(item.get("surface")),
        "Source": "Cito"
    }


@st.cache_data(ttl=300, show_spinner=False)
def get_itf_matches():

    results = []
    health = {}

    endpoints = [
        ("matches/upcoming", "Upcoming"),
        ("matches/live", "Live"),
        ("matches/recent", "Finished")
    ]

    for endpoint, category in endpoints:

        try:

            data = cito_request(
                endpoint,
                {"level": "itf", "limit": 100}
            )

            items = (
                data.get("items", [])
                if isinstance(data, dict)
                else data
            )

            if not isinstance(items, list):
                raise ValueError("Unexpected API response format.")

            for item in items:
                if isinstance(item, dict):
                    results.append(
                        normalize_itf(item, category)
                    )

            health[f"ITF {category}"] = (
                f"Responded: {len(items)} records"
            )

        except Exception as error:

            health[f"ITF {category}"] = (
                f"Unavailable: {str(error)[:180]}"
            )

    return results, health


# ------------------------------
# LOAD ALL SPORTS
# ------------------------------

@st.cache_data(ttl=240, show_spinner=False)
def load_espn():

    all_matches = []
    health = {}

    with ThreadPoolExecutor(max_workers=8) as executor:

        jobs = {
            executor.submit(
                get_competition_matches,
                competition
            ): competition
            for competition in COMPETITIONS
        }

        for job in as_completed(jobs):

            competition = jobs[job]

            try:

                games, errors = job.result()
                all_matches.extend(games)

                if errors and not games:
                    health[competition] = (
                        f"Unavailable: {errors[0]}"
                    )

                elif errors:
                    health[competition] = (
                        f"Partial: {len(games)} matches returned"
                    )

                else:
                    health[competition] = (
                        f"Responded: {len(games)} matches"
                    )

            except Exception as error:

                health[competition] = (
                    f"Unavailable: {str(error)[:180]}"
                )

    return all_matches, health


# ------------------------------
# DISPLAY MATCHES
# ------------------------------

def show_matches(data):

    if not data:
        st.info("No matches returned for this selection.")
        return

    for match in data:

        with st.container(border=True):

            st.caption(
                f"{match['Competition']} | "
                f"{match['Status']} | "
                f"{local_time(match['Date'])}"
            )

            left, middle, right = st.columns([4, 2, 4])

            left.markdown(f"**{match['Home']}**")

            if match.get("Score"):
                middle.markdown(f"### {match['Score']}")

            elif match["Category"] == "Upcoming":
                middle.markdown("### vs")

            else:
                middle.markdown(
                    f"### {match['Home Score']} - "
                    f"{match['Away Score']}"
                )

            right.markdown(f"**{match['Away']}**")

            with st.expander("Match information"):

                a, b = st.columns(2)

                a.write("Sport:", match["Sport"])
                a.write("Venue:", match["Venue"])
                a.write("City:", match["City"])

                b.write("Round:", match["Round"])
                b.write("Status:", match["Status"])
                b.write("Source:", match["Source"])


def loaded_team_games(data, team_name):

    games = []

    for match in data:

        if match["Category"] != "Finished":
            continue

        if match["Sport"] == "Tennis":
            continue

        home_score = safe_num(match["Home Score"])
        away_score = safe_num(match["Away Score"])

        if home_score is None or away_score is None:
            continue

        if team_name.lower() == match["Home"].lower():

            games.append({
                "Date": match["Date"],
                "Opponent": match["Away"],
                "Scored": home_score,
                "Conceded": away_score
            })

        elif team_name.lower() == match["Away"].lower():

            games.append({
                "Date": match["Date"],
                "Opponent": match["Home"],
                "Scored": away_score,
                "Conceded": home_score
            })

    return sorted(
        games,
        key=lambda x: x["Date"] or "",
        reverse=True
    )


# ==================================================
# APPLICATION HEADER
# ==================================================

st.title("🐾 SportyClaw AI V4")

st.caption(
    "Multi-sport statistical analysis dashboard"
)

st.info(
    "Educational sports statistics only. "
    "No betting picks or odds."
)


# ==================================================
# NAVIGATION
# ==================================================

page = st.sidebar.radio(
    "SportyClaw Menu",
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

if st.sidebar.button("Refresh All Data"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.caption("Match times: Nigeria WAT")


# ==================================================
# LOAD DATA
# ==================================================

with st.spinner("Loading sports data..."):

    matches, health = load_espn()

    itf_matches, itf_health = get_itf_matches()

    matches.extend(itf_matches)
    health.update(itf_health)


unique = {}

for match in matches:

    key = (
        match["Competition"],
        match["ID"],
        match["Category"]
    )

    unique[key] = match

matches = list(unique.values())


# ==================================================
# FILTERS
# ==================================================

st.sidebar.divider()

sport_filter = st.sidebar.selectbox(
    "Select sport",
    [
        "All Sports",
        "Football",
        "Basketball",
        "Ice Hockey",
        "Tennis"
    ]
)

competition_filter = st.sidebar.selectbox(
    "Select competition",
    ["All Competitions"] + ALL_COMPETITIONS
)

filtered = matches

if sport_filter != "All Sports":
    filtered = [
        m for m in filtered
        if m["Sport"] == sport_filter
    ]

if competition_filter != "All Competitions":
    filtered = [
        m for m in filtered
        if m["Competition"] == competition_filter
    ]


upcoming = [
    m for m in filtered
    if m["Category"] == "Upcoming"
]

live = [
    m for m in filtered
    if m["Category"] == "Live"
]

finished = [
    m for m in filtered
    if m["Category"] == "Finished"
]


# ==================================================
# DASHBOARD
# ==================================================

if page == "Dashboard":

    st.subheader("Main Dashboard")

    a, b, c, d = st.columns(4)

    a.metric("Total matches", len(filtered))
    b.metric("Upcoming", len(upcoming))
    c.metric("Live", len(live))
    d.metric("Completed", len(finished))

    st.divider()

    st.subheader("Live matches")
    show_matches(live[:10])

    st.subheader("Upcoming matches")
    show_matches(upcoming[:15])

    st.subheader("Recent results")
    show_matches(finished[:10])


# ==================================================
# UPCOMING MATCHES
# ==================================================

elif page == "Upcoming Matches":

    st.subheader("Upcoming fixtures")
    show_matches(upcoming)


# ==================================================
# LIVE MATCHES
# ==================================================

elif page == "Live Matches":

    st.subheader("Live matches")
    show_matches(live)


# ==================================================
# RESULTS
# ==================================================

elif page == "Results":

    st.subheader("Completed matches")
    show_matches(finished)


# ==================================================
# MATCH DETAILS
# ==================================================

elif page == "Match Details":

    st.subheader("Match details")

    choices = [
        m for m in filtered
        if m.get("ID")
    ]

    if not choices:

        st.info("No match events available.")

    else:

        labels = {
            (
                f"{m['Competition']} | "
                f"{m['Home']} vs {m['Away']} | "
                f"{local_time(m['Date'])}"
            ): m
            for m in choices
        }

        selected = st.selectbox(
            "Choose match",
            list(labels)
        )

        match = labels[selected]

        show_matches([match])

        if match["Competition"] in COMPETITIONS:

            if st.button("Load detailed match summary"):

                try:

                    url = (
                        f"{ESPN}/"
                        f"{competition_path(match['Competition'])}"
                        f"/summary"
                    )

                    summary = get_json(
                        url,
                        {"event": match["ID"]}
                    )

                    st.json(summary)

                except Exception as error:

                    st.warning(
                        f"Summary unavailable: {error}"
                    )


# ==================================================
# TEAM ANALYSIS
# ==================================================

elif page == "Team Analysis":

    st.subheader("Team performance analysis")

    teams = sorted({
        name
        for m in filtered
        for name in (m["Home"], m["Away"])
        if name and name != "Unknown"
    })

    if not teams:

        st.info("No team data available.")

    else:

        team = st.selectbox(
            "Choose team",
            teams
        )

        games = loaded_team_games(
            filtered,
            team
        )

        if games:

            df = pd.DataFrame(games)

            a, b, c = st.columns(3)

            a.metric("Games available", len(df))

            b.metric(
                "Average scored",
                round(df["Scored"].mean(), 2)
            )

            c.metric(
                "Average conceded",
                round(df["Conceded"].mean(), 2)
            )

            st.subheader("Recent results")

            st.dataframe(
                df.head(10),
                use_container_width=True,
                hide_index=True
            )

        else:

            st.info(
                "No completed score records available."
            )


# ==================================================
# BASKETBALL SCORE MODEL
# ==================================================

elif page == "Basketball Score Model":

    st.subheader("🏀 NBA & NCAA Expected Score Model")

    st.write(
        "Uses completed team schedules, season averages "
        "and recent five-game performance."
    )

    basketball_games = [
        m for m in matches
        if m["Competition"] in BASKETBALL
        and m["Category"] == "Upcoming"
    ]

    if not basketball_games:

        st.warning(
            "No upcoming NBA or NCAA games returned by the feed."
        )

    else:

        options = {
            (
                f"{m['Competition']} | "
                f"{m['Home']} vs {m['Away']} | "
                f"{local_time(m['Date'])}"
            ): m
            for m in basketball_games
        }

        selected = st.selectbox(
            "Choose basketball match",
            list(options)
        )

        game = options[selected]

        if st.button(
            "Calculate expected score",
            type="primary"
        ):

            with st.spinner("Analysing team schedules..."):

                result = calculate_basketball_model(
                    game["Competition"],
                    game
                )

            if not result:

                st.error("Unable to calculate this match.")

            elif not result["available"]:

                st.warning(result["reason"])

                if "home_count" in result:

                    st.write(
                        f"{game['Home']}: "
                        f"{result['home_count']} completed games"
                    )

                    st.write(
                        f"{game['Away']}: "
                        f"{result['away_count']} completed games"
                    )

            else:

                st.divider()

                a, b, c = st.columns(3)

                a.metric(
                    game["Home"],
                    f"{result['home_score']} points"
                )

                b.metric(
                    game["Away"],
                    f"{result['away_score']} points"
                )

                c.metric(
                    "Combined estimate",
                    f"{result['total']} points"
                )

                st.success(result["quality"])

                rows = []

                for name, stats in [
                    (game["Home"], result["home_stats"]),
                    (game["Away"], result["away_stats"])
                ]:

                    rows.append({
                        "Team": name,
                        "Games": stats["games"],
                        "Season scored": round(stats["scored"], 2),
                        "Season allowed": round(stats["allowed"], 2),
                        "Last 5 scored": round(stats["recent_scored"], 2),
                        "Last 5 allowed": round(stats["recent_allowed"], 2)
                    })

                st.subheader("Statistical comparison")

                st.dataframe(
                    pd.DataFrame(rows),
                    use_container_width=True,
                    hide_index=True
                )

                st.caption(
                    "65% season average + 35% recent-five average, "
                    "blended with opponent points allowed. "
                    "Does not account for injuries or confirmed lineups."
                )

    st.caption(
        "Educational statistical estimates, not guaranteed scores."
    )


# ==================================================
# LEAGUE TABLES
# ==================================================

elif page == "League Tables":

    st.subheader("Football league standings")

    leagues = [
        "Premier League",
        "La Liga",
        "Bundesliga",
        "Serie A",
        "Ligue 1"
    ]

    league = st.selectbox(
        "Choose league",
        leagues
    )

    if st.button("Load standings"):

        with st.spinner("Loading standings..."):

            table, error = get_standings(league)

        if table is not None:

            st.dataframe(
                table,
                use_container_width=True,
                hide_index=True
            )

        else:

            st.warning(
                f"Standings unavailable: {error}"
            )


# ==================================================
# STATISTICS
# ==================================================

elif page == "Statistics":

    st.subheader("Completed match statistics")

    rows = []

    for match in finished:

        home = safe_num(match["Home Score"])
        away = safe_num(match["Away Score"])

        if home is None or away is None:
            continue

        rows.append({
            "Competition": match["Competition"],
            "Home": match["Home"],
            "Away": match["Away"],
            "Home score": home,
            "Away score": away,
            "Combined score": home + away,
            "Date": local_time(match["Date"])
        })

    if rows:

        df = pd.DataFrame(rows)

        st.metric(
            "Completed games with scores",
            len(df)
        )

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True
        )

        st.subheader("Average combined score")

        averages = (
            df.groupby("Competition")["Combined score"]
            .agg(["count", "mean"])
            .round(2)
        )

        st.dataframe(
            averages,
            use_container_width=True
        )

    else:

        st.info("No completed score statistics available.")


# ==================================================
# DAILY ANALYSIS
# ==================================================

elif page == "Daily Analysis":

    st.subheader("Daily competition overview")

    st.write(
        datetime.now(timezone.utc).strftime("%d %B %Y")
    )

    rows = []

    for competition in COMPETITIONS:

        games = [
            m for m in matches
            if m["Competition"] == competition
        ]

        rows.append({
            "Competition": competition,
            "Total records": len(games),
            "Upcoming": sum(
                m["Category"] == "Upcoming"
                for m in games
            ),
            "Live": sum(
                m["Category"] == "Live"
                for m in games
            ),
            "Completed": sum(
                m["Category"] == "Finished"
                for m in games
            )
        })

    st.dataframe(
        pd.DataFrame(rows),
        use_container_width=True,
        hide_index=True
    )


# ==================================================
# FEED HEALTH
# ==================================================

elif page == "Feed Health":

    st.subheader("Competition feed health")

    for name, status in health.items():

        if status.startswith("Responded"):

            st.success(f"{name}: {status}")

        elif status.startswith("Partial"):

            st.warning(f"{name}: {status}")

        else:

            st.error(f"{name}: {status}")

    st.caption(
        "A responding feed does not guarantee complete competition coverage."
    )


