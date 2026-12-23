
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

st.set_page_config(page_title="SportyClaw AI", page_icon="🐾", layout="wide")

LAGOS = ZoneInfo("Africa/Lagos")
BASE = "https://site.api.espn.com/apis/site/v2/sports"
HEADERS = {"User-Agent": "Mozilla/5.0"}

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

def now():
    return datetime.now(LAGOS)

def empty_data():
    return pd.DataFrame(columns=[
        "Competition", "Event", "Home", "Away",
        "Home Score", "Away Score",
        "Home Numeric", "Away Numeric",
        "Date", "Status", "State", "Venue"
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
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).astimezone(LAGOS)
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

    home = next(
        (x for x in competitors if x.get("homeAway") == "home"),
        competitors[0]
    )
    away = next(
        (x for x in competitors if x.get("homeAway") == "away"),
        competitors[1]
    )

    status = event.get("status", {}).get("type", {})

    return {
        "Competition": competition,
        "Event": event.get("name", "Match"),
        "Home": home.get("team", {}).get("displayName", "Home"),
        "Away": away.get("team", {}).get("displayName", "Away"),
        "Home Score": str(home.get("score", "-")),
        "Away Score": str(away.get("score", "-")),
        "Home Numeric": safe_number(home.get("score")),
        "Away Numeric": safe_number(away.get("score")),
        "Date": parse_date(event.get("date")),
        "Status": status.get("detail", status.get("description", "Unknown")),
        "State": status.get("state", ""),
        "Venue": match.get("venue", {}).get("fullName", "Unknown")
    }

def fetch_one_date(competition, path, date_string):
    url = f"{BASE}/{path}/scoreboard"
    response = requests.get(
        url,
        params={"dates": date_string, "limit": 500},
        headers=HEADERS,
        timeout=15
    )
    response.raise_for_status()
    return response.json().get("events", [])

@st.cache_data(ttl=600, show_spinner=False)
def load_competition(competition, path):
    today = now().date()
    dates = [
        (today + timedelta(days=offset)).strftime("%Y%m%d")
        for offset in range(-30, 15)
    ]

    rows = []
    errors = []

    with ThreadPoolExecutor(max_workers=8) as executor:
        jobs = {
            executor.submit(
                fetch_one_date, competition, path, day
            ): day
            for day in dates
        }

        for job in as_completed(jobs):
            try:
                events = job.result()
                for event in events:
                    row = parse_event(event, competition)
                    if row:
                        rows.append(row)
            except Exception as error:
                errors.append(str(error))

    if not rows:
        message = (
            "No matches returned by this competition feed."
            if not errors else
            "The competition feed could not return match data. "
            + errors[0]
        )
        return empty_data(), message

    df = pd.DataFrame(rows)
    df = df.drop_duplicates(subset=["Event", "Date"])
    df = df.sort_values("Date", na_position="last")
    return df, None

def upcoming_matches(df):
    if df.empty:
        return empty_data()
    return df[
        (df["State"] == "pre") |
        (
            (df["State"] == "") &
            df["Date"].notna() &
            (df["Date"] > now())
        )
    ].copy()

def live_matches(df):
    if df.empty:
        return empty_data()
    return df[df["State"] == "in"].copy()

def completed_matches(df):
    if df.empty:
        return empty_data()
    return df[df["State"] == "post"].copy()

def show_matches(df):
    if df.empty:
        st.info("No matches available in this section.")
        return

    for _, match in df.iterrows():
        date_value = match["Date"]
        date_text = (
            date_value.strftime("%d %b %Y | %H:%M")
            if pd.notna(date_value) else "Date unavailable"
        )

        st.markdown(
            f"""
            <div style="background:#1b2230;padding:16px;
            border-radius:12px;margin-bottom:12px;
            border:1px solid #303b50">
            <small>{match['Competition']} | {date_text}</small>
            <h4>{match['Home']} VS {match['Away']}</h4>
            <h2 style="text-align:center">
            {match['Home Score']} - {match['Away Score']}
            </h2>
            <small>{match['Status']}</small>
            </div>
            """,
            unsafe_allow_html=True
        )

def team_history(df, team, before=None):
    if df.empty:
        return empty_data()

    history = df[
        (
            (df["Home"] == team) |
            (df["Away"] == team)
        ) &
        (df["State"] == "post") &
        df["Home Numeric"].notna() &
        df["Away Numeric"].notna()
    ].copy()

    if before is not None:
        history = history[
            history["Date"].notna() &
            (history["Date"] < before)
        ]

    return history.sort_values(
        "Date", ascending=False
    ).head(5)

def team_profile(df, team, before=None):
    history = team_history(df, team, before)
    if history.empty:
        return None

    scored, conceded = [], []
    wins = draws = losses = 0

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

def analyse_match(match, df):
    if match["Competition"] == "ATP":
        st.info("ATP needs a dedicated tennis set and game analysis model.")
        return

    home = team_profile(df, match["Home"], match["Date"])
    away = team_profile(df, match["Away"], match["Date"])

    if home is None or away is None:
        st.warning("Not enough recent completed-match data for both teams.")
        return

    home_estimate = (home["scored"] + away["conceded"]) / 2
    away_estimate = (away["scored"] + home["conceded"]) / 2

    a, b, c = st.columns(3)
    a.metric("Home estimated average", f"{home_estimate:.2f}")
    b.metric("Away estimated average", f"{away_estimate:.2f}")
    c.metric("Combined estimated average", f"{home_estimate + away_estimate:.2f}")

    st.dataframe(
        pd.DataFrame({
            "Team": [match["Home"], match["Away"]],
            "Recent average scored": [home["scored"], away["scored"]],
            "Recent average conceded": [home["conceded"], away["conceded"]]
        }),
        use_container_width=True,
        hide_index=True
    )

    st.caption("Educational statistical estimate based on up to five recent completed matches.")

# ==========================================
# SIDEBAR
# ==========================================

st.sidebar.title("🐾 SportyClaw AI")

sport = st.sidebar.selectbox(
    "Select sport", list(COMPETITIONS.keys())
)

competition = st.sidebar.selectbox(
    "Select competition", list(COMPETITIONS[sport].keys())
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
# SELECTED COMPETITION
# ==========================================

path = COMPETITIONS[sport][competition]

with st.spinner("Loading match data..."):
    df, error = load_competition(competition, path)

upcoming = upcoming_matches(df)
live = live_matches(df)
results = completed_matches(df)

st.title("🐾 SportyClaw AI")
st.caption(
    f"{sport} | {competition} | {now().strftime('%d %B %Y')}"
)

if error:
    st.warning(error)

# ==========================================
# DASHBOARD
# ==========================================

if page == "Dashboard":
    a, b, c, d = st.columns(4)
    a.metric("Total matches", len(df))
    b.metric("Upcoming", len(upcoming))
    c.metric("Live", len(live))
    d.metric("Completed", len(results))

    st.subheader("Upcoming matches")
    show_matches(upcoming.head(8))

    st.subheader("Live matches")
    show_matches(live.head(8))

    st.subheader("Recent results")
    show_matches(results.sort_values("Date", ascending=False).head(8))

elif page == "Upcoming Matches":
    st.subheader("Upcoming matches")
    show_matches(upcoming)

elif page == "Live Matches":
    st.subheader("Live matches")
    show_matches(live)

elif page == "Results":
    st.subheader("Completed matches")
    show_matches(results.sort_values("Date", ascending=False))

# ==========================================
# TEAM ANALYSIS
# ==========================================

elif page == "Team Analysis":
    st.subheader("Team analysis")

    if df.empty:
        st.warning("No competition data available.")
    elif competition == "ATP":
        st.info("ATP needs a dedicated tennis scoring model.")
    else:
        teams = sorted(
            set(df["Home"].dropna()) |
            set(df["Away"].dropna())
        )

        if teams:
            team = st.selectbox("Choose team", teams)
            profile = team_profile(df, team)

            if profile is None:
                st.warning("Not enough completed matches to analyse this team.")
            else:
                a, b, c = st.columns(3)
                a.metric("Average scored", f"{profile['scored']:.2f}")
                b.metric("Average conceded", f"{profile['conceded']:.2f}")
                c.metric("Matches analysed", profile["games"])

                st.write(
                    f"Record: {profile['wins']} wins, "
                    f"{profile['draws']} draws, "
                    f"{profile['losses']} losses"
                )

                chart = pd.DataFrame({
                    "Type": ["Scored", "Conceded"],
                    "Average": [profile["scored"], profile["conceded"]]
                })

                st.plotly_chart(
                    px.bar(chart, x="Type", y="Average"),
                    use_container_width=True
                )

                st.dataframe(
                    profile["history"][
                        ["Date", "Home", "Away", "Home Score", "Away Score"]
                    ],
                    use_container_width=True,
                    hide_index=True
                )
        else:
            st.info("No teams found.")

# ==========================================
# STATISTICS
# ==========================================

elif page == "Statistics":
    st.subheader("Competition statistics")

    numeric = results.dropna(
        subset=["Home Numeric", "Away Numeric"]
    ).copy()

    if numeric.empty:
        st.info("No numeric completed-match data is available.")
    else:
        numeric["Total Score"] = (
            numeric["Home Numeric"] + numeric["Away Numeric"]
        )

        a, b, c = st.columns(3)
        a.metric("Average combined score", f"{numeric['Total Score'].mean():.2f}")
        b.metric("Highest combined score", f"{numeric['Total Score'].max():.2f}")
        c.metric("Lowest combined score", f"{numeric['Total Score'].min():.2f}")

        fig = px.histogram(
            numeric,
            x="Total Score",
            nbins=15,
            title="Combined score distribution"
        )
        st.plotly_chart(fig, use_container_width=True)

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
# DAILY ANALYSIS
# ==========================================

elif page == "Daily AI Analysis":
    st.subheader("Daily sports analysis")
    today = now().date()

    st.write(f"Date: {today.strftime('%d %B %Y')}")

    all_matches = []
    failed_feeds = []

    progress = st.progress(0)
    names = list(ALL_COMPETITIONS.keys())

    for index, name in enumerate(names):
        comp_path = ALL_COMPETITIONS[name]

        if name == competition:
            comp_df, comp_error = df, error
        else:
            comp_df, comp_error = load_competition(name, comp_path)

        if comp_error:
            failed_feeds.append(name)

        if not comp_df.empty:
            today_df = comp_df[
                comp_df["Date"].notna()
            ]

            today_df = today_df[
                today_df["Date"].apply(lambda value: value.date() == today)
            ]

            for _, match in today_df.iterrows():
                all_matches.append((name, match, comp_df))

        progress.progress((index + 1) / len(names))

    progress.empty()

    if failed_feeds:
        st.caption("Feeds with errors: " + ", ".join(failed_feeds))

    if not all_matches:
        st.info("No matches dated today were returned by the available feeds.")
    else:
        st.success(f"{len(all_matches)} matches found today.")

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
    "Match availability depends on the external ESPN data feeds."
)
