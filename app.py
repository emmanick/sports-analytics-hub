
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# ==========================================
# SPORTYCLAW AI
# ==========================================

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
    name: path
    for group in COMPETITIONS.values()
    for name, path in group.items()
}

# ==========================================
# STYLE
# ==========================================

st.markdown("""
<style>
.stApp {
    background-color: #10141e;
}
.match-card {
    background-color: #1b2230;
    border: 1px solid #303b50;
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 12px;
}
.team-name {
    font-size: 17px;
    font-weight: 700;
}
.score {
    font-size: 25px;
    font-weight: 800;
    text-align: center;
}
.match-info {
    color: #aab5c7;
    font-size: 12px;
}
</style>
""", unsafe_allow_html=True)

# ==========================================
# HELPERS
# ==========================================

def now():
    return datetime.now(LAGOS)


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
        "State",
        "Venue"
    ])


def safe_number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_date(value):
    if not value:
        return None

    try:
        result = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
        return result.astimezone(LAGOS)
    except Exception:
        return None


def parse_event(event, competition):
    competitions = event.get("competitions", [])

    if not competitions:
        return None

    match = competitions[0]
    competitors = match.get("competitors", [])

    if len(competitors) < 2:
        return None

    home = None
    away = None

    for team in competitors:
        if team.get("homeAway") == "home":
            home = team
        elif team.get("homeAway") == "away":
            away = team

    if home is None or away is None:
        home = competitors[0]
        away = competitors[1]

    home_name = home.get("team", {}).get(
        "displayName", "Home"
    )

    away_name = away.get("team", {}).get(
        "displayName", "Away"
    )

    status_info = event.get("status", {})
    status_type = status_info.get("type", {})

    venue = match.get("venue", {}).get(
        "fullName", "Unknown"
    )

    return {
        "Competition": competition,
        "Event": event.get("name", "Match"),
        "Home": home_name,
        "Away": away_name,
        "Home Score": str(home.get("score", "-")),
        "Away Score": str(away.get("score", "-")),
        "Home Numeric": safe_number(home.get("score")),
        "Away Numeric": safe_number(away.get("score")),
        "Date": parse_date(event.get("date")),
        "Status": status_type.get(
            "detail",
            status_type.get("description", "Unknown")
        ),
        "State": status_type.get("state", ""),
        "Venue": venue
    }


# ==========================================
# FETCH MATCHES
# ==========================================

@st.cache_data(ttl=600, show_spinner=False)
def load_competition(competition, path):

    today = now().date()

    start = today - timedelta(days=30)
    end = today + timedelta(days=14)

    date_range = (
        start.strftime("%Y%m%d")
        + "-"
        + end.strftime("%Y%m%d")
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
            row = parse_event(event, competition)

            if row:
                rows.append(row)

        if not rows:
            return empty_data(), "No matches returned by this feed."

        df = pd.DataFrame(rows)

        df = df.drop_duplicates(
            subset=["Event", "Date"]
        )

        return df, None

    except requests.exceptions.Timeout:
        return empty_data(), "The data source timed out."

    except requests.exceptions.RequestException as error:
        return empty_data(), f"Connection error: {error}"

    except Exception as error:
        return empty_data(), f"Data error: {error}"


# ==========================================
# MATCH FILTERS
# ==========================================

def upcoming_matches(df):
    if df.empty:
        return empty_data()

    return df[
        (df["State"] == "pre")
        | (
            (df["State"] == "")
            & (df["Date"].notna())
            & (df["Date"] > now())
        )
    ].copy()


def live_matches(df):
    if df.empty:
        return empty_data()

    return df[
        df["State"] == "in"
    ].copy()


def completed_matches(df):
    if df.empty:
        return empty_data()

    return df[
        df["State"] == "post"
    ].copy()


# ==========================================
# MATCH CARDS
# ==========================================

def show_matches(df):

    if df.empty:
        st.info("No matches available in this section.")
        return

    for _, match in df.iterrows():

        match_date = match["Date"]

        if pd.notna(match_date):
            date_text = match_date.strftime(
                "%d %b %Y | %H:%M"
            )
        else:
            date_text = "Date unavailable"

        st.markdown(
            f"""
            <div class="match-card">
                <div class="match-info">
                    {match['Competition']} |
                    {date_text}
                </div>
                <div class="team-name">
                    {match['Home']}
                    <span style="color:#8b98ad;"> VS </span>
                    {match['Away']}
                </div>
                <div class="score">
                    {match['Home Score']} -
                    {match['Away Score']}
                </div>
                <div class="match-info">
                    {match['Status']}
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )


# ==========================================
# TEAM STATISTICS
# ==========================================

def team_history(df, team, before=None):

    if df.empty:
        return empty_data()

    history = df[
        (
            (df["Home"] == team)
            | (df["Away"] == team)
        )
        & (df["State"] == "post")
        & df["Home Numeric"].notna()
        & df["Away Numeric"].notna()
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


def team_profile(df, team, before=None):

    history = team_history(df, team, before)

    if history.empty:
        return None

    scored = []
    conceded = []

    wins = 0
    draws = 0
    losses = 0

    for _, match in history.iterrows():

        if match["Home"] == team:
            own = match["Home Numeric"]
            opponent = match["Away Numeric"]
        else:
            own = match["Away Numeric"]
            opponent = match["Home Numeric"]

        scored.append(own)
        conceded.append(opponent)

        if own > opponent:
            wins += 1
        elif own == opponent:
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


# ==========================================
# DAILY ANALYSIS
# ==========================================

def analyse_match(match, df):

    if match["Competition"] == "ATP":
        st.info(
            "Tennis needs a separate set-based scoring model. "
            "This numeric team-score analysis does not apply."
        )
        return

    home = team_profile(
        df,
        match["Home"],
        match["Date"]
    )

    away = team_profile(
        df,
        match["Away"],
        match["Date"]
    )

    if home is None or away is None:
        st.warning(
            "Insufficient recent completed-match data "
            "for both teams."
        )
        return

    home_estimate = (
        home["scored"] + away["conceded"]
    ) / 2

    away_estimate = (
        away["scored"] + home["conceded"]
    ) / 2

    total_estimate = home_estimate + away_estimate

    a, b, c = st.columns(3)

    a.metric(
        "Home estimated average",
        f"{home_estimate:.2f}"
    )

    b.metric(
        "Away estimated average",
        f"{away_estimate:.2f}"
    )

    c.metric(
        "Combined estimated average",
        f"{total_estimate:.2f}"
    )

    comparison = pd.DataFrame({
        "Team": [
            match["Home"],
            match["Away"]
        ],
        "Recent average scored": [
            home["scored"],
            away["scored"]
        ],
        "Recent average conceded": [
            home["conceded"],
            away["conceded"]
        ]
    })

    st.dataframe(
        comparison,
        use_container_width=True,
        hide_index=True
    )

    st.caption(
        "Educational statistical estimate using up to "
        "five recent completed matches. Not a guaranteed result."
    )


# ==========================================
# SIDEBAR
# ==========================================

st.sidebar.title("🐾 SportyClaw AI")

sport = st.sidebar.selectbox(
    "Select sport",
    list(COMPETITIONS.keys())
)

competition = st.sidebar.selectbox(
    "Select competition",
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

if st.sidebar.button("Refresh data"):
    st.cache_data.clear()
    st.rerun()


# ==========================================
# LOAD SELECTED COMPETITION
# ==========================================

path = COMPETITIONS[sport][competition]

with st.spinner("Loading match data..."):
    df, error = load_competition(
        competition,
        path
    )

upcoming = upcoming_matches(df)
live = live_matches(df)
results = completed_matches(df)

st.title("🐾 SportyClaw AI")

st.caption(
    f"{sport} | {competition} | "
    f"{now().strftime('%d %B %Y')}"
)

if error:
    st.warning(error)


# ==========================================
# DASHBOARD
# ==========================================

if page == "Dashboard":

    st.subheader("Dashboard")

    a, b, c, d = st.columns(4)

    a.metric("Total matches", len(df))
    b.metric("Upcoming", len(upcoming))
    c.metric("Live", len(live))
    d.metric("Completed", len(results))

    st.markdown("---")

    st.subheader("Upcoming matches")
    show_matches(upcoming.head(8))

    st.subheader("Live matches")
    show_matches(live.head(8))

    st.subheader("Recent results")
    show_matches(
        results.sort_values(
            "Date",
            ascending=False
        ).head(8)
    )


# ==========================================
# UPCOMING
# ==========================================

elif page == "Upcoming Matches":

    st.subheader("Upcoming matches")
    show_matches(upcoming)


# ==========================================
# LIVE
# ==========================================

elif page == "Live Matches":

    st.subheader("Live matches")
    show_matches(live)


# ==========================================
# RESULTS
# ==========================================

elif page == "Results":

    st.subheader("Completed matches")

    show_matches(
        results.sort_values(
            "Date",
            ascending=False
        )
    )


# ==========================================
# TEAM ANALYSIS
# ==========================================

elif page == "Team Analysis":

    st.subheader("Team analysis")

    if df.empty:
        st.warning("No competition data available.")
    elif competition == "ATP":
        st.info(
            "ATP tennis requires a dedicated tennis "
            "set and game analysis model."
        )
    else:

        teams = sorted(
            set(df["Home"].dropna())
            | set(df["Away"].dropna())
        )

        if not teams:
            st.info("No teams found.")
        else:

            team = st.selectbox(
                "Choose team",
                teams
            )

            profile = team_profile(df, team)

            if profile is None:
                st.warning(
                    "Not enough completed matches "
                    "to analyse this team."
                )
            else:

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
                    f"Record: {profile['wins']} wins, "
                    f"{profile['draws']} draws, "
                    f"{profile['losses']} losses"
                )

                chart = pd.DataFrame({
                    "Type": ["Scored", "Conceded"],
                    "Average": [
                        profile["scored"],
                        profile["conceded"]
                    ]
                })

                fig = px.bar(
                    chart,
                    x="Type",
                    y="Average",
                    title="Recent scoring averages"
                )

                st.plotly_chart(
                    fig,
                    use_container_width=True
                )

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


# ==========================================
# STATISTICS
# ==========================================

elif page == "Statistics":

    st.subheader("Competition statistics")

    numeric = results.dropna(
        subset=[
            "Home Numeric",
            "Away Numeric"
        ]
    ).copy()

    if numeric.empty:

        st.info(
            "No numeric completed-match data is "
            "available for statistics."
        )

    else:

        numeric["Total Score"] = (
            numeric["Home Numeric"]
            + numeric["Away Numeric"]
        )

        average = numeric["Total Score"].mean()
        highest = numeric["Total Score"].max()
        lowest = numeric["Total Score"].min()

        a, b, c = st.columns(3)

        a.metric(
            "Average combined score",
            f"{average:.2f}"
        )

        b.metric(
            "Highest combined score",
            f"{highest:.2f}"
        )

        c.metric(
            "Lowest combined score",
            f"{lowest:.2f}"
        )

        fig = px.histogram(
            numeric,
            x="Total Score",
            nbins=15,
            title="Combined score distribution"
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

        st.subheader("Completed match records")

        st.dataframe(
            numeric[
                [
                    "Competition",
                    "Event",
                    "Home",
                    "Away",
                    "Home Score",
                    "Away Score",
                    "Total Score",
                    "Date"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )


# ==========================================
# DAILY AI ANALYSIS
# ==========================================

elif page == "Daily AI Analysis":

    st.subheader("Daily sports analysis")

    today = now().date()

    st.write(
        f"Date: {today.strftime('%d %B %Y')}"
    )

    all_matches = []
    failed_feeds = []

    progress = st.progress(0)

    names = list(ALL_COMPETITIONS.keys())

    for index, name in enumerate(names):

        comp_path = ALL_COMPETITIONS[name]

        if name == competition:
            comp_df = df
            comp_error = error
        else:
            comp_df, comp_error = load_competition(
                name,
                comp_path
            )

        if comp_error:
            failed_feeds.append(name)

        if not comp_df.empty:

            today_df = comp_df[
                comp_df["Date"].notna()
            ]

            today_df = today_df[
                today_df["Date"].apply(
                    lambda value: value.date() == today
                )
            ]

            for _, match in today_df.iterrows():
                all_matches.append(
                    (name, match, comp_df)
                )

        progress.progress(
            (index + 1) / len(names)
        )

    progress.empty()

    if failed_feeds:
        st.caption(
            "Feeds with errors: "
            + ", ".join(failed_feeds)
        )

    if not all_matches:

        st.info(
            "No matches dated today were returned "
            "by the available data feeds."
        )

    else:

        st.success(
            f"{len(all_matches)} matches found today."
        )

        for name, match, comp_df in all_matches:

            st.markdown("---")

            st.markdown(
                f"### {name}: {match['Home']} vs {match['Away']}"
            )

            analyse_match(match, comp_df)


# ==========================================
# FOOTER
# ==========================================

st.markdown("---")

st.caption(
    "SportyClaw AI | Sports statistics and educational analysis"
)

st.caption(
    "Match data availability depends on the external ESPN feeds."
)

