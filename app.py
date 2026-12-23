
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timedelta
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
HEADERS = {"User-Agent": "Mozilla/5.0"}
LAGOS = ZoneInfo("Africa/Lagos")

# =====================================================
# COMPETITIONS
# =====================================================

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
        "NCAA College Basketball": "basketball/mens-college-basketball",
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

# =====================================================
# HELPERS
# =====================================================

def safe_text(value, default="Unknown"):
    if value is None or value == "":
        return default
    return str(value)


def number(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


def local_date(value):
    if value is None or pd.isna(value):
        return None
    try:
        return pd.to_datetime(value, utc=True).tz_convert(LAGOS)
    except Exception:
        return None


def get_name(competitor):
    athlete = competitor.get("athlete") or {}
    team = competitor.get("team") or {}

    return safe_text(
        athlete.get("displayName")
        or athlete.get("fullName")
        or team.get("displayName")
        or team.get("name")
        or competitor.get("displayName")
        or competitor.get("name")
    )


def get_status(event):
    status = event.get("status") or {}
    category = status.get("type") or {}

    state = category.get("state", "")
    completed = category.get("completed", False)

    if completed or state == "post":
        return "Results"

    if state == "in":
        return "Live"

    if state == "pre":
        return "Upcoming"

    return "Unknown"


def get_score(competitor):
    score = competitor.get("score")

    if score is not None:
        return str(score)

    lines = competitor.get("linescores") or []

    if lines:
        values = [
            str(x.get("displayValue", x.get("value", "")))
            for x in lines
        ]
        return " - ".join(x for x in values if x)

    return "—"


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
        "Category",
        "Status",
        "Venue"
    ])


# =====================================================
# ESPN EVENT PARSER
# =====================================================

def parse_event(event, competition):
    rows = []

    competitions = event.get("competitions") or []

    if not competitions:
        for grouping in event.get("groupings") or []:
            competitions.extend(
                grouping.get("competitions") or []
            )

    if not competitions:
        return rows

    for match in competitions:
        competitors = match.get("competitors") or []

        if len(competitors) < 2:
            continue

        first = competitors[0]
        second = competitors[1]

        home = first
        away = second

        for item in competitors:
            if item.get("homeAway") == "home":
                home = item
            elif item.get("homeAway") == "away":
                away = item

        date_value = (
            match.get("date")
            or event.get("date")
        )

        status = get_status(event)

        home_score = number(home.get("score"))
        away_score = number(away.get("score"))

        venue_data = match.get("venue") or {}
        venue = venue_data.get("fullName", "Not available")

        rows.append({
            "Competition": competition,
            "Event": safe_text(event.get("name")),
            "Home": get_name(home),
            "Away": get_name(away),
            "Home Score": get_score(home),
            "Away Score": get_score(away),
            "Home Numeric": home_score,
            "Away Numeric": away_score,
            "Date": pd.to_datetime(
                date_value,
                utc=True,
                errors="coerce"
            ),
            "Category": status,
            "Status": safe_text(
                (event.get("status") or {})
                .get("type", {})
                .get("detail", "")
            ),
            "Venue": venue
        })

    return rows


# =====================================================
# FETCH ONE COMPETITION
# =====================================================

def fetch_competition(competition, path):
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

    def fetch_day(day):
        url = f"{BASE}/{path}/scoreboard"

        response = requests.get(
            url,
            params={
                "dates": day.strftime("%Y%m%d"),
                "limit": 500
            },
            headers=HEADERS,
            timeout=12
        )

        response.raise_for_status()
        return response.json()

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(fetch_day, day): day
            for day in dates
        }

        for future in as_completed(futures):
            try:
                data = future.result()

                for event in data.get("events", []):
                    all_rows.extend(
                        parse_event(event, competition)
                    )

            except Exception as error:
                errors.append(str(error))

    if not all_rows:
        return empty_data(), (
            "No matches returned or the competition feed is unavailable."
        )

    df = pd.DataFrame(all_rows)

    df["Date"] = pd.to_datetime(
        df["Date"],
        utc=True,
        errors="coerce"
    )

    df = df.drop_duplicates(
        subset=[
            "Competition",
            "Event",
            "Home",
            "Away",
            "Date"
        ]
    )

    df = df.sort_values("Date")

    return df.reset_index(drop=True), None


# =====================================================
# CACHED COMPETITION DATA
# =====================================================

@st.cache_data(ttl=600, show_spinner=False)
def load_competition(competition, path):
    return fetch_competition(competition, path)


# =====================================================
# DISPLAY MATCHES
# =====================================================

def show_matches(data):
    if data.empty:
        st.info("No matches available in this section.")
        return

    for _, match in data.sort_values(
        "Date",
        ascending=True,
        na_position="last"
    ).iterrows():

        date = local_date(match["Date"])

        date_text = (
            date.strftime("%d %b %Y · %I:%M %p WAT")
            if date is not None
            else "Date unavailable"
        )

        st.markdown(f"""
        <div class="match-card">
            <div class="muted">
                {match['Competition']} · {date_text}
            </div>
            <h4>
                {match['Home']}
                <span style="color:#38bdf8">
                    {match['Home Score']} - {match['Away Score']}
                </span>
                {match['Away']}
            </h4>
            <div class="muted">
                {match['Category']} · {match['Event']}
            </div>
            <div class="muted">
                {match['Venue']}
            </div>
        </div>
        """, unsafe_allow_html=True)


# =====================================================
# TEAM HISTORY
# =====================================================

def get_history(data, team, before=None):
    history = data[
        (data["Category"] == "Results")
        & (
            (data["Home"] == team)
            | (data["Away"] == team)
        )
    ].copy()

    if before is not None:
        history = history[
            history["Date"] < before
        ]

    return history.sort_values(
        "Date",
        ascending=False
    ).head(5)


def team_profile(data, team, before=None):
    history = get_history(data, team, before)

    scored = []
    conceded = []
    record = []

    for _, match in history.iterrows():
        if match["Home"] == team:
            a = match["Home Numeric"]
            b = match["Away Numeric"]
        else:
            a = match["Away Numeric"]
            b = match["Home Numeric"]

        if pd.isna(a) or pd.isna(b):
            continue

        scored.append(float(a))
        conceded.append(float(b))

        if a > b:
            record.append("W")
        elif a < b:
            record.append("L")
        else:
            record.append("D")

    return {
        "games": len(scored),
        "scored": (
            sum(scored) / len(scored)
            if scored else None
        ),
        "conceded": (
            sum(conceded) / len(conceded)
            if conceded else None
        ),
        "record": (
            f"{record.count('W')}W "
            f"{record.count('D')}D "
            f"{record.count('L')}L"
            if record else "Unavailable"
        ),
        "history": history
    }


# =====================================================
# TEAM ANALYSIS
# =====================================================

def display_team_analysis(data, team, competition):
    st.subheader(team)

    history = get_history(data, team)

    if history.empty:
        st.warning("No completed recent matches found.")
        return

    if competition == "ATP":
        st.info(
            "Tennis uses set-based scoring. "
            "Set scores are not treated as ordinary points averages."
        )
        show_matches(history)
        return

    profile = team_profile(data, team)

    if profile["games"] == 0:
        st.warning("No numeric scoring data available.")
        show_matches(history)
        return

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "Average scored",
        f"{profile['scored']:.2f}"
    )

    c2.metric(
        "Average conceded",
        f"{profile['conceded']:.2f}"
    )

    c3.metric(
        "Combined average",
        f"{profile['scored'] + profile['conceded']:.2f}"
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
        title="Last five available completed matches"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.write("Recent record:", profile["record"])
    show_matches(history)


# =====================================================
# DAILY ANALYSIS
# =====================================================

def daily_report(match, data):
    competition = match["Competition"]
    home = match["Home"]
    away = match["Away"]
    date = match["Date"]

    st.markdown("---")
    st.subheader(f"{home} vs {away}")

    local = local_date(date)

    if local is not None:
        st.caption(
            f"{competition} · "
            f"{local.strftime('%d %B %Y, %I:%M %p WAT')}"
        )

    first = team_profile(data, home, date)
    second = team_profile(data, away, date)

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

    if competition == "ATP":
        st.info(
            "Tennis match history is available where supplied by ESPN. "
            "Set scores are not used for points averages."
        )
        return

    if first["games"] >= 5 and second["games"] >= 5:
        st.success("High data coverage")
    elif first["games"] >= 3 and second["games"] >= 3:
        st.warning("Medium data coverage")
    else:
        st.error("Low data coverage")

    if (
        first["scored"] is not None
        and second["scored"] is not None
    ):
        first_total = first["scored"] + first["conceded"]
        second_total = second["scored"] + second["conceded"]

        st.write(
            f"**Combined scoring averages:** "
            f"{home}: {first_total:.2f} | "
            f"{away}: {second_total:.2f}"
        )

        st.write(
            "The comparison describes recent scoring patterns, "
            "not a guaranteed match outcome."
        )

    st.caption(
        "Confidence refers to available historical data, "
        "not winning probability."
    )


# =====================================================
# SIDEBAR
# =====================================================

st.sidebar.title("🐾 SportyClaw AI")

sport_group = st.sidebar.selectbox(
    "Select sport",
    list(COMPETITIONS.keys())
)

competition = st.sidebar.selectbox(
    "Select competition",
    list(COMPETITIONS[sport_group].keys())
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

st.sidebar.caption("Data source: ESPN public scoreboard API")
st.sidebar.caption("Cache duration: 10 minutes")


# =====================================================
# LOAD SELECTED COMPETITION
# =====================================================

path = COMPETITIONS[sport_group][competition]

with st.spinner(f"Loading {competition}..."):
    df, load_error = load_competition(competition, path)

if df.empty:
    st.warning(
        f"No match records are currently available for {competition}."
    )

    if load_error:
        st.caption(f"Provider notice: {load_error}")

upcoming = df[df["Category"] == "Upcoming"].copy()
live = df[df["Category"] == "Live"].copy()
results = df[df["Category"] == "Results"].copy()


# =====================================================
# DASHBOARD
# =====================================================

if page == "Dashboard":
    st.title("🐾 SportyClaw AI")
    st.subheader(f"{competition} Dashboard")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total matches", len(df))
    c2.metric("Upcoming", len(upcoming))
    c3.metric("Live", len(live))
    c4.metric("Results", len(results))

    st.subheader("Live matches")
    show_matches(live)

    st.subheader("Upcoming matches")
    show_matches(upcoming.head(15))

    st.subheader("Recent results")
    show_matches(
        results.sort_values(
            "Date",
            ascending=False
        ).head(15)
    )


# =====================================================
# UPCOMING
# =====================================================

elif page == "Upcoming Matches":
    st.title("📅 Upcoming Matches")
    st.subheader(competition)

    show_matches(upcoming)


# =====================================================
# LIVE
# =====================================================

elif page == "Live Matches":
    st.title("🔴 Live Matches")
    st.subheader(competition)

    show_matches(live)


# =====================================================
# RESULTS
# =====================================================

elif page == "Results":
    st.title("🏁 Completed Matches")
    st.subheader(competition)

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
    st.title("📊 Team Analysis")

    teams = sorted(
        set(df["Home"].dropna())
        | set(df["Away"].dropna())
    )

    if teams:
        selected = st.selectbox(
            "Select team or player",
            teams
        )

        display_team_analysis(
            df,
            selected,
            competition
        )
    else:
        st.info(
            "No teams or players are available in this competition feed."
        )


# =====================================================
# STATISTICS
# =====================================================

elif page == "Statistics":
    st.title("📈 Statistics")
    st.subheader(competition)

    st.metric("Completed matches", len(results))

    if competition == "ATP":
        st.info(
            "Tennis uses set-based scores. "
            "Ordinary combined scoring charts are not calculated."
        )
        show_matches(results.head(30))

    else:
        numeric = results[
            ["Home Numeric", "Away Numeric"]
        ].dropna().copy()

        if not numeric.empty:
            numeric["Combined Score"] = (
                numeric["Home Numeric"]
                + numeric["Away Numeric"]
            )

            st.metric(
                "Average combined score",
                f"{numeric['Combined Score'].mean():.2f}"
            )

            fig = px.histogram(
                numeric,
                x="Combined Score",
                title="Completed match scoring distribution"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

            st.dataframe(]
                results[
                    [
                        "Competition",
                        "Event",
                        "Home",
                        "Away",
                        "Home Score",
                        "Away Score",
                        "Date"
                    ]
       
