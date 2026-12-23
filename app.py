
import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

# =========================================
# SPORTYCLAW AI
# =========================================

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

st.title("🐾 SPORTYCLAW AI")
st.caption("Intelligent sports statistics and match analysis")

# =========================================
# HELPERS
# =========================================

def safe_text(value, default="Unknown"):
    if value is None or value == "":
        return default
    return str(value)


def get_name(competitor):
    athlete = competitor.get("athlete", {})
    team = competitor.get("team", {})

    return (
        athlete.get("displayName")
        or athlete.get("fullName")
        or team.get("displayName")
        or competitor.get("displayName")
        or competitor.get("name")
        or "Unknown"
    )


def get_status(obj):
    status = obj.get("status", {})
    status_type = status.get("type", {})

    state = str(status_type.get("state", "")).lower()
    description = status_type.get("description", "Unknown")
    completed = status_type.get("completed", False)

    if completed or state == "post":
        category = "Results"
    elif state == "in":
        category = "Live"
    elif state == "pre":
        category = "Upcoming"
    else:
        category = "Unknown"

    return category, description


def get_date(obj, fallback=None):
    value = obj.get("date") or fallback

    if not value:
        return None

    try:
        return pd.to_datetime(value, utc=True)
    except Exception:
        return None


def get_score(competitor):
    score = competitor.get("score")

    if score is not None:
        return str(score)

    lines = competitor.get("linescores", [])

    if lines:
        values = []

        for line in lines:
            value = line.get("displayValue", line.get("value"))
            if value is not None:
                values.append(str(value))

        if values:
            return " / ".join(values)

    return "—"


def to_number(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


# =========================================
# STANDARD TEAM SPORT PARSER
# =========================================

def parse_team_event(event):

    competitions = event.get("competitions", [])

    if not competitions:
        return []

    competition = competitions[0]
    competitors = competition.get("competitors", [])

    if len(competitors) < 2:
        return []

    home = next(
        (x for x in competitors if x.get("homeAway") == "home"),
        competitors[0]
    )

    away = next(
        (x for x in competitors if x.get("homeAway") == "away"),
        competitors[1]
    )

    category, status = get_status(competition)

    if category == "Unknown":
        category, status = get_status(event)

    return [{
        "Event": safe_text(event.get("name"), "Match"),
        "Home": get_name(home),
        "Away": get_name(away),
        "Home Score": get_score(home),
        "Away Score": get_score(away),
        "Home Numeric": to_number(home.get("score")),
        "Away Numeric": to_number(away.get("score")),
        "Date": get_date(competition, event.get("date")),
        "Category": category,
        "Status": status,
        "Venue": safe_text(
            competition.get("venue", {}).get("fullName"),
            "Not available"
        )
    }]


# =========================================
# TENNIS PARSER
# =========================================

def parse_tennis_event(event):

    matches = []

    # Tennis tournaments contain groupings and competitions.
    groupings = event.get("groupings", [])

    competitions = []

    for grouping in groupings:
        competitions.extend(grouping.get("competitions", []))

    # Some feeds may return competitions directly.
    if not competitions:
        competitions = event.get("competitions", [])

    for competition in competitions:

        competitors = competition.get("competitors", [])

        if len(competitors) < 2:
            continue

        first = competitors[0]
        second = competitors[1]

        category, status = get_status(competition)

        matches.append({
            "Event": safe_text(event.get("name"), "Tennis"),
            "Home": get_name(first),
            "Away": get_name(second),
            "Home Score": get_score(first),
            "Away Score": get_score(second),
            "Home Numeric": None,
            "Away Numeric": None,
            "Date": get_date(competition, event.get("date")),
            "Category": category,
            "Status": status,
            "Venue": safe_text(
                competition.get("venue", {}).get("fullName"),
                safe_text(
                    competition.get("round", {}).get("displayName"),
                    "Tennis match"
                )
            )
        })

    return matches


# =========================================
# ONE-DAY SCOREBOARD REQUEST
# =========================================

def fetch_one_day(sport_path, day):

    date_string = day.strftime("%Y%m%d")

    url = f"{BASE}/{sport_path}/scoreboard"

    try:
        response = requests.get(
            url,
            params={
                "dates": date_string,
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
        return [], f"{date_string}: {error}"


# =========================================
# MULTI-DAY DATA LOADER
# =========================================

@st.cache_data(ttl=600, show_spinner=False)
def load_sport(sport_path):

    today = datetime.now(timezone.utc).date()

    start = today - timedelta(days=30)
    end = today + timedelta(days=14)

    dates = []

    day = start
    while day <= end:
        dates.append(day)
        day += timedelta(days=1)

    all_rows = []
    errors = []

    # Small number of simultaneous requests.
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
        return pd.DataFrame(), errors

    df = pd.DataFrame(all_rows)

    # Remove duplicate events.
    df["Date Key"] = df["Date"].astype(str)

    df = df.drop_duplicates(
        subset=["Event", "Home", "Away", "Date Key"]
    )

    df = df.sort_values(
        "Date",
        ascending=True,
        na_position="last"
    )

    return df.reset_index(drop=True), errors


# =========================================
# DISPLAY HELPERS
# =========================================

def display_score(value):

    if value is None or pd.isna(value):
        return "—"

    try:
        number = float(value)

        if number.is_integer():
            return str(int(number))

        return str(number)

    except (ValueError, TypeError):
        return str(value)


def show_matches(matches):

    if matches.empty:
        st.info("No matches found for this section.")
        return

    for _, match in matches.iterrows():

        date = match["Date"]

        date_text = (
            date.strftime("%d %b %Y, %H:%M UTC")
            if pd.notna(date)
            else "Date unavailable"
        )

        st.markdown(f"""
        <div class="match-card">
            <div class="muted">
                {date_text} | {match["Status"]}
            </div>
            <h4>{match["Home"]} &nbsp; {match["Home Score"]}</h4>
            <h4>{match["Away"]} &nbsp; {match["Away Score"]}</h4>
            <div class="muted">
                {match["Event"]} | {match["Venue"]}
            </div>
        </div>
        """, unsafe_allow_html=True)


# =========================================
# STATISTICAL ANALYSIS
# =========================================

def team_analysis(df, team):

    # Tennis scores are set-based, not comparable to
    # team-sport scoring averages.
    if sport == "Tennis":
        st.info(
            "Tennis uses set-based scoring. This section shows "
            "match history rather than misleading points averages."
        )

        history = df[
            (df["Home"] == team) | (df["Away"] == team)
        ]

        show_matches(
            history[history["Category"] == "Results"].tail(10)
        )
        return

    completed = df[
        (df["Category"] == "Results") &
        ((df["Home"] == team) | (df["Away"] == team))
    ].copy()

    completed = completed.dropna(
        subset=["Home Numeric", "Away Numeric"]
    )

    completed = completed.sort_values(
        "Date", ascending=False
    ).head(5)

    if completed.empty:
        st.warning("Not enough completed match data for this team.")
        return

    scored = []
    conceded = []

    for _, match in completed.iterrows():

        if match["Home"] == team:
            scored.append(match["Home Numeric"])
            conceded.append(match["Away Numeric"])
        else:
            scored.append(match["Away Numeric"])
            conceded.append(match["Home Numeric"])

    average_scored = sum(scored) / len(scored)
    average_conceded = sum(conceded) / len(conceded)
    combined = average_scored + average_conceded

    a, b, c, d = st.columns(4)

    a.metric("Games analysed", len(scored))
    b.metric("Average scored", round(average_scored, 2))
    c.metric("Average conceded", round(average_conceded, 2))
    d.metric("Combined average", round(combined, 2))

    chart = pd.DataFrame({
        "Metric": ["Scored", "Conceded"],
        "Average": [average_scored, average_conceded]
    })

    fig = px.bar(
        chart,
        x="Metric",
        y="Average",
        title="Last five available completed matches"
    )

    fig.update_layout(
        paper_bgcolor="#121d30",
        plot_bgcolor="#121d30",
        font_color="white"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Recent match history")

    show_matches(completed)


# =========================================
# SIDEBAR
# =========================================

st.sidebar.title("🐾 SPORTYCLAW AI")

sport = st.sidebar.selectbox(
    "Choose sport",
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

if st.sidebar.button("Refresh data"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.caption("Data source: ESPN public scoreboard")
st.sidebar.caption("Refresh cache: 10 minutes")


# =========================================
# LOAD SELECTED SPORT
# =========================================

sport_path = SPORTS[sport]

st.header(sport)

with st.spinner("SportyClaw is collecting match data..."):

    df, errors = load_sport(sport_path)


# =========================================
# DATA STATUS
# =========================================

if df.empty:

    st.warning(
        "No match data was returned. The provider may not have "
        "events available for this sport or date range."
    )

    if errors:
        with st.expander("Data connection details"):
            st.write(errors[:5])

else:

    upcoming = df[df["Category"] == "Upcoming"]
    live = df[df["Category"] == "Live"]
    results = df[df["Category"] == "Results"]

    # =====================================
    # DASHBOARD
    # =====================================

    if page == "Dashboard":

        st.subheader("Sports command centre")

        a, b, c, d = st.columns(4)

        a.metric("Upcoming", len(upcoming))
        b.metric("Live", len(live))
        c.metric("Results", len(results))
        d.metric("Matches loaded", len(df))

        st.subheader("Live matches")
        show_matches(live)

        st.subheader("Upcoming matches")
        show_matches(upcoming.head(10))

        st.subheader("Recent results")
        show_matches(results.tail(10).iloc[::-1])

    # =====================================
    # UPCOMING
    # =====================================

    elif page == "Upcoming Matches":

        st.subheader("📅 Upcoming matches")
        show_matches(upcoming)

    # =====================================
    # LIVE
    # =====================================

    elif page == "Live Matches":

        st.subheader("🔴 Live matches")
        show_matches(live)

    # =====================================
    # RESULTS
    # =====================================

    elif page == "Results":

        st.subheader("🏁 Completed matches")
        show_matches(results.tail(50).iloc[::-1])

    # =====================================
    # TEAM ANALYSIS
    # =====================================

    elif page == "Team Analysis":

        names = sorted(
            set(df["Home"].dropna()) |
            set(df["Away"].dropna())
        )

        if names:

            selected = st.selectbox(
                "Select team or player",
                names
            )

            team_analysis(df, selected)

        else:
            st.info("No teams or players available.")

    # =====================================
    # STATISTICS
    # =====================================

    elif page == "Statistics":

        st.subheader("📊 Match statistics")

        st.metric(
            "Completed matches available",
            len(results)
        )

        if sport == "Tennis":

            st.info(
                "Tennis statistics require set-by-set and player-level "
                "data. Match results are shown here without treating "
                "sets as team points."
            )

            show_matches(results.tail(30).iloc[::-1])

        else:

            valid = results.dropna(
                subset=["Home Numeric", "Away Numeric"]
            ).copy()

            if valid.empty:

                st.info("No completed numeric scores are available yet.")

            else:

                valid["Combined Score"] = (
                    valid["Home Numeric"] + valid["Away Numeric"]
                )

                st.metric(
                    "Average combined score",
                    round(valid["Combined Score"].mean(), 2)
                )

                fig = px.histogram(
                    valid,
                    x="Combined Score",
                    nbins=15,
                    title="Combined score distribution"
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

                st.dataframe(
                    valid[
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

    if errors:
        with st.expander("Some dates could not be loaded"):
            st.write(errors[:10])


# =========================================
# FOOTER
# =========================================

st.markdown("---")

st.caption(
    "SPORTYCLAW AI | Sports statistics and educational analysis. "
    "Match coverage depends on the data provider."
)
