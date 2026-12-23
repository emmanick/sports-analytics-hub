
import streamlit as st
import pandas as pd
import requests
from datetime import datetime

# =====================================
# PAGE CONFIGURATION
# =====================================

st.set_page_config(
    page_title="Sports Analytics Hub",
    page_icon="⚽",
    layout="wide"
)

# =====================================
# DARK DASHBOARD DESIGN
# =====================================

st.markdown("""
<style>
.stApp {
    background-color: #0b1120;
    color: #ffffff;
}

section[data-testid="stSidebar"] {
    background-color: #111827;
}

.match-card {
    background-color: #172235;
    border: 1px solid #26354c;
    border-radius: 12px;
    padding: 18px;
    margin-bottom: 12px;
}

.team-name {
    font-size: 19px;
    font-weight: bold;
    color: white;
}

.match-info {
    color: #9ca3af;
    font-size: 13px;
}

h1, h2, h3 {
    color: white;
}
</style>
""", unsafe_allow_html=True)

# =====================================
# HEADER
# =====================================

st.title("🏆 SPORTS ANALYTICS HUB")
st.caption("Worldwide sports fixtures and statistical analysis")

st.divider()

# =====================================
# SPORTS SELECTION
# =====================================

sports = [
    "Football",
    "Basketball",
    "Tennis",
    "NHL Ice Hockey"
]

selected_sport = st.sidebar.selectbox(
    "Choose Sport",
    sports
)

st.sidebar.divider()
st.sidebar.caption("Sports Analytics Hub")
st.sidebar.caption("Educational statistics dashboard")

# =====================================
# DATA FUNCTIONS
# =====================================

@st.cache_data(ttl=300)
def load_sportscore(sport):

    url = "https://sportscore.com/api/widget/matches/"

    response = requests.get(
        url,
        params={
            "sport": sport,
            "limit": 30
        },
        timeout=25
    )

    response.raise_for_status()
    data = response.json()

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in ["matches", "data", "events", "results"]:
            if isinstance(data.get(key), list):
                return data[key]

    return []


@st.cache_data(ttl=300)
def load_nhl():

    url = "https://api-web.nhle.com/v1/schedule/now"

    response = requests.get(
        url,
        timeout=25
    )

    response.raise_for_status()
    return response.json()


# =====================================
# TEAM NAME FUNCTION
# =====================================

def get_team_name(team, fallback):

    if isinstance(team, str):
        return team

    if isinstance(team, dict):

        for key in ["name", "title", "displayName"]:
            if team.get(key):
                return str(team[key])

        common = team.get("commonName")

        if isinstance(common, dict):
            return common.get("default", fallback)

        return team.get("abbrev", fallback)

    return fallback


# =====================================
# MATCH CARD
# =====================================

def show_match_card(
    home,
    away,
    date="Date unavailable",
    status="Status unavailable",
    home_score=None,
    away_score=None
):

    home_score = (
        "—" if home_score is None or home_score == ""
        else home_score
    )

    away_score = (
        "—" if away_score is None or away_score == ""
        else away_score
    )

    st.markdown(
        f"""
        <div class="match-card">
            <div class="match-info">
                📅 {date} &nbsp; | &nbsp; {status}
            </div>
            <br>
            <div class="team-name">
                🏠 {home} &nbsp; {home_score}
            </div>
            <div style="color:#64748b; padding:8px 0;">
                VS
            </div>
            <div class="team-name">
                ✈️ {away} &nbsp; {away_score}
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )


# =====================================
# NHL FIXTURES
# =====================================

def display_nhl():

    st.subheader("🏒 NHL Ice Hockey Fixtures")

    try:

        with st.spinner("Loading NHL fixtures..."):

            data = load_nhl()

        games = []

        for day in data.get("gameWeek", []):

            for game in day.get("games", []):

                away = game.get("awayTeam", {})
                home = game.get("homeTeam", {})

                away_name = get_team_name(
                    away,
                    "Away Team"
                )

                home_name = get_team_name(
                    home,
                    "Home Team"
                )

                games.append({
                    "Date": game.get("gameDate", ""),
                    "Away Team": away_name,
                    "Away Score": away.get("score"),
                    "Home Team": home_name,
                    "Home Score": home.get("score"),
                    "Status": game.get("gameState", "Scheduled")
                })

        if games:

            st.success(f"Loaded {len(games)} NHL games")

            for game in games:

                show_match_card(
                    home=game["Home Team"],
                    away=game["Away Team"],
                    date=game["Date"],
                    status=game["Status"],
                    home_score=game["Home Score"],
                    away_score=game["Away Score"]
                )

        else:

            st.info("No NHL fixtures found right now.")

    except Exception as e:

        st.error(f"NHL connection error: {e}")


# =====================================
# FOOTBALL, BASKETBALL AND TENNIS
# =====================================

def display_other_sports():

    sport_codes = {
        "Football": "football",
        "Basketball": "basketball",
        "Tennis": "tennis"
    }

    sport_code = sport_codes[selected_sport]

    st.subheader(f"🏟️ {selected_sport} Fixtures")

    try:

        with st.spinner(f"Loading {selected_sport} fixtures..."):

            matches = load_sportscore(sport_code)

        if matches:

            st.success(f"Loaded {len(matches)} matches")

            for match in matches:

                if not isinstance(match, dict):
                    continue

                home = get_team_name(
                    match.get("home"),
                    "Home Team"
                )

                away = get_team_name(
                    match.get("away"),
                    "Away Team"
                )

                date = (
                    match.get("date")
                    or match.get("start_time")
                    or "Date unavailable"
                )

                status = (
                    match.get("status")
                    or match.get("state")
                    or "Status unavailable"
                )

                show_match_card(
                    home=home,
                    away=away,
                    date=date,
                    status=status,
                    home_score=match.get("home_score"),
                    away_score=match.get("away_score")
                )

        else:

            st.info("No fixtures returned right now.")

    except Exception as e:

        st.error(f"Connection error: {e}")


# =====================================
# REFRESH BUTTON
# =====================================

if st.sidebar.button("🔄 Refresh Fixtures"):

    st.cache_data.clear()
    st.rerun()


# =====================================
# MAIN DISPLAY
# =====================================

if selected_sport == "NHL Ice Hockey":

    display_nhl()

else:

    display_other_sports()


# =====================================
# FOOTER
# =====================================

st.divider()

st.caption(
    "Sports Analytics Hub | Educational sports statistics"
)

st.caption(
    "Football, Basketball and Tennis data: "
    "SportScore"
)

st.caption(
    "NHL schedule data: NHL"
)
