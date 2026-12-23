
import streamlit as st
import requests
import pandas as pd
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

# ==========================================
# SPORTYCLAW AI
# ==========================================

st.set_page_config(
    page_title="SportyClaw AI",
    page_icon="🐾",
    layout="wide"
)

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports"

COMPETITIONS = {
    "Premier League": {
        "sport": "Football",
        "url": f"{ESPN_BASE}/soccer/eng.1/scoreboard"
    },
    "La Liga": {
        "sport": "Football",
        "url": f"{ESPN_BASE}/soccer/esp.1/scoreboard"
    },
    "NBA": {
        "sport": "Basketball",
        "url": f"{ESPN_BASE}/basketball/nba/scoreboard"
    },
    "NHL": {
        "sport": "Ice Hockey",
        "url": f"{ESPN_BASE}/hockey/nhl/scoreboard"
    }
}

CITO_BASE = "https://api.citoapi.com/api/v1/tennis"

HEADERS = {
    "User-Agent": "SportyClawAI/1.0"
}

# ==========================================
# DATA FUNCTIONS
# ==========================================

@st.cache_data(ttl=120, show_spinner=False)
def get_espn_matches(name):
    url = COMPETITIONS[name]["url"]

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=15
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
            else:
                away = team

        if not home or not away:
            continue

        status = (
            game.get("status", {})
            .get("type", {})
            .get("description", "Unknown")
        )

        matches.append({
            "Competition": name,
            "Home": home.get("team", {}).get("displayName", "Unknown"),
            "Away": away.get("team", {}).get("displayName", "Unknown"),
            "Home Score": home.get("score", ""),
            "Away Score": away.get("score", ""),
            "Status": status,
            "Date": event.get("date", ""),
            "Source": "ESPN"
        })

    return matches


def get_cito_key():
    try:
        return st.secrets["CITO_API_KEY"]
    except Exception:
        return ""


def get_itf_matches(endpoint):
    api_key = get_cito_key()

    if not api_key:
        return [], "Cito API key is missing."

    headers = {
        "x-api-key": api_key,
        "User-Agent": "SportyClawAI/1.0"
    }

    try:
        response = requests.get(
            f"{CITO_BASE}/{endpoint}",
            headers=headers,
            params={"level": "itf"},
            timeout=20
        )

        response.raise_for_status()
        data = response.json()

        items = data.get("items", [])
        matches = []

        for item in items:
            if endpoint == "matches/live":
                if item.get("circuit") != "itf":
                    continue

            players = item.get("players", [])

            player_names = []

            for player in players:
                if isinstance(player, dict):
                    player_names.append(
                        player.get("name", "Unknown")
                    )
                elif isinstance(player, str):
                    player_names.append(player)

            matches.append({
                "Competition": "ITF Tennis",
                "Home": player_names[0] if len(player_names) > 0 else item.get("player1", "Unknown"),
                "Away": player_names[1] if len(player_names) > 1 else item.get("player2", "Unknown"),
                "Home Score": item.get("score1", ""),
                "Away Score": item.get("score2", ""),
                "Status": item.get("status", "Scheduled"),
                "Date": item.get("date", item.get("start_time", "")),
                "Source": "Cito"
            })

        return matches, None

    except Exception as error:
        return [], str(error)


def load_all_matches():
    all_matches = []
    feed_status = {}

    with ThreadPoolExecutor(max_workers=4) as executor:
        jobs = {
            executor.submit(get_espn_matches, name): name
            for name in COMPETITIONS
        }

        for job, name in jobs.items():
            try:
                results = job.result()
                all_matches.extend(results)
                feed_status[name] = f"Connected: {len(results)} matches"
            except Exception as error:
                feed_status[name] = f"Unavailable: {error}"

    return all_matches, feed_status


def classify_match(match):
    status = str(match.get("Status", "")).lower()

    if any(word in status for word in [
        "live", "in progress", "in-progress", "halftime",
        "period", "quarter", "top", "bottom"
    ]):
        return "Live"

    if any(word in status for word in [
        "final", "completed", "full time", "finished"
    ]):
        return "Finished"

    return "Upcoming"


def safe_score(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


# ==========================================
# HEADER
# ==========================================

st.title("🐾 SportyClaw AI")
st.caption("Sports statistics and match analysis")

st.info(
    "This app provides statistical information for learning "
    "and sports analysis. It does not provide betting picks or odds."
)

# ==========================================
# SIDEBAR
# ==========================================

st.sidebar.title("Navigation")

page = st.sidebar.radio(
    "Choose a page",
    [
        "Dashboard",
        "Upcoming Matches",
        "Live Matches",
        "Results",
        "Statistics",
        "Daily AI Analysis",
        "Feed Health"
    ]
)

if st.sidebar.button("🔄 Refresh Data"):
    st.cache_data.clear()
    st.rerun()

# ==========================================
# LOAD DATA
# ==========================================

with st.spinner("Loading sports feeds..."):
    matches, feed_status = load_all_matches()

itf_upcoming, itf_error = get_itf_matches("matches/upcoming")
itf_live, itf_live_error = get_itf_matches("matches/live")
itf_recent, itf_recent_error = get_itf_matches("matches/recent")

matches.extend(itf_upcoming)
matches.extend(itf_live)
matches.extend(itf_recent)

# Remove duplicate ITF records
unique = {}
for match in matches:
    key = (
        match.get("Competition"),
        match.get("Home"),
        match.get("Away"),
        match.get("Date"),
        match.get("Status")
    )
    unique[key] = match

matches = list(unique.values())

for match in matches:
    match["Category"] = classify_match(match)

# ==========================================
# FILTERS
# ==========================================

available_competitions = sorted(
    set(m["Competition"] for m in matches)
)

selected_competition = st.sidebar.selectbox(
    "Competition",
    ["All Competitions"] + available_competitions
)

if selected_competition == "All Competitions":
    filtered = matches
else:
    filtered = [
        m for m in matches
        if m["Competition"] == selected_competition
    ]

upcoming = [m for m in filtered if m["Category"] == "Upcoming"]
live = [m for m in filtered if m["Category"] == "Live"]
finished = [m for m in filtered if m["Category"] == "Finished"]

# ==========================================
# MATCH CARD
# ==========================================

def show_matches(data):
    if not data:
        st.info("No matches are currently available in this feed.")
        return

    for match in data:
        with st.container(border=True):
            st.caption(
                f"{match['Competition']} · {match['Status']}"
            )

            col1, col2, col3 = st.columns([4, 1, 4])

            with col1:
                st.write(f"**{match['Home']}**")

            with col2:
                st.markdown(
                    f"### {match['Home Score']} - {match['Away Score']}"
                )

            with col3:
                st.write(f"**{match['Away']}**")

            st.caption(
                f"Date: {match['Date']} · Source: {match['Source']}"
            )

# ==========================================
# DASHBOARD
# ==========================================

if page == "Dashboard":
    st.subheader("Sports Dashboard")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Matches", len(filtered))
    c2.metric("Upcoming", len(upcoming))
    c3.metric("Live", len(live))
    c4.metric("Completed", len(finished))

    st.divider()

    st.subheader("Upcoming Matches")
    show_matches(upcoming[:10])

    st.subheader("Live Matches")
    show_matches(live[:10])

# ==========================================
# UPCOMING
# ==========================================

elif page == "Upcoming Matches":
    st.subheader("Upcoming Matches")
    show_matches(upcoming)

# ==========================================
# LIVE
# ==========================================

elif page == "Live Matches":
    st.subheader("Live Matches")
    show_matches(live)

# ==========================================
# RESULTS
# ==========================================

elif page == "Results":
    st.subheader("Completed Matches")
    show_matches(finished)

# ==========================================
# STATISTICS
# ==========================================

elif page == "Statistics":
    st.subheader("Match Statistics")

    if not finished:
        st.info("Completed match data is not currently available.")
    else:
        rows = []

        for match in finished:
            home_score = safe_score(match["Home Score"])
            away_score = safe_score(match["Away Score"])

            if home_score is None or away_score is None:
                continue

            rows.append({
                "Competition": match["Competition"],
                "Home Team": match["Home"],
                "Away Team": match["Away"],
                "Total Score": home_score + away_score,
                "Home Score": home_score,
                "Away Score": away_score
            })

        if rows:
            df = pd.DataFrame(rows)

            st.dataframe(
                df,
                use_container_width=True,
                hide_index=True
            )

            st.subheader("Average Combined Score")

            average = df["Total Score"].mean()

            st.metric(
                "Average Total",
                round(average, 2)
            )

            st.bar_chart(
                df.groupby("Competition")["Total Score"].mean()
            )
        else:
            st.info("There are no usable score records yet.")

# ==========================================
# DAILY AI ANALYSIS
# ==========================================

elif page == "Daily AI Analysis":
    st.subheader("Daily Statistical Analysis")

    if not finished:
        st.info(
            "Completed match records are needed before "
            "statistical analysis can be calculated."
        )
    else:
        for competition in sorted(
            set(m["Competition"] for m in finished)
        ):
            records = [
                m for m in finished
                if m["Competition"] == competition
            ]

            totals = []

            for match in records:
                home = safe_score(match["Home Score"])
                away = safe_score(match["Away Score"])

                if home is not None and away is not None:
                    totals.append(home + away)

            if totals:
                st.markdown(f"### {competition}")

                st.metric(
                    "Average combined score",
                    round(sum(totals) / len(totals), 2)
                )

                st.write(
                    f"Based on {len(totals)} completed matches."
                )

                st.caption(
                    "This is a descriptive historical average, "
                    "not a prediction of future results."
                )

# ==========================================
# FEED HEALTH
# ==========================================

elif page == "Feed Health":
    st.subheader("Feed Health Monitor")

    for name, status in feed_status.items():
        if status.startswith("Connected"):
            st.success(f"{name}: {status}")
        else:
            st.error(f"{name}: {status}")

    st.divider()
    st.write("ITF Tennis")

    if itf_error or itf_live_error or itf_recent_error:
        st.warning(
            "One or more ITF requests failed. Check the API key "
            "and the Cito service."
        )
        for error in [itf_error, itf_live_error, itf_recent_error]:
            if error:
                st.caption(error)
    else:
        st.success("ITF requests completed successfully.")

# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "SportyClaw AI · Statistical sports analysis · "
    "Feed availability depends on external providers."
)
