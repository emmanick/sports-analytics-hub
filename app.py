
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timezone

# ==================================================
# CONFIGURATION
# ==================================================

st.set_page_config(
    page_title="Sports Analytics Hub V2",
    page_icon="🏆",
    layout="wide"
)

SPORTS = {
    "Football": "football",
    "Basketball": "basketball",
    "Tennis": "tennis",
    "NHL Ice Hockey": "nhl"
}

# ==================================================
# DESIGN
# ==================================================

st.markdown("""
<style>
.stApp {
    background: #0b1120;
    color: #ffffff;
}
section[data-testid="stSidebar"] {
    background: #111827;
}
div[data-testid="stMetric"] {
    background: #172235;
    border: 1px solid #26354c;
    padding: 14px;
    border-radius: 12px;
}
.match-card {
    background: #172235;
    border: 1px solid #26354c;
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 12px;
}
.muted {
    color: #94a3b8;
    font-size: 13px;
}
</style>
""", unsafe_allow_html=True)

# ==================================================
# HTTP AND DATA HELPERS
# ==================================================

@st.cache_data(ttl=300, show_spinner=False)
def fetch_json(url, params=None):
    response = requests.get(
        url,
        params=params,
        timeout=25,
        headers={"User-Agent": "SportsAnalyticsHub/2.0"}
    )
    response.raise_for_status()
    return response.json()


def extract_list(data):
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in ["matches", "data", "events", "results"]:
            if isinstance(data.get(key), list):
                return data[key]

    return []


def team_name(team, fallback="Unknown team"):
    if isinstance(team, str):
        return team

    if isinstance(team, dict):
        for key in ["name", "title", "displayName"]:
            if team.get(key):
                return str(team[key])

        common = team.get("commonName")

        if isinstance(common, dict):
            return common.get("default", fallback)

        if isinstance(common, str):
            return common

        return team.get("abbrev", fallback)

    return fallback


def valid_score(value):
    if value is None or value == "":
        return None

    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def parse_datetime(value):
    if not value:
        return None

    try:
        dt = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


# ==================================================
# SPORT SCORE FEED
# ==================================================

@st.cache_data(ttl=300, show_spinner=False)
def load_sportscore(sport):
    url = "https://sportscore.com/api/widget/matches/"

    data = fetch_json(
        url,
        {"sport": sport, "limit": 100}
    )

    return extract_list(data)


def normalize_sportscore(matches):
    rows = []

    for match in matches:
        if not isinstance(match, dict):
            continue

        home = team_name(match.get("home"), "Home")
        away = team_name(match.get("away"), "Away")

        home_score = valid_score(
            match.get("home_score")
        )
        away_score = valid_score(
            match.get("away_score")
        )

        status = str(
            match.get("status")
            or match.get("state")
            or ""
        )

        date_value = (
            match.get("date")
            or match.get("start_time")
            or match.get("datetime")
        )

        dt = parse_datetime(date_value)

        rows.append({
            "Date": date_value or "Unknown",
            "Date UTC": dt,
            "Home Team": home,
            "Away Team": away,
            "Home Score": home_score,
            "Away Score": away_score,
            "Status": status,
            "Sport": "SportScore"
        })

    return rows


# ==================================================
# NHL FEED
# ==================================================

@st.cache_data(ttl=300, show_spinner=False)
def load_nhl():
    return fetch_json(
        "https://api-web.nhle.com/v1/schedule/now"
    )


def normalize_nhl(data):
    rows = []

    for day in data.get("gameWeek", []):
        for game in day.get("games", []):

            home = game.get("homeTeam", {})
            away = game.get("awayTeam", {})

            rows.append({
                "Date": game.get("gameDate", ""),
                "Date UTC": parse_datetime(
                    game.get("startTimeUTC")
                ),
                "Home Team": team_name(home, "Home"),
                "Away Team": team_name(away, "Away"),
                "Home Score": valid_score(home.get("score")),
                "Away Score": valid_score(away.get("score")),
                "Status": game.get("gameState", ""),
                "Sport": "NHL"
            })

    return rows


# ==================================================
# MATCH STATUS
# ==================================================

def classify_match(row):
    status = str(row["Status"]).strip().upper()

    live_words = [
        "LIVE", "IN_PROGRESS", "IN PROGRESS",
        "1ST", "2ND", "3RD", "PERIOD"
    ]

    finished_words = [
        "FINISHED", "FT", "FULL TIME",
        "COMPLETED", "FINAL", "OFF", "ENDED"
    ]

    if any(word in status for word in live_words):
        return "Live"

    if any(word in status for word in finished_words):
        return "Results"

    if row["Home Score"] is not None and row["Away Score"] is not None:
        if status in ["LIVE", "IN_PROGRESS"]:
            return "Live"

    dt = row["Date UTC"]

    if dt:
        now = datetime.now(timezone.utc)

        if dt > now:
            return "Upcoming"

    if status in ["SCHEDULED", "NS", "NOT_STARTED", "FUT"]:
        return "Upcoming"

    if status in ["PRE", ""]:
        return "Upcoming" if dt and dt > datetime.now(timezone.utc) else "Unknown"

    return "Unknown"


def make_dataframe(rows):
    columns = [
        "Date", "Date UTC", "Home Team", "Away Team",
        "Home Score", "Away Score", "Status", "Sport"
    ]

    df = pd.DataFrame(rows, columns=columns)

    if not df.empty:
        df["Category"] = df.apply(classify_match, axis=1)

    return df


# ==================================================
# LOAD MATCHES
# ==================================================

def get_matches(sport):
    if sport == "NHL Ice Hockey":
        return make_dataframe(normalize_nhl(load_nhl()))

    raw = load_sportscore(SPORTS[sport])
    return make_dataframe(normalize_sportscore(raw))


# ==================================================
# MATCH CARD
# ==================================================

def show_match_card(row):
    home_score = (
        "—" if pd.isna(row["Home Score"])
        else str(int(row["Home Score"]))
        if row["Home Score"].is_integer()
        else str(row["Home Score"])
    )

    away_score = (
        "—" if pd.isna(row["Away Score"])
        else str(int(row["Away Score"]))
        if row["Away Score"].is_integer()
        else str(row["Away Score"])
    )

    st.markdown(
        f"""
        <div class="match-card">
            <div class="muted">
                📅 {row['Date']} &nbsp; | &nbsp; {row['Category']}
            </div>
            <br>
            <b>🏠 {row['Home Team']}</b>
            <span style="float:right">{home_score}</span>
            <hr style="border-color:#334155">
            <b>✈️ {row['Away Team']}</b>
            <span style="float:right">{away_score}</span>
        </div>
        """,
        unsafe_allow_html=True
    )


# ==================================================
# STATISTICS ENGINE
# ==================================================

def completed_matches(df):
    if df.empty:
        return df

    return df[
        (df["Category"] == "Results")
        & df["Home Score"].notna()
        & df["Away Score"].notna()
    ].copy()


def team_statistics(df, selected_team):
    records = []

    for _, row in df.iterrows():

        if row["Home Team"] == selected_team:
            scored = row["Home Score"]
            conceded = row["Away Score"]

        elif row["Away Team"] == selected_team:
            scored = row["Away Score"]
            conceded = row["Home Score"]

        else:
            continue

        if pd.isna(scored) or pd.isna(conceded):
            continue

        records.append({
            "Date": row["Date"],
            "Opponent": (
                row["Away Team"]
                if row["Home Team"] == selected_team
                else row["Home Team"]
            ),
            "Scored": scored,
            "Conceded": conceded,
            "Total": scored + conceded,
            "Result": (
                "W" if scored > conceded
                else "L" if scored < conceded
                else "D"
            )
        })

    result = pd.DataFrame(records)

    if not result.empty:
        result = result.tail(5)

    return result


# ==================================================
# HEADER AND SIDEBAR
# ==================================================

st.title("🏆 SPORTS ANALYTICS HUB")
st.caption("Multi-sport fixtures, results and statistics")

st.sidebar.title("Navigation")

sport = st.sidebar.selectbox(
    "Select sport",
    list(SPORTS.keys())
)

page = st.sidebar.radio(
    "Choose section",
    [
        "Upcoming Matches",
        "Live Matches",
        "Results",
        "Statistics"
    ]
)

if st.sidebar.button("🔄 Refresh all data"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.caption("Data refresh interval: 5 minutes")

# ==================================================
# FETCH SELECTED SPORT
# ==================================================

try:
    with st.spinner(f"Loading {sport} data..."):
        df = get_matches(sport)

except requests.RequestException as error:
    st.error(f"Data connection failed: {error}")
    st.stop()

except Exception as error:
    st.error(f"Could not process the data: {error}")
    st.stop()

if df.empty:
    st.warning("No matches were returned by the data provider.")
    st.stop()

# ==================================================
# DASHBOARD METRICS
# ==================================================

st.subheader(f"{sport} Overview")

c1, c2, c3, c4 = st.columns(4)

c1.metric("All matches", len(df))
c2.metric("Upcoming", len(df[df["Category"] == "Upcoming"]))
c3.metric("Live", len(df[df["Category"] == "Live"]))
c4.metric("Results", len(df[df["Category"] == "Results"]))

st.divider()

# ==================================================
# UPCOMING MATCHES
# ==================================================

if page == "Upcoming Matches":

    st.subheader("📅 Upcoming Matches")

    upcoming = df[df["Category"] == "Upcoming"].copy()

    if not upcoming.empty:
        for _, row in upcoming.iterrows():
            show_match_card(row)
    else:
        st.info(
            "No upcoming matches were identified in the current feed."
        )

# ==================================================
# LIVE MATCHES
# ==================================================

elif page == "Live Matches":

    st.subheader("🔴 Live Matches")

    live = df[df["Category"] == "Live"]

    if not live.empty:
        for _, row in live.iterrows():
            show_match_card(row)
    else:
        st.info("No live matches found right now.")

# ==================================================
# RESULTS
# ==================================================

elif page == "Results":

    st.subheader("🏁 Completed Matches")

    results = completed_matches(df)

    if not results.empty:
        for _, row in results.iterrows():
            show_match_card(row)
    else:
        st.info("No completed matches with valid scores found.")

# ==================================================
# STATISTICS
# ==================================================

elif page == "Statistics":

    st.subheader("📊 Team Statistics")

    results = completed_matches(df)

    if results.empty:
        st.info(
            "Statistics will appear when completed matches "
            "with valid scores are available."
        )

    else:

        teams = sorted(set(
            results["Home Team"].dropna().tolist()
            + results["Away Team"].dropna().tolist()
        ))

        selected_team = st.selectbox(
            "Choose a team or player",
            teams
        )

        stats = team_statistics(results, selected_team)

        if not stats.empty:

            st.markdown("### Last five available completed matches")

            st.dataframe(
                stats,
                use_container_width=True,
                hide_index=True
            )

            st.markdown("### Scoring averages")

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Average scored",
                round(stats["Scored"].mean(), 2)
            )

            col2.metric(
                "Average conceded",
                round(stats["Conceded"].mean(), 2)
            )

            col3.metric(
                "Average combined",
                round(stats["Total"].mean(), 2)
            )

            chart_data = stats.melt(
                id_vars=["Opponent"],
                value_vars=["Scored", "Conceded"],
                var_name="Metric",
                value_name="Points"
            )

            fig = px.bar(
                chart_data,
                x="Opponent",
                y="Points",
                color="Metric",
                barmode="group",
                title=f"{selected_team}: Scoring comparison"
            )

            fig.update_layout(
                paper_bgcolor="#0b1120",
                plot_bgcolor="#172235",
                font_color="white"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

        else:
            st.info("Not enough valid results for this team.")

# ==================================================
# FOOTER
# ==================================================

st.divider()

st.caption(
    "Sports Analytics Hub V2 | Educational sports statistics"
)

st.caption(
    "Football, Basketball and Tennis data: SportScore. "
    "NHL data: NHL public schedule."
)

