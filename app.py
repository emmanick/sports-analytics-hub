
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timedelta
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
BASE = "https://site.api.espn.com/apis/site/v2/sports"

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

COMPETITIONS = {
    "Football": {
        "Premier League": "soccer/eng.1",
        "La Liga": "soccer/esp.1",
        "Bundesliga": "soccer/ger.1",
        "Serie A": "soccer/ita.1",
        "Ligue 1": "soccer/fra.1"
    },
    "Basketball": {
        "NBA": "basketball/nba",
        "NCAA Basketball": "basketball/mens-college-basketball",
        "EuroLeague": "basketball/euroleague",
        "EuroCup": "basketball/euro-cup",
        "FIBA Champions League": "basketball/fiba-champions-league"
    },
    "Tennis": {
        "ATP": "tennis/atp"
    },
    "Ice Hockey": {
        "NHL": "hockey/nhl"
    }
}

ALL_COMPETITIONS = {
    competition: path
    for sport in COMPETITIONS.values()
    for competition, path in sport.items()
}

# =====================================================
# STYLING
# =====================================================

st.markdown("""
<style>
.main {
    background-color: #0e1117;
}
.match-card {
    background: #171c27;
    border: 1px solid #303849;
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 12px;
}
.match-title {
    font-size: 17px;
    font-weight: bold;
}
.match-score {
    font-size: 25px;
    font-weight: bold;
    text-align: center;
}
.small-text {
    color: #aab4c5;
    font-size: 12px;
}
</style>
""", unsafe_allow_html=True)

# =====================================================
# HELPERS
# =====================================================

def now_lagos():
    return datetime.now(LAGOS)


def safe_text(value, default="Unknown"):
    if value is None:
        return default
    return str(value)


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def empty_data():
    return pd.DataFrame(columns=[
        "Competition",
        "Event",
        "Home",
        "Away",
        "Home Score",
        "Away Score",
        "Home Numeric",
        "Away Numeric",
        "Date",
        "Status",
        "Venue",
        "Category"
    ])


def event_date(event):
    raw = event.get("date")
    if not raw:
        return None

    try:
        dt = datetime.fromisoformat(
            raw.replace("Z", "+00:00")
        )
        return dt.astimezone(LAGOS)
    except Exception:
        return None


def get_status(event):
    status = event.get("status", {})
    status_type = status.get("type", {})
    return safe_text(
        status_type.get("detail")
        or status_type.get("description")
        or status_type.get("name"),
        "Unknown"
    )


def parse_event(event, competition):
    competitors = (
        event.get("competitions", [{}])[0].get(
            "competitors", []
        )
    )

    if len(competitors) < 2:
        return None

    home = None
    away = None

    for competitor in competitors:
        if competitor.get("homeAway") == "home":
            home = competitor
        elif competitor.get("homeAway") == "away":
            away = competitor

    if home is None or away is None:
        home = competitors[0]
        away = competitors[1]

    home_team = home.get("team", {})
    away_team = away.get("team", {})

    home_name = safe_text(
        home_team.get("displayName")
        or home_team.get("name")
    )

    away_name = safe_text(
        away_team.get("displayName")
        or away_team.get("name")
    )

    home_score = safe_text(home.get("score"), "-")
    away_score = safe_text(away.get("score"), "-")

    home_numeric = number(home.get("score"))
    away_numeric = number(away.get("score"))

    competition_data = event.get("competitions", [{}])[0]
    venue_data = competition_data.get("venue", {})

    dt = event_date(event)

    return {
        "Competition": competition,
        "Event": safe_text(event.get("name")),
        "Home": home_name,
        "Away": away_name,
        "Home Score": home_score,
        "Away Score": away_score,
        "Home Numeric": home_numeric,
        "Away Numeric": away_numeric,
        "Date": dt,
        "Status": get_status(event),
        "Venue": safe_text(venue_data.get("fullName")),
        "Category": (
            "Tennis" if competition == "ATP"
            else "Other"
        )
    }


# =====================================================
# DATA FETCHING
# =====================================================

def fetch_competition(competition, path):
    today = now_lagos().date()

    start_date = today - timedelta(days=30)
    end_date = today + timedelta(days=14)

    date_range = (
        start_date.strftime("%Y%m%d")
        + "-"
        + end_date.strftime("%Y%m%d")
    )

    url = f"{BASE}/{path}/scoreboard"

    try:
        response = requests.get(
            url,
            params={
                "dates": date_range,
                "limit": 500
            },
            headers=HEADERS,
            timeout=20
        )

        response.raise_for_status()
        payload = response.json()

        events = payload.get("events", [])
        rows = []

        for event in events:
            parsed = parse_event(event, competition)

            if parsed:
                rows.append(parsed)

        if not rows:
            return empty_data(), (
                "No match data was returned by this feed."
            )

        df = pd.DataFrame(rows)

        df = df.drop_duplicates(
            subset=["Event", "Date"]
        )

        df = df.sort_values(
            "Date",
            ascending=True,
            na_position="last"
        )

        return df, None

    except requests.exceptions.Timeout:
        return empty_data(), "The data source timed out."

    except requests.exceptions.RequestException as error:
        return empty_data(), f"Could not connect: {error}"

    except Exception as error:
        return empty_data(), f"Data error: {error}"


@st.cache_data(ttl=600, show_spinner=False)
def load_competition(competition, path):
    return fetch_competition(competition, path)


# =====================================================
# MATCH FILTERS
# =====================================================

def get_upcoming(data):
    if data.empty:
        return empty_data()

    current_time = now_lagos()

    return data[
        (data["Date"].notna())
        & (data["Date"] > current_time)
    ].copy()


def get_live(data):
    if data.empty:
        return empty_data()

    keywords = [
        "in progress",
        "live",
        "half",
        "quarter",
        "period",
        "playing"
    ]

    mask = data["Status"].astype(str).str.lower().apply(
        lambda value: any(word in value for word in keywords)
    )

    return data[mask].copy()


def get_results(data):
    if data.empty:
        return empty_data()

    keywords = [
        "final",
        "finished",
        "full time",
        "completed"
    ]

    mask = data["Status"].astype(str).str.lower().apply(
        lambda value: any(word in value for word in keywords)
    )

    return data[mask].copy()


# =====================================================
# MATCH DISPLAY
# =====================================================

def show_matches(data):
    if data.empty:
        st.info("No matches are currently available in this section.")
        return

    for _, match in data.iterrows():
        match_date = match["Date"]

        if pd.notna(match_date):
            date_text = match_date.strftime(
                "%d %b %Y - %H:%M"
            )
        else:
            date_text = "Date unavailable"

        st.markdown(
            f"""
            <div class="match-card">
                <div class="small-text">
                    {match['Competition']} · {date_text}
                </div>
                <div class="match-title">
                    {match['Home']}
                    <span style="color:#8b95a8;"> VS </span>
                    {match['Away']}
                </div>
                <div class="match-score">
                    {match['Home Score']} - {match['Away Score']}
                </div>
                <div class="small-text">
                    {match['Status']}
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )


# =====================================================
# TEAM ANALYSIS
# =====================================================

def get_history(data, team, before=None):
    if data.empty:
        return empty_data()

    history = data[
        (
            (data["Home"] == team)
            | (data["Away"] == team)
        )
        & data["Home Numeric"].notna()
        & data["Away Numeric"].notna()
    ].copy()

    if before is not None:
        history = history[
            history["Date"].notna()
            & (history["Date"] < before)
        ]

    return history.sort_values(
        "Date",
        ascending=False
    ).head(5)


def team_profile(data, team, before=None):
    history = get_history(data, team, before)

    if history.empty:
        return None

    scored = []
    conceded = []

    wins = 0
    draws = 0
    losses = 0

    for _, match in history.iterrows():
        if match["Home"] == team:
            team_score = match["Home Numeric"]
            opponent_score = match["Away Numeric"]
        else:
            team_score = match["Away Numeric"]
            opponent_score = match["Home Numeric"]

        scored.append(team_score)
        conceded.append(opponent_score)

        if team_score > opponent_score:
            wins += 1
        elif team_score == opponent_score:
            draws += 1
        else:
            losses += 1

    return {
        "games": len(history),
        "scored": sum(scored) / len(scored),
        "conceded": sum(conceded) / len(conceded),
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "history": history
    }


def display_team_analysis(data, team, competition):
    st.subheader(team)

    if competition == "ATP":
        st.info(
            "Tennis uses set and game scoring. "
            "This basic team analysis is designed for "
            "numeric team-score sports, so ATP requires "
            "a dedicated tennis scoring model."
        )
        return

    profile = team_profile(data, team)

    if profile is None:
        st.warning(
            "There is not enough completed-match data "
            "to calculate this team's recent averages."
        )
        return

    a, b, c = st.columns(3)

    a.metric(
        "Average scored",
        f"{profile['scored']:.2f}"
    )

    b.metric(
        "Average conceded",
        f"{profile['conceded']:.2f}"
    )

    c.metric(
        "Matches analysed",
        profile["games"]
    )

    st.write(
        f"**Recent record:** "
        f"{profile['wins']} wins, "
        f"{profile['draws']} draws, "
        f"{profile['losses']} losses"
    )

    chart_data = pd.DataFrame({
        "Category": ["Scored", "Conceded"],
        "Average": [
            profile["scored"],
            profile["conceded"]
        ]
    })

    fig = px.bar(
        chart_data,
        x="Category",
        y="Average",
        title="Recent 5-match scoring averages"
    )

    st.plotly_chart(
        fig,
        use_container_width=True
    )

    st.write("Recent matches")

    st.dataframe(
        profile["history"][
            [
                "Date",
                "Home",
                "Away",
                "Home Score",
                "Away Score"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )


# =====================================================
# DAILY ANALYSIS
# =====================================================

def daily_report(match, data):
    st.markdown("---")

    st.subheader(
        f"{match['Home']} vs {match['Away']}"
    )

    if match["Competition"] == "ATP":
        st.info(
            "Tennis match detected. A dedicated set-based "
            "analysis is needed for accurate tennis statistics."
        )
        return

    match_date = match["Date"]

    home_profile = team_profile(
        data,
        match["Home"],
        match_date
    )

    away_profile = team_profile(
        data,
        match["Away"],
        match_date
    )

    if home_profile is None or away_profile is None:
        st.warning(
            "Not enough recent completed-match data "
            "for both teams."
        )
        return

    home_average = (
        home_profile["scored"]
        + away_profile["conceded"]
    ) / 2

    away_average = (
        away_profile["scored"]
        + home_profile["conceded"]
    ) / 2

    combined_average = home_average + away_average

    a, b, c = st.columns(3)

    a.metric(
        "Home estimated average",
        f"{home_average:.2f}"
    )

    b.metric(
        "Away estimated average",
        f"{away_average:.2f}"
    )

    c.metric(
        "Combined estimated average",
        f"{combined_average:.2f}"
    )

    st.write("**Recent data comparison**")

    comparison = pd.DataFrame({
        "Team": [
            match["Home"],
            match["Away"]
        ],
        "Average scored": [
            home_profile["scored"],
            away_profile["scored"]
        ],
        "Average conceded": [
            home_profile["conceded"],
            away_profile["conceded"]
        ]
    })

    st.dataframe(
        comparison,
        use_container_width=True,
        hide_index=True
    )

    st.caption(
        "Educational statistical estimate based on recent "
        "completed matches. It is not a guaranteed result."
    )


# =====================================================
# SIDEBAR
# =====================================================

st.sidebar.title("🐾 SportyClaw AI")

sport = st.sidebar.selectbox(
    "Choose sport",
    list(COMPETITIONS.keys())
)

competition = st.sidebar.selectbox(
    "Choose competition",
    list(COMPETITIONS[sport].keys())
)

page = st.sidebar.radio(
    "Navigation",
    [
        "Dashboard",
        "Upcoming Matches",
        "Live Matches",
        "Results",
        "Team Analysis",
        "Statistics",
        "Daily AI Analysis"
    ]
)

if st.sidebar.button("Refresh all data"):
    st.cache_data.clear()
    st.rerun()

path = COMPETITIONS[sport][competition]

# =====================================================
# LOAD SELECTED COMPETITION
# =====================================================

with st.spinner(f"Loading {competition} data..."):
    data, error_message = load_competition(
        competition,
        path
    )

upcoming = get_upcoming(data)
live = get_live(data)
results = get_results(data)

st.title("🐾 SportyClaw AI")
st.caption(
    f"{sport} · {competition} · "
    f"{now_lagos().strftime('%d %B %Y')}"
)

if error_message:
    st.warning(error_message)

# =====================================================
# DASHBOARD
# =====================================================

if page == "Dashboard":

    st.subheader("Competition dashboard")

    a, b, c, d = st.columns(4)

    a.metric("Total matches", len(data))
    b.metric("Upcoming", len(upcoming))
    c.metric("Live", len(live))
    d.metric("Completed", len(results))

    st.markdown("---")

    st.subheader("Upcoming matches")
    show_matches(upcoming.head(10))

    st.subheader("Live matches")
    show_matches(live.head(10))

    st.subheader("Recent results")
    show_matches(results.tail(10).iloc[::-1])


# =====================================================
# UPCOMING MATCHES
# =====================================================

elif page == "Upcoming Matches":

    st.subheader("Upcoming matches")

    if upcoming.empty:
        st.info(
            "No upcoming matches were returned by this "
            "competition's data feed."
        )
    else:
        show_matches(upcoming)


# =====================================================
# LIVE MATCHES
# =====================================================

elif page == "Live Matches":

    st.subheader("Live matches")

    if live.empty:
        st.info(
            "There are no live matches returned by "
            "this competition's data feed."
        )
    else:
        show_matches(live)


# =====================================================
# RESULTS
# =====================================================

elif page == "Results":

    st.subheader("Completed matches")

    if results.empty:
        st.info(
            "No completed matches were returned by "
            "this competition's data feed."
        )
    else:
        show_matches(
            results.sort_values(
                "Date",
                ascending=False
            )
        )


# =====================================================
# TEAM ANALYSIS
# =====================================================

elif page == "Team Analysis":

    st.subheader("Team analysis")

    if data.empty:
        st.warning(
            "No competition data is available for analysis."
        )
    else:
        teams = sorted(
            set(data["Home"].dropna().tolist())
            | set(data["Away"].dropna().tolist())
        )

        if not teams:
            st.info("No teams were found.")
        else:
            selected_team = st.selectbox(
                "Select a team",
                teams
            )

            display_team_analysis(
                data,
                selected_team,
                competition
            )


# =====================================================
# STATISTICS
# =====================================================

elif page == "Statistics":

    st.subheader("Competition statistics")

    if results.empty:
        st.info(
            "There is not enough completed-match data "
            "to display statistics."
        )
    else:
        stats = results.copy()

        stats["Total Score"] = (
            stats["Home Numeric"]
            + stats["Away Numeric"]
        )

        numeric_stats = stats.dropna(
            subset=["Total Score"]
        )

        if numeric_stats.empty:
            st.info(
                "The available results do not contain "
                "numeric scores for this chart."
            )
        else:
            average_score = numeric_stats[
                "Total Score"
            ].mean()

            highest_score = numeric_stats[
                "Total Score"
            ].max()

            lowest_score = numeric_stats[
                "Total Score"
            ].min()

            a, b, c = st.columns(3)

            a.metric(
                "Average combined score",
                f"{average_score:.2f}"
            )

            b.metric(
                "Highest combined score",
                f"{highest_score:.2f}"
            )

            c.metric(
                "Lowest combined score",
                f"{lowest_score:.2f}"
            )

            fig = px.histogram(
                numeric_stats,
                x="Total Score",
                title="Distribution of combined match scores",
                nbins=15
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

            st.subheader("Completed match dataset")

            st.dataframe(
                numeric_stats[
                    [
                        "Competition",
                    
