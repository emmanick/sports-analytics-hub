
import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo

# =====================================================
# SPORTYCLAW AI
# =====================================================

st.set_page_config(
    page_title="SportyClaw AI",
    page_icon="🐾",
    layout="wide"
)

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
CITO = "https://api.citoapi.com/api/v1/tennis"

HEADERS = {"User-Agent": "SportyClawAI/2.0"}

COMPETITIONS = {
    "Premier League": {
        "sport": "Football",
        "url": f"{ESPN}/soccer/eng.1/scoreboard"
    },
    "La Liga": {
        "sport": "Football",
        "url": f"{ESPN}/soccer/esp.1/scoreboard"
    },
    "Bundesliga": {
        "sport": "Football",
        "url": f"{ESPN}/soccer/ger.1/scoreboard"
    },
    "Serie A": {
        "sport": "Football",
        "url": f"{ESPN}/soccer/ita.1/scoreboard"
    },
    "Ligue 1": {
        "sport": "Football",
        "url": f"{ESPN}/soccer/fra.1/scoreboard"
    },
    "NBA": {
        "sport": "Basketball",
        "url": f"{ESPN}/basketball/nba/scoreboard"
    },
    "NCAA Basketball": {
        "sport": "Basketball",
        "url": f"{ESPN}/basketball/mens-college-basketball/scoreboard"
    },
    "NHL": {
        "sport": "Ice Hockey",
        "url": f"{ESPN}/hockey/nhl/scoreboard"
    }
}

ALL_COMPETITIONS = list(COMPETITIONS.keys()) + ["ITF Tennis"]

# =====================================================
# GENERAL HELPERS
# =====================================================

def safe_text(value, default="Not available"):
    if value is None or value == "":
        return default
    return str(value)


def safe_number(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


def local_time(value):
    if not value:
        return "Not available"

    try:
        dt = pd.to_datetime(value, utc=True)
        return dt.tz_convert("Africa/Lagos").strftime(
            "%d %b %Y, %I:%M %p"
        ) + " WAT"
    except Exception:
        return str(value)


def classify_status(status):
    text = str(status).lower()

    if any(x in text for x in [
        "in progress", "in-progress", "live",
        "halftime", "half time", "period",
        "quarter", "overtime", "top", "bottom"
    ]):
        return "Live"

    if any(x in text for x in [
        "final", "completed", "full time",
        "finished", "complete"
    ]):
        return "Finished"

    return "Upcoming"


def get_secret():
    try:
        return st.secrets["CITO_API_KEY"]
    except Exception:
        return ""


def extract_record(team):
    records = team.get("records", [])

    if records:
        return records[0].get("summary", "Not available")

    return "Not available"


def extract_team_stats(team):
    stats = team.get("statistics", [])

    result = []

    for stat in stats:
        result.append({
            "Statistic": stat.get("name", "Unknown"),
            "Value": stat.get("displayValue", stat.get("value", ""))
        })

    return result


# =====================================================
# ESPN MATCH FETCHER
# =====================================================

@st.cache_data(ttl=180, show_spinner=False)
def get_espn_matches(name):

    url = COMPETITIONS[name]["url"]

    response = requests.get(
        url,
        headers=HEADERS,
        params={"limit": 100},
        timeout=20
    )

    response.raise_for_status()

    data = response.json()
    matches = []

    for event in data.get("events", []):

        competitions = event.get("competitions", [])

        if not competitions:
            continue

        game = competitions[0]
        competitors = game.get("competitors", [])

        home = None
        away = None

        for team in competitors:
            if team.get("homeAway") == "home":
                home = team
            elif team.get("homeAway") == "away":
                away = team

        if not home or not away:
            continue

        venue = game.get("venue", {})
        address = venue.get("address", {})

        status_data = game.get("status", {})
        status_type = status_data.get("type", {})

        match = {
            "ID": event.get("id", ""),
            "Competition": name,
            "Sport": COMPETITIONS[name]["sport"],
            "Home": home.get("team", {}).get(
                "displayName", "Unknown"
            ),
            "Away": away.get("team", {}).get(
                "displayName", "Unknown"
            ),
            "Home Score": home.get("score", ""),
            "Away Score": away.get("score", ""),
            "Home Record": extract_record(home),
            "Away Record": extract_record(away),
            "Home Stats": extract_team_stats(home),
            "Away Stats": extract_team_stats(away),
            "Status": status_type.get(
                "description", "Unknown"
            ),
            "Category": classify_status(
                status_type.get("description", "")
            ),
            "Date": event.get("date", ""),
            "Venue": venue.get("fullName", "Not available"),
            "City": address.get("city", "Not available"),
            "Country": address.get("country", "Not available"),
            "Attendance": game.get("attendance", "Not available"),
            "Round": event.get("season", {}).get(
                "name", "Not available"
            ),
            "Broadcast": [],
            "Source": "ESPN"
        }

        for broadcast in game.get("broadcasts", []):
            for name_item in broadcast.get("names", []):
                match["Broadcast"].append(name_item)

        matches.append(match)

    return matches


# =====================================================
# ESPN DETAILED MATCH SUMMARY
# =====================================================

@st.cache_data(ttl=180, show_spinner=False)
def get_match_summary(competition, event_id):

    if competition not in COMPETITIONS:
        return None

    base_url = COMPETITIONS[competition]["url"]
    summary_url = base_url.replace(
        "/scoreboard", "/summary"
    )

    response = requests.get(
        summary_url,
        params={"event": event_id},
        headers=HEADERS,
        timeout=20
    )

    response.raise_for_status()
    return response.json()


# =====================================================
# CITO ITF FUNCTIONS
# =====================================================

def cito_request(endpoint, params=None):

    key = get_secret()

    if not key:
        raise ValueError("CITO_API_KEY is missing in Streamlit Secrets.")

    response = requests.get(
        f"{CITO}/{endpoint}",
        headers={
            "x-api-key": key,
            "User-Agent": "SportyClawAI/2.0"
        },
        params=params or {},
        timeout=20
    )

    response.raise_for_status()
    return response.json()


def player_name(player):

    if isinstance(player, dict):
        return player.get(
            "name",
            player.get("full_name", "Unknown")
        )

    if isinstance(player, str):
        return player

    return "Unknown"


def normalize_itf(item, category):

    players = item.get("players", [])

    p1 = item.get("player1", {})
    p2 = item.get("player2", {})

    if isinstance(players, list) and len(players) >= 2:
        player1 = player_name(players[0])
        player2 = player_name(players[1])
    else:
        player1 = player_name(p1)
        player2 = player_name(p2)

    if player1 == "Unknown":
        player1 = player_name(item.get("winner", {}))

    if player2 == "Unknown":
        player2 = player_name(item.get("loser", {}))

    status = safe_text(item.get("status"), category)

    return {
        "ID": item.get("id", ""),
        "Competition": "ITF Tennis",
        "Sport": "Tennis",
        "Home": player1,
        "Away": player2,
        "Home Score": "",
        "Away Score": "",
        "Score": safe_text(item.get("score"), ""),
        "Status": status,
        "Category": category,
        "Date": item.get(
            "scheduled_at",
            item.get("match_date", item.get("date", ""))
        ),
        "Venue": safe_text(item.get("court"), "Not available"),
        "City": safe_text(
            item.get("tournament_name"), "Not available"
        ),
        "Country": safe_text(item.get("country"), "Not available"),
        "Surface": safe_text(item.get("surface")),
        "Round": safe_text(
            item.get("round_name", item.get("round"))
        ),
        "Tournament": safe_text(
            item.get("tournament_name")
        ),
        "Home Rank": (
            item.get("winner", {}).get("rank")
            if isinstance(item.get("winner"), dict)
            else None
        ),
        "Away Rank": (
            item.get("loser", {}).get("rank")
            if isinstance(item.get("loser"), dict)
            else None
        ),
        "Sets": item.get("sets", []),
        "Winner": player_name(item.get("winner", {})),
        "Duration": item.get("duration_minutes", ""),
        "Source": "Cito"
    }


@st.cache_data(ttl=180, show_spinner=False)
def get_itf_matches():

    results = []
    statuses = {}

    # Upcoming ITF
    try:
        data = cito_request(
            "matches/upcoming",
            {"level": "itf", "limit": 100}
        )

        for item in data.get("items", []):
            if str(item.get("level", "")).lower() == "itf":
                results.append(
                    normalize_itf(item, "Upcoming")
                )

        statuses["ITF Upcoming"] = (
            f"Connected: {len(data.get('items', []))} records"
        )

    except Exception as error:
        statuses["ITF Upcoming"] = f"Unavailable: {error}"

    # Live ITF: filter circuit=itf
    try:
        data = cito_request("matches/live")

        live_items = [
            item for item in data.get("items", [])
            if str(item.get("circuit", "")).lower() == "itf"
        ]

        for item in live_items:
            results.append(
                normalize_itf(item, "Live")
            )

        statuses["ITF Live"] = (
            f"Connected: {len(live_items)} matches"
        )

    except Exception as error:
        statuses["ITF Live"] = f"Unavailable: {error}"

    # Recent ITF results
    try:
        data = cito_request(
            "matches/recent",
            {"level": "itf", "limit": 100}
        )

        for item in data.get("items", []):
            if str(item.get("level", "")).lower() == "itf":
                results.append(
                    normalize_itf(item, "Finished")
                )

        statuses["ITF Results"] = (
            f"Connected: {len(data.get('items', []))} records"
        )

    except Exception as error:
        statuses["ITF Results"] = f"Unavailable: {error}"

    return results, statuses


# =====================================================
# LOAD ALL MATCHES
# =====================================================

def load_all_matches():

    matches = []
    feed_status = {}

    with ThreadPoolExecutor(max_workers=8) as executor:

        jobs = {
            executor.submit(get_espn_matches, name): name
            for name in COMPETITIONS
        }

        for job in as_completed(jobs):

            name = jobs[job]

            try:
                data = job.result()
                matches.extend(data)

                feed_status[name] = (
                    f"Connected: {len(data)} matches"
                )

            except Exception as error:
                feed_status[name] = (
                    f"Unavailable: {str(error)[:250]}"
                )

    return matches, feed_status


# =====================================================
# MATCH DISPLAY
# =====================================================

def show_matches(data):

    if not data:
        st.info("No match records returned by this feed.")
        return

    for match in data:

        with st.container(border=True):

            st.caption(
                f"{match['Competition']} | "
                f"{match['Status']}"
            )

            col1, col2, col3 = st.columns([4, 2, 4])

            with col1:
                st.markdown(f"**{match['Home']}**")

                if match.get("Home Record"):
                    st.caption(
                        f"Record: {match['Home Record']}"
                    )

            with col2:
                if match.get("Score"):
                    st.markdown(
                        f"### {match['Score']}"
                    )
                else:
                    st.markdown(
                        f"### {match['Home Score']} - "
                        f"{match['Away Score']}"
                    )

            with col3:
                st.markdown(f"**{match['Away']}**")

                if match.get("Away Record"):
                    st.caption(
                        f"Record: {match['Away Record']}"
                    )

            st.caption(
                f"Time: {local_time(match.get('Date'))}"
            )

            with st.expander("Full match information"):

                a, b = st.columns(2)

                with a:
                    st.write("**Sport:**", match.get("Sport"))
                    st.write("**Venue:**", match.get("Venue"))
                    st.write("**Location:**", match.get("City"))

                with b:
                    st.write("**Round:**", match.get("Round"))
                    st.write("**Status:**", match.get("Status"))
                    st.write("**Source:**", match.get("Source"))

                if match.get("Surface"):
                    st.write(
                        "**Surface:**", match["Surface"]
                    )

                if match.get("Tournament"):
                    st.write(
                        "**Tournament:**", match["Tournament"]
                    )

                if match.get("Attendance"):
                    st.write(
                        "**Attendance:**", match["Attendance"]
                    )

                if match.get("Broadcast"):
                    st.write(
                        "**Broadcast:**",
                        ", ".join(match["Broadcast"])
                    )

                if match.get("Sets"):
                    st.write("**Set information**")
                    st.json(match["Sets"])


# =====================================================
# TEAM ANALYSIS
# =====================================================

def team_analysis(data, team_name):

    completed = [
        m for m in data
        if m["Category"] == "Finished"
        and m["Sport"] != "Tennis"
    ]

    team_games = []

    for match in completed:

        if team_name.lower() == match["Home"].lower():

            team_games.append({
                "Date": match["Date"],
                "Opponent": match["Away"],
                "Scored": safe_number(match["Home Score"]),
                "Conceded": safe_number(match["Away Score"]),
                "Result": "Home"
            })

        elif team_name.lower() == match["Away"].lower():

            team_games.append({
                "Date": match["Date"],
                "Opponent": match["Home"],
                "Scored": safe_number(match["Away Score"]),
                "Conceded": safe_number(match["Home Score"]),
                "Result": "Away"
            })

    team_games = [
        x for x in team_games
        if x["Scored"] is not None
        and x["Conceded"] is not None
    ]

    team_games.sort(
        key=lambda x: str(x["Date"]),
        reverse=True
    )

    return team_games


# =====================================================
# RECENT FORM
# =====================================================

def form_summary(games):

    if not games:
        return None

    form = []

    for game in games[:5]:

        if game["Scored"] > game["Conceded"]:
            form.append("W")
        elif game["Scored"] < game["Conceded"]:
            form.append("L")
        else:
            form.append("D")

    return form


# =====================================================
# HEADER
# =====================================================

st.title("🐾 SportyClaw AI")

st.caption(
    "Multi-sport statistics, match details and performance analysis"
)

st.info(
    "Educational sports statistics only. "
    "This app does not provide betting picks or odds."
)

# =====================================================
# SIDEBAR
# =====================================================

st.sidebar.title("SportyClaw Menu")

page = st.sidebar.radio(
    "Navigation",
    [
        "Dashboard",
        "Upcoming Matches",
        "Live Matches",
        "Results",
        "Match Details",
        "Team Analysis",
        "Statistics",
        "Daily AI Analysis",
        "Feed Health"
    ]
)

if st.sidebar.button("Refresh All Data"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.caption("All match times displayed in Nigeria time.")

# =====================================================
# FETCH DATA
# =====================================================

with st.spinner("Checking competitions and loading matches..."):

    matches, feed_status = load_all_matches()

    itf_matches, itf_status = get_itf_matches()

    matches.extend(itf_matches)
    feed_status.update(itf_status)

# Remove duplicates
unique = {}

for match in matches:

    key = (
        match.get("Competition"),
        match.get("ID"),
        match.get("Home"),
        match.get("Away"),
        match.get("Date"),
        match.get("Category")
    )

    unique[key] = match

matches = list(unique.values())

# =====================================================
# COMPETITION FILTERS
# =====================================================

st.sidebar.divider()

selected_sport = st.sidebar.selectbox(
    "Sport",
    [
        "All Sports",
        "Football",
        "Basketball",
        "Ice Hockey",
        "Tennis"
    ]
)

selected_competition = st.sidebar.selectbox(
    "Competition",
    ["All Competitions"] + ALL_COMPETITIONS
)

filtered = matches

if selected_sport != "All Sports":

    filtered = [
        m for m in filtered
        if m["Sport"] == selected_sport
    ]

if selected_competition != "All Competitions":

    filtered = [
        m for m in filtered
        if m["Competition"] == selected_competition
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

# =====================================================
# DASHBOARD
# =====================================================

if page == "Dashboard":

    st.subheader("Main Dashboard")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Matches", len(filtered))
    c2.metric("Upcoming", len(upcoming))
    c3.metric("Live", len(live))
    c4.metric("Completed", len(finished))

    st.divider()

    st.subheader("Live Matches")
    show_matches(live[:10])

    st.divider()

    st.subheader("Upcoming Matches")
    show_matches(upcoming[:15])

    st.divider()

    st.subheader("Latest Results")
    show_matches(finished[:10])

# =====================================================
# UPCOMING
# =====================================================

elif page == "Upcoming Matches":

    st.subheader("Upcoming Fixtures")
    show_matches(upcoming)

# =====================================================
# LIVE
# =====================================================

elif page == "Live Matches":

    st.subheader("Live Matches")
    show_matches(live)

# =========================================
