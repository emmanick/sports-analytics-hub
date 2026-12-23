
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timedelta, timezone

# ==========================================
# SPORTYCLAW AI
# ==========================================

st.set_page_config(
    page_title="SportyClaw AI",
    page_icon="🐾",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background: #080d18;
    color: #f1f5f9;
}
section[data-testid="stSidebar"] {
    background: #101827;
}
.match-card {
    background: #121d30;
    border: 1px solid #263750;
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 12px;
}
.small-muted {
    color: #94a3b8;
    font-size: 13px;
}
div[data-testid="stMetric"] {
    background: #121d30;
    border: 1px solid #263750;
    padding: 12px;
    border-radius: 12px;
}
h1, h2, h3 {
    color: #60a5fa;
}
</style>
""", unsafe_allow_html=True)

st.title("🐾 SPORTYCLAW AI")
st.caption("Intelligent sports statistics and match analysis")

# ==========================================
# DATA SETTINGS
# ==========================================

SPORTS = {
    "Football": {
        "path": "soccer/eng.1",
        "label": "English Premier League"
    },
    "Basketball": {
        "path": "basketball/nba",
        "label": "NBA"
    },
    "Tennis": {
        "path": "tennis/atp",
        "label": "ATP Tennis"
    },
    "NHL Ice Hockey": {
        "path": "hockey/nhl",
        "label": "NHL"
    }
}

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports"


# ==========================================
# DATA FETCHING
# ==========================================

@st.cache_data(ttl=300, show_spinner=False)
def fetch_events(sport_path, days_back=0, days_forward=7):

    today = datetime.now(timezone.utc).date()

    start = today - timedelta(days=days_back)
    end = today + timedelta(days=days_forward)

    date_range = (
        start.strftime("%Y%m%d")
        + "-"
        + end.strftime("%Y%m%d")
    )

    url = f"{BASE_URL}/{sport_path}/scoreboard"

    try:
        response = requests.get(
            url,
            params={"dates": date_range, "limit": 100},
            timeout=20,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        response.raise_for_status()
        data = response.json()

        events = data.get("events", [])

        rows = []

        for event in events:

            competitions = event.get("competitions", [])

            if not competitions:
                continue

            competition = competitions[0]

            competitors = competition.get("competitors", [])

            if len(competitors) < 2:
                continue

            home = next(
                (x for x in competitors if x.get("homeAway") == "home"),
                competitors[0]
            )

            away = next(
                (x for x in competitors if x.get("homeAway") == "away"),
                competitors[1]
            )

            status_info = event.get("status", {}).get("type", {})

            state = str(status_info.get("state", "")).lower()
            status = str(status_info.get("description", "Unknown"))

            def get_score(team):
                value = team.get("score")
                try:
                    return float(value) if value not in (None, "") else None
                except (TypeError, ValueError):
                    return None

            rows.append({
                "Sport": sport_path,
                "Event": event.get("name", "Match"),
                "Home": home.get("team", {}).get("displayName", "Home"),
                "Away": away.get("team", {}).get("displayName", "Away"),
                "Home Score": get_score(home),
                "Away Score": get_score(away),
                "Date": event.get("date", ""),
                "State": state,
                "Status": status,
                "Venue": competition.get("venue", {}).get("fullName", "Not available")
            })

        return pd.DataFrame(rows), None

    except Exception as error:
        return pd.DataFrame(), str(error)


# ==========================================
# MATCH CLASSIFICATION
# ==========================================

def classify_match(row):

    state = str(row["State"]).lower()

    if state == "in":
        return "Live"

    if state == "post":
        return "Results"

    if state == "pre":
        return "Upcoming"

    return "Unknown"


def format_score(value):

    if pd.isna(value):
        return "—"

    try:
        number = float(value)
        return str(int(number)) if number.is_integer() else str(number)
    except (TypeError, ValueError):
        return str(value)


def prepare_matches(df):

    if df.empty:
        return df

    result = df.copy()

    result["Category"] = result.apply(classify_match, axis=1)

    result["Date"] = pd.to_datetime(
        result["Date"],
        errors="coerce",
        utc=True
    )

    return result


# ==========================================
# MATCH CARDS
# ==========================================

def show_matches(df):

    if df.empty:
        st.info("No matches were returned by the data provider for this period.")
        return

    for _, match in df.sort_values(
        "Date", na_position="last"
    ).iterrows():

        date_text = (
            match["Date"].strftime("%d %b %Y, %H:%M UTC")
            if pd.notna(match["Date"])
            else "Date unavailable"
        )

        home_score = format_score(match["Home Score"])
        away_score = format_score(match["Away Score"])

        st.markdown(f"""
        <div class="match-card">
            <div class="small-muted">
                {date_text} | {match["Status"]}
            </div>
            <h4>{match["Home"]} &nbsp; {home_score}</h4>
            <h4>{match["Away"]} &nbsp; {away_score}</h4>
            <div class="small-muted">
                Venue: {match["Venue"]}
            </div>
        </div>
        """, unsafe_allow_html=True)


# ==========================================
# STATISTICAL ANALYSIS
# ==========================================

def calculate_team_stats(df, team):

    completed = df[
        (df["Category"] == "Results") &
        (
            (df["Home"] == team) |
            (df["Away"] == team)
        )
    ].copy()

    if completed.empty:
        return None

    completed = completed.dropna(
        subset=["Home Score", "Away Score"]
    )

    if completed.empty:
        return None

    completed = completed.sort_values(
        "Date", ascending=False
    ).head(5)

    scored = []
    conceded = []

    for _, match in completed.iterrows():

        if match["Home"] == team:
            scored.append(match["Home Score"])
            conceded.append(match["Away Score"])
        else:
            scored.append(match["Away Score"])
            conceded.append(match["Home Score"])

    if not scored:
        return None

    return {
        "Games": len(scored),
        "Scored": round(sum(scored) / len(scored), 2),
        "Conceded": round(sum(conceded) / len(conceded), 2),
        "Combined": round(
            (sum(scored) + sum(conceded)) / len(scored), 2
        ),
        "Results": completed
    }


def analyse_team(df, team):

    stats = calculate_team_stats(df, team)

    if not stats:
        st.warning(
            "Not enough completed match data to analyse this team."
        )
        return

    st.subheader(f"🐾 {team} Analysis")

    a, b, c, d = st.columns(4)

    a.metric("Games analysed", stats["Games"])
    b.metric("Average scored", stats["Scored"])
    c.metric("Average conceded", stats["Conceded"])
    d.metric("Combined average", stats["Combined"])

    st.markdown("### Recent match history")

    history = stats["Results"][
        ["Date", "Home", "Away", "Home Score", "Away Score"]
    ].copy()

    st.dataframe(
        history,
        use_container_width=True,
        hide_index=True
    )

    chart_data = pd.DataFrame({
        "Category": ["Scored", "Conceded"],
        "Average": [stats["Scored"], stats["Conceded"]]
    })

    fig = px.bar(
        chart_data,
        x="Category",
        y="Average",
        title="Recent scoring performance"
    )

    fig.update_layout(
        paper_bgcolor="#121d30",
        plot_bgcolor="#121d30",
        font_color="white"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.markdown("### SportyClaw statistical insight")

    if stats["Scored"] > stats["Conceded"]:
        st.success(
            "This team has scored more per game than it has conceded "
            "across the available recent matches."
        )
    elif stats["Scored"] < stats["Conceded"]:
        st.warning(
            "This team has conceded more per game than it has scored "
            "across the available recent matches."
        )
    else:
        st.info(
            "This team's average scoring and conceding figures are equal."
        )


# ==========================================
# SIDEBAR
# ==========================================

st.sidebar.title("🐾 SportyClaw")

sport = st.sidebar.selectbox(
    "Choose a sport",
    list(SPORTS.keys())
)

page = st.sidebar.radio(
    "Navigation",
    [
        "Dashboard",
        "Upcoming Matches",
        "Live Matches",
        "Results",
        "Team Analysis",
        "Statistics"
    ]
)

st.sidebar.markdown("---")
st.sidebar.caption("Data refreshes every 5 minutes.")

# ==========================================
# LOAD SELECTED SPORT
# ==========================================

sport_path = SPORTS[sport]["path"]

st.title(sport)
st.caption(SPORTS[sport]["label"])

with st.spinner("Loading real match data..."):
    raw_df, error = fetch_events(
        sport_path,
        days_back=30,
        days_forward=7
    )

df = prepare_matches(raw_df)

if error:
    st.error("The data provider could not be reached.")
    st.caption(error)

if df.empty:
    st.warning(
        "No match data is currently available from this feed. "
        "Try refreshing later."
    )

else:

    upcoming = df[df["Category"] == "Upcoming"]
    live = df[df["Category"] == "Live"]
    results = df[df["Category"] == "Results"]

    # ======================================
    # DASHBOARD
    # ======================================

    if page == "Dashboard":

        st.subheader("Your sports command centre")

        a, b, c, d = st.columns(4)

        a.metric("Upcoming", len(upcoming))
        b.metric("Live", len(live))
        c.metric("Completed", len(results))
        d.metric("Total loaded", len(df))

        st.markdown("### Live matches")
        show_matches(live.head(5))

        st.markdown("### Upcoming matches")
        show_matches(upcoming.head(10))

        st.markdown("### Recent results")
        show_matches(results.head(10))

    # ======================================
    # UPCOMING
    # ======================================

    elif page == "Upcoming Matches":

        st.subheader("📅 Upcoming matches")
        show_matches(upcoming)

    # ======================================
    # LIVE
    # ======================================

    elif page == "Live Matches":

        st.subheader("🔴 Live matches")
        show_matches(live)

    # ======================================
    # RESULTS
    # ======================================

    elif page == "Results":

        st.subheader("🏁 Completed matches")
        show_matches(results)

    # ======================================
    # TEAM ANALYSIS
    # ======================================

    elif page == "Team Analysis":

        teams = sorted(
            set(df["Home"].dropna()) |
            set(df["Away"].dropna())
        )

        if not teams:
            st.info("No teams are available.")
        else:
            selected_team = st.selectbox(
                "Select a team or player",
                teams
            )

            analyse_team(df, selected_team)

    # ======================================
    # STATISTICS
    # ======================================

    elif page == "Statistics":

        st.subheader("📊 Sports statistics")

        if results.empty:
            st.info(
                "Completed matches are needed to generate statistics."
            )
        else:

            st.metric(
                "Completed matches available",
                len(results)
            )

            st.markdown("### Match data")

            st.dataframe(
                results[
                    [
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

            st.markdown("### Average combined score")

            valid = results.dropna(
                subset=["Home Score", "Away Score"]
            ).copy()

            if not valid.empty:

                valid["Combined Score"] = (
                    valid["Home Score"] + valid["Away Score"]
                )

                average = valid["Combined Score"].mean()

                st.metric(
                    "Average combined score",
                    round(average, 2)
                )

                fig = px.histogram(
                    valid,
                    x="Combined Score",
                    nbins=12,
                    title="Distribution of combined match scores"
                )

                fig.update_layout(
                    paper_bgcolor="#121d30",
                    plot_bgcolor="#121d30",
                    font_color="white"
                )

                st.plotly_chart(
                    fig,
                    use_container_width=True
                )

st.markdown("---")
st.caption(
    "SportyClaw AI Demo | Statistical analysis for educational use. "
    "Data supplied by ESPN's public scoreboard endpoints."
)
