
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo

# --------------------------------------------------
# APP CONFIGURATION
# --------------------------------------------------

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
    padding: 15px;
    margin-bottom: 12px;
}
.muted {
    color: #94a3b8;
    font-size: 13px;
}
div[data-testid="stMetric"] {
    background: #121d30;
    border: 1px solid #263750;
    padding: 12px;
    border-radius: 12px;
}
</style>
""", unsafe_allow_html=True)

BASE = "https://site.api.espn.com/apis/site/v2/sports"

SPORTS = {
    "Football": "soccer/eng.1",
    "Basketball": "basketball/nba",
    "Tennis": "tennis/atp",
    "NHL Ice Hockey": "hockey/nhl"
}

HEADERS = {"User-Agent": "Mozilla/5.0"}
LAGOS = ZoneInfo("Africa/Lagos")


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def safe_text(value, default="Unknown"):
    if value is None or value == "":
        return default
    return str(value)


def get_name(competitor):
    athlete = competitor.get("athlete", {})
    team = competitor.get("team", {})

    return safe_text(
        athlete.get("displayName")
        or athlete.get("fullName")
        or team.get("displayName")
        or team.get("name")
        or competitor.get("name")
    )


def get_status(obj):
    status = obj.get("status", {})
    category = status.get("type", {})

    state = category.get("state", "")
    completed = category.get("completed", False)

    if completed or state == "post":
        return "Results"

    if state == "in":
        return "Live"

    if state == "pre":
        return "Upcoming"

    return "Unknown"


def get_date(obj, fallback=None):
    value = obj.get("date") or fallback

    if not value:
        return None

    try:
        return pd.to_datetime(value, utc=True, errors="coerce")
    except Exception:
        return None


def get_score(competitor):
    score = competitor.get("score")

    if score is not None:
        return str(score)

    lines = competitor.get("linescores", [])

    if lines:
        values = [
            str(x.get("displayValue", x.get("value", "")))
            for x in lines
        ]
        return " - ".join(x for x in values if x)

    return "—"


def to_number(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


def display_score(value):
    if value is None or pd.isna(value):
        return "—"

    try:
        number = float(value)
        if number.is_integer():
            return str(int(number))
        return str(round(number, 2))
    except Exception:
        return str(value)


def empty_dataframe():
    return pd.DataFrame(columns=[
        "Event", "Home", "Away",
        "Home Score", "Away Score",
        "Home Numeric", "Away Numeric",
        "Date", "Category", "Status", "Venue"
    ])


# --------------------------------------------------
# ESPN DATA PARSING
# --------------------------------------------------

def parse_team_event(event):
    rows = []

    competitions = event.get("competitions", [])

    if not competitions:
        return rows

    competition = competitions[0]
    competitors = competition.get("competitors", [])

    if len(competitors) < 2:
        return rows

    home = None
    away = None

    for competitor in competitors:
        if competitor.get("homeAway") == "home":
            home = competitor
        elif competitor.get("homeAway") == "away":
            away = competitor

    if home is None or away is None:
        home, away = competitors[0], competitors[1]

    home_score = to_number(home.get("score"))
    away_score = to_number(away.get("score"))

    venue_data = competition.get("venue", {})
    venue = venue_data.get("fullName", "Unknown venue")

    date = get_date(event)

    rows.append({
        "Event": safe_text(event.get("name")),
        "Home": get_name(home),
        "Away": get_name(away),
        "Home Score": get_score(home),
        "Away Score": get_score(away),
        "Home Numeric": home_score,
        "Away Numeric": away_score,
        "Date": date,
        "Category": get_status(event),
        "Status": safe_text(
            event.get("status", {})
            .get("type", {})
            .get("detail", "")
        ),
        "Venue": venue
    })

    return rows


def parse_tennis_event(event):
    rows = []

    competitions = event.get("competitions", [])

    if not competitions:
        for grouping in event.get("groupings", []):
            competitions.extend(grouping.get("competitions", []))

    if not competitions:
        return rows

    for competition in competitions:
        competitors = competition.get("competitors", [])

        if len(competitors) < 2:
            continue

        first = competitors[0]
        second = competitors[1]

        date = get_date(event)

        rows.append({
            "Event": safe_text(event.get("name")),
            "Home": get_name(first),
            "Away": get_name(second),
            "Home Score": get_score(first),
            "Away Score": get_score(second),
            "Home Numeric": None,
            "Away Numeric": None,
            "Date": date,
            "Category": get_status(event),
            "Status": safe_text(
                event.get("status", {})
                .get("type", {})
                .get("detail", "")
            ),
            "Venue": "Tennis"
        })

    return rows


# --------------------------------------------------
# FETCH DATA
# --------------------------------------------------

def fetch_one_day(sport_path, day):
    url = f"{BASE}/{sport_path}/scoreboard"

    try:
        response = requests.get(
            url,
            params={
                "dates": day.strftime("%Y%m%d"),
                "limit": 500
            },
            headers=HEADERS,
            timeout=15
        )

        response.raise_for_status()
        data = response.json()

        rows = []

        for event in data.get("events", []):
            if sport_path.startswith("tennis/"):
                rows.extend(parse_tennis_event(event))
            else:
                rows.extend(parse_team_event(event))

        return rows, None

    except Exception as error:
        return [], f"{day}: {str(error)}"


@st.cache_data(ttl=600, show_spinner=False)
def load_sport(sport_path):
    today = datetime.now(LAGOS).date()

    start = today - timedelta(days=30)
    end = today + timedelta(days=14)

    dates = []
    current = start

    while current <= end:
        dates.append(current)
        current += timedelta(days=1)

    all_rows = []
    errors = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(fetch_one_day, sport_path, day): day
            for day in dates
        }

        for future in as_completed(futures):
            rows, error = future.result()
            all_rows.extend(rows)

            if error:
                errors.append(error)

    if not all_rows:
        return empty_dataframe(), errors

    df = pd.DataFrame(all_rows)

    df["Date"] = pd.to_datetime(
        df["Date"], utc=True, errors="coerce"
    )

    df = df.drop_duplicates(
        subset=["Event", "Home", "Away", "Date"]
    )

    df = df.sort_values("Date", na_position="last")

    return df.reset_index(drop=True), errors


# --------------------------------------------------
# MATCH DISPLAY
# --------------------------------------------------

def show_matches(matches, sport_name=None):
    if matches.empty:
        st.info("No matches found for this section.")
        return

    for _, match in matches.iterrows():
        date = match.get("Date")

        if pd.notna(date):
            local_date = date.tz_convert(LAGOS)
            date_text = local_date.strftime("%d %b %Y, %I:%M %p WAT")
        else:
            date_text = "Date unavailable"

        home_score = display_score(match.get("Home Score"))
        away_score = display_score(match.get("Away Score"))

        sport_label = (
            f"<div class='muted'>{sport_name}</div>"
            if sport_name else ""
        )

        st.markdown(f"""
        <div class="match-card">
            {sport_label}
            <div class="muted">
                {date_text} · {match.get("Category", "Unknown")}
            </div>
            <h4>{match.get("Home", "Unknown")} 
            <span style="color:#38bdf8">
            {home_score} - {away_score}
            </span>
            {match.get("Away", "Unknown")}</h4>
            <div class="muted">
                {match.get("Event", "")}
            </div>
            <div class="muted">
                {match.get("Venue", "")}
            </div>
        </div>
        """, unsafe_allow_html=True)


# --------------------------------------------------
# TEAM ANALYSIS
# --------------------------------------------------

def team_analysis(df, team, sport):
    st.subheader(f"Analysis: {team}")

    history = df[
        (df["Category"] == "Results")
        & (
            (df["Home"] == team)
            | (df["Away"] == team)
        )
    ].copy()

    history = history.sort_values("Date", ascending=False).head(5)

    if history.empty:
        st.warning("Not enough completed match history available.")
        return

    if sport == "Tennis":
        st.info(
            "Tennis scores are set-based. "
            "They are not treated as ordinary team scoring totals."
        )
        show_matches(history, sport)
        return

    records = []

    for _, match in history.iterrows():
        if match["Home"] == team:
            scored = match["Home Numeric"]
            conceded = match["Away Numeric"]
        else:
            scored = match["Away Numeric"]
            conceded = match["Home Numeric"]

        if pd.notna(scored) and pd.notna(conceded):
            records.append({
                "Scored": scored,
                "Conceded": conceded
            })

    if not records:
        st.warning("Numeric scoring data is unavailable.")
        show_matches(history, sport)
        return

    stats = pd.DataFrame(records)

    scored_avg = stats["Scored"].mean()
    conceded_avg = stats["Conceded"].mean()
    combined_avg = scored_avg + conceded_avg

    col1, col2, col3 = st.columns(3)

    col1.metric("Average scored", f"{scored_avg:.2f}")
    col2.metric("Average conceded", f"{conceded_avg:.2f}")
    col3.metric("Combined average", f"{combined_avg:.2f}")

    chart_data = pd.DataFrame({
        "Category": ["Scored", "Conceded"],
        "Average": [scored_avg, conceded_avg]
    })

    fig = px.bar(
        chart_data,
        x="Category",
        y="Average",
        title="Recent scoring profile"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Recent matches")
    show_matches(history, sport)


# --------------------------------------------------
# DAILY ANALYSIS ENGINE
# --------------------------------------------------

def recent_profile(df, competitor, match_date, sport):
    if df.empty:
        return {
            "games": 0,
            "results": [],
            "scored": None,
            "conceded": None,
            "record": "Unavailable"
        }

    history = df[
        (df["Category"] == "Results")
        & (
            (df["Home"] == competitor)
            | (df["Away"] == competitor)
        )
        & (df["Date"] < match_date)
    ].copy()

    history = history.sort_values(
        "Date", ascending=False
    ).head(5)

    if history.empty:
        return {
            "games": 0,
            "results": [],
            "scored": None,
            "conceded": None,
            "record": "No recent results"
        }

    results = []
    scored_values = []
    conceded_values = []

    for _, game in history.iterrows():
        if game["Home"] == competitor:
            scored = game["Home Numeric"]
            conceded = game["Away Numeric"]
        else:
            scored = game["Away Numeric"]
            conceded = game["Home Numeric"]

        if sport == "Tennis":
            results.append(
                f"{game['Event']}: "
                f"{game['Home Score']} - {game['Away Score']}"
            )
            continue

        if pd.isna(scored) or pd.isna(conceded):
            continue

        scored_values.append(float(scored))
        conceded_values.append(float(conceded))

        if scored > conceded:
            results.append("W")
        elif scored < conceded:
            results.append("L")
        else:
            results.append("D")

    if sport == "Tennis":
        return {
            "games": len(history),
            "results": results,
            "scored": None,
            "conceded": None,
            "record": "Set-based results"
        }

    if not scored_values:
        return {
            "games": 0,
            "results": [],
            "scored": None,
            "conceded": None,
            "record": "Scores unavailable"
        }

    wins = results.count("W")
    draws = results.count("D")
    losses = results.count("L")

    return {
        "games": len(scored_values),
        "results": results,
        "scored": sum(scored_values) / len(scored_values),
        "conceded": sum(conceded_values) / len(conceded_values),
        "record": f"{wins}W - {draws}D - {losses}L"
    }


def confidence_level(first_games, second_games):
    if first_games >= 5 and second_games >= 5:
        return "High"

    if first_games >= 3 and second_games >= 3:
        return "Medium"

    return "Low"


def daily_match_report(match, df, sport):
    home = match["Home"]
    away = match["Away"]
    match_date = match["Date"]

    st.markdown("---")
    st.subheader(f"{home} vs {away}")

    if pd.notna(match_date):
        local_date = match_date.tz_convert(LAGOS)
        st.caption(
            f"{sport} · {local_date.strftime('%d %B, %I:%M %p WAT')} "
            f"· {match['Category']}"
        )

    first = recent_profile(df, home, match_date, sport)
    second = recent_profile(df, away, match_date, sport)

    if sport == "Tennis":
        st.info(
            "Tennis analysis uses recent match history. "
            "Set scores are not treated as team scoring averages."
        )

        left, right = st.columns(2)

        with left:
            st.markdown(f"**{home}**")
            st.write("Available recent matches:", first["games"])
            st.write("Recent results:", first["results"] or "Unavailable")

        with right:
            st.markdown(f"**{away}**")
            st.write("Available recent matches:", second["games"])
            st.write("Recent results:", second["results"] or "Unavailable")

        level = confidence_level(
            first["games"], second["games"]
        )

        st.write(f"Data coverage: **{level}**")

    else:
        left, right = st.columns(2)

        with left:
            st.markdown(f"**{home}**")
            st.write("Recent record:", first["record"])
            st.write("Games analysed:", first["games"])

            if first["scored"] is not None:
                st.metric(
                    "Average scored",
                    f"{first['scored']:.2f}"
                )
                st.metric(
                    "Average conceded",
                    f"{first['conceded']:.2f}"
                )
            else:
                st.warning("Not enough scoring data.")

        with right:
            st.markdown(f"**{away}**")
            st.write("Recent record:", second["record"])
            st.write("Games analysed:", second["games"])

            if second["scored"] is not None:
                st.metric(
                    "Average scored",
                    f"{second['scored']:.2f}"
                )
                st.metric(
                    "Average conceded",
                    f"{second['conceded']:.2f}"
                )
            else:
                st.warning("Not enough scoring data.")

        level = confidence_level(
            first["games"], second["games"]
        )

        if first["scored"] is not None and second["scored"] is not None:
            home_combined = first["scored"] + first["conceded"]
            away_combined = second["scored"] + second["conceded"]

            st.write(
                f"**Combined scoring profile:** "
                f"{home}: {home_combined:.2f} · "
                f"{away}: {away_combined:.2f}"
            )

            if home_combined > away_combined:
                st.write(
                    "The first team has the higher recent "
                    "combined scoring average."
                )
            elif away_combined > home_combined:
                st.write(
                    "The second team has the higher recent "
                    "combined scoring average."
                )
            else:
                st.write(
                    "Both teams have the same recent "
                    "combined scoring average."
                )

        else:
            st.info(
                "A scoring comparison cannot be calculated "
                "from the available data."
            )

    if level == "High":
        st.success("High data coverage")
    elif level == "Medium":
        st.warning("Medium data coverage")
    else:
        st.error("Low data coverage")

    st.caption(
        "Data coverage describes the amount of recent history available. "
        "It is not a probability of winning or a prediction guarantee."
    )


# --------------------------------------------------
# SIDEBAR
# --------------------------------------------------

st.sidebar.title("🐾 SportyClaw AI")

sport = st.sidebar.selectbox(
    "Select sport",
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
        "Statistics",
        "Daily AI Analysis"
    ]
)

if st.sidebar.button("🔄 Refresh all data"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.caption("Data provider: ESPN")
st.sidebar.caption("Data refresh cache: 10 minutes")


# --------------------------------------------------
# LOAD SELECTED SPORT
# --------------------------------------------------

sport_path = SPORTS[sport]

with st.spinner(f"Loading {sport} data..."):
    df, errors = load_sport(sport_path)

if df.empty:
    st.warning("No data was returned by the sports data provider.")

upcoming = df[df["Category"] == "Upcoming"].copy()
live = df[df["Category"] == "Live"].copy()
results = df[df["Category"] == "Results"].copy()


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

if page == "Dashboard":

    st.title("🐾 SportyClaw AI Dashboard")
    st.caption(f"Your {sport} statistical centre")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("All matches", len(df))
    col2.metric("Upcoming", len(upcoming))
    col3.metric("Live", len(live))
    col4.metric("Completed", len(results))

    st.subheader("Live matches")
    show_matches(live.head(10), sport)

    st.subheader("Upcoming matches")
    show_matches(upcoming.head(10), sport)

    st.subheader("Recent results")
    show_matches(
        results.sort_values("Date", ascending=False).head(10),
        sport
    )


# -
