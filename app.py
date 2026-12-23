
import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

st.set_page_config(
    page_title="SportyClaw AI",
    page_icon="🐾",
    layout="wide"
)

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_V2 = "https://site.api.espn.com/apis/v2/sports"
LAGOS = "Africa/Lagos"

HEADERS = {
    "User-Agent": "Mozilla/5.0 SportyClawAI"
}

COMPETITIONS = {
    "Premier League": {
        "sport": "Football",
        "path": "soccer/eng.1"
    },
    "La Liga": {
        "sport": "Football",
        "path": "soccer/esp.1"
    },
    "Bundesliga": {
        "sport": "Football",
        "path": "soccer/ger.1"
    },
    "Serie A": {
        "sport": "Football",
        "path": "soccer/ita.1"
    },
    "Ligue 1": {
        "sport": "Football",
        "path": "soccer/fra.1"
    },
    "NBA": {
        "sport": "Basketball",
        "path": "basketball/nba"
    },
    "NCAA Basketball": {
        "sport": "Basketball",
        "path": "basketball/mens-college-basketball"
    },
    "NHL": {
        "sport": "Ice Hockey",
        "path": "hockey/nhl"
    }
}

BASKETBALL = ["NBA", "NCAA Basketball"]

# ---------------- BASIC HELPERS ----------------

def safe_num(value):
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


def safe_text(value, default="Not available"):
    if value is None or value == "":
        return default
    return str(value)


def local_time(value):
    if not value:
        return "Not available"

    try:
        return (
            pd.to_datetime(value, utc=True)
            .tz_convert(LAGOS)
            .strftime("%d %b %Y, %I:%M %p")
            + " WAT"
        )
    except Exception:
        return str(value)


def get_json(url, params=None, timeout=20):
    response = requests.get(
        url,
        headers=HEADERS,
        params=params or {},
        timeout=timeout
    )
    response.raise_for_status()
    return response.json()


def classify_status(status):
    status = status or {}
    stype = status.get("type") or {}

    description = (
        stype.get("description")
        or stype.get("detail")
        or stype.get("name")
        or "Unknown"
    )

    state = str(stype.get("state", "")).lower()
    raw = description.lower()

    if stype.get("completed") or state == "post":
        category = "Finished"
    elif state == "in" or any(
        x in raw for x in [
            "live", "in progress", "halftime",
            "half time", "quarter", "overtime",
            "period"
        ]
    ):
        category = "Live"
    else:
        category = "Upcoming"

    return description, category


def parse_event(event, competition):
    competitions = event.get("competitions") or []

    if not competitions:
        return None

    game = competitions[0]
    competitors = game.get("competitors") or []

    home = next(
        (x for x in competitors if x.get("homeAway") == "home"),
        None
    )

    away = next(
        (x for x in competitors if x.get("homeAway") == "away"),
        None
    )

    if not home or not away:
        if len(competitors) >= 2:
            home = competitors[0]
            away = competitors[1]
        else:
            return None

    home_team = home.get("team") or {}
    away_team = away.get("team") or {}

    status, category = classify_status(
        game.get("status") or event.get("status")
    )

    venue = game.get("venue") or {}
    address = venue.get("address") or {}

    def record(team):
        records = team.get("records") or []
        if records:
            return records[0].get("summary", "")
        return ""

    return {
        "ID": str(event.get("id", "")),
        "Competition": competition,
        "Sport": COMPETITIONS[competition]["sport"],
        "Home": safe_text(
            home_team.get("displayName") or home_team.get("name"),
            "Unknown"
        ),
        "Away": safe_text(
            away_team.get("displayName") or away_team.get("name"),
            "Unknown"
        ),
        "Home ID": str(home_team.get("id", "")),
        "Away ID": str(away_team.get("id", "")),
        "Home Score": safe_num(home.get("score")),
        "Away Score": safe_num(away.get("score")),
        "Home Record": record(home),
        "Away Record": record(away),
        "Date": event.get("date", ""),
        "Status": status,
        "Category": category,
        "Venue": safe_text(venue.get("fullName")),
        "City": safe_text(address.get("city")),
        "Country": safe_text(address.get("country")),
        "Round": safe_text(
            (event.get("season") or {}).get("name")
        ),
        "Source": "ESPN"
    }


# ---------------- ESPN MATCH LOADING ----------------

@st.cache_data(ttl=180, show_spinner=False)
def get_competition_matches(competition):

    path = COMPETITIONS[competition]["path"]
    url = f"{ESPN}/{path}/scoreboard"

    matches = {}
    errors = []

    today = datetime.now(timezone.utc).date()

    # First request: ESPN's default upcoming/live scoreboard.
    try:
        data = get_json(url, {"limit": 500})

        for event in data.get("events") or []:
            parsed = parse_event(event, competition)

            if parsed:
                matches[parsed["ID"]] = parsed

    except Exception as exc:
        errors.append("Default scoreboard: " + str(exc)[:120])

    # Additional date requests to collect recent results.
    # Basketball receives a wider date window.
    if competition in BASKETBALL:
        offsets = range(-7, 3)
    else:
        offsets = range(-3, 2)

    for offset in offsets:
        day = today + timedelta(days=offset)

        try:
            data = get_json(
                url,
                {
                    "dates": day.strftime("%Y%m%d"),
                    "limit": 500
                }
            )

            for event in data.get("events") or []:
                parsed = parse_event(event, competition)

                if parsed:
                    matches[parsed["ID"]] = parsed

        except Exception as exc:
            errors.append(
                f"{day}: {str(exc)[:100]}"
            )

    result = list(matches.values())

    if result:
        return result, errors

    return [], errors


@st.cache_data(ttl=240, show_spinner=False)
def load_all_matches():

    all_matches = []
    health = {}

    with ThreadPoolExecutor(max_workers=8) as executor:

        jobs = {
            executor.submit(
                get_competition_matches,
                name
            ): name
            for name in COMPETITIONS
        }

        for future in as_completed(jobs):

            name = jobs[future]

            try:
                games, errors = future.result()
                all_matches.extend(games)

                if games and errors:
                    health[name] = (
                        f"Partial: {len(games)} matches; "
                        f"{len(errors)} requests failed"
                    )

                elif games:
                    health[name] = (
                        f"Responded: {len(games)} matches"
                    )

                elif errors:
                    health[name] = (
                        "Unavailable: " + errors[0]
                    )

                else:
                    health[name] = "Responded: 0 matches"

            except Exception as exc:
                health[name] = (
                    "Unavailable: " + str(exc)[:150]
                )

    # Remove duplicate event records.
    unique = {}

    for match in all_matches:
        key = (
            match["Competition"],
            match["ID"]
        )
        unique[key] = match

    return list(unique.values()), health


# ---------------- TEAM HISTORY ----------------

@st.cache_data(ttl=600, show_spinner=False)
def get_team_history(competition, team_id):

    path = COMPETITIONS[competition]["path"]

    url = (
        f"{ESPN}/{path}/teams/"
        f"{team_id}/schedule"
    )

    data = get_json(url, {"limit": 1000})

    games = []

    for event in data.get("events") or []:

        parsed = parse_event(event, competition)

        if not parsed:
            continue

        if parsed["Category"] != "Finished":
            continue

        home_score = parsed["Home Score"]
        away_score = parsed["Away Score"]

        if home_score is None or away_score is None:
            continue

        if parsed["Home ID"] == str(team_id):
            games.append({
                "Date": parsed["Date"],
                "Opponent": parsed["Away"],
                "Scored": home_score,
                "Conceded": away_score
            })

        elif parsed["Away ID"] == str(team_id):
            games.append({
                "Date": parsed["Date"],
                "Opponent": parsed["Home"],
                "Scored": away_score,
                "Conceded": home_score
            })

    return sorted(
        games,
        key=lambda x: x["Date"] or "",
        reverse=True
    )


def team_games_loaded(matches, team_name):

    games = []

    for match in matches:

        if match["Category"] != "Finished":
            continue

        home_score = match["Home Score"]
        away_score = match["Away Score"]

        if home_score is None or away_score is None:
            continue

        if match["Home"].lower() == team_name.lower():

            games.append({
                "Date": match["Date"],
                "Opponent": match["Away"],
                "Scored": home_score,
                "Conceded": away_score
            })

        elif match["Away"].lower() == team_name.lower():

            games.append({
                "Date": match["Date"],
                "Opponent": match["Home"],
                "Scored": away_score,
                "Conceded": home_score
            })

    return sorted(
        games,
        key=lambda x: x["Date"] or "",
        reverse=True
    )
    
# ---------------- BASKETBALL SCORE MODEL ----------------

def calculate_projection(home_history, away_history):

    if len(home_history) < 2 or len(away_history) < 2:
        return None

    home_scored = sum(
        x["Scored"] for x in home_history[:10]
    ) / min(len(home_history), 10)

    home_conceded = sum(
        x["Conceded"] for x in home_history[:10]
    ) / min(len(home_history), 10)

    away_scored = sum(
        x["Scored"] for x in away_history[:10]
    ) / min(len(away_history), 10)

    away_conceded = sum(
        x["Conceded"] for x in away_history[:10]
    ) / min(len(away_history), 10)

    expected_home = (
        home_scored + away_conceded
    ) / 2

    expected_away = (
        away_scored + home_conceded
    ) / 2

    return {
        "Home Expected": round(expected_home, 1),
        "Away Expected": round(expected_away, 1),
        "Total Expected": round(
            expected_home + expected_away, 1
        ),
        "Home Average": round(home_scored, 1),
        "Away Average": round(away_scored, 1)
    }


def team_history_stats(games):

    if not games:
        return None

    recent = games[:5]

    return {
        "Played": len(games),
        "Recent Games": len(recent),
        "Scoring Average": round(
            sum(x["Scored"] for x in recent) / len(recent), 2
        ),
        "Conceding Average": round(
            sum(x["Conceded"] for x in recent) / len(recent), 2
        ),
        "Wins": sum(
            1 for x in recent
            if x["Scored"] > x["Conceded"]
        ),
        "Losses": sum(
            1 for x in recent
            if x["Scored"] < x["Conceded"]
        )
    }


# ---------------- MATCH SUMMARY ----------------

def get_match_summary(match):

    competition = match["Competition"]

    path = COMPETITIONS[competition]["path"]

    url = (
        f"{ESPN}/{path}/summary"
    )

    try:
        data = get_json(
            url,
            {"event": match["ID"]},
            timeout=15
        )

        return data, None

    except Exception as exc:
        return None, str(exc)


def display_match_details(match):

    st.subheader(
        f'{match["Home"]} vs {match["Away"]}'
    )

    st.write("Competition:", match["Competition"])
    st.write("Sport:", match["Sport"])
    st.write("Date:", local_time(match["Date"]))
    st.write("Status:", match["Status"])
    st.write("Venue:", match["Venue"])
    st.write("Location:", match["City"], match["Country"])

    c1, c2 = st.columns(2)

    c1.metric(
        match["Home"],
        "—" if match["Home Score"] is None
        else int(match["Home Score"])
    )

    c2.metric(
        match["Away"],
        "—" if match["Away Score"] is None
        else int(match["Away Score"])
    )

    st.write(
        "Recent records:",
        match["Home Record"],
        "vs",
        match["Away Record"]
    )

    if st.button(
        "Load detailed match summary",
        key="summary_" + match["ID"]
    ):

        with st.spinner("Loading match information..."):

            data, error = get_match_summary(match)

        if error:
            st.warning(
                "Detailed summary unavailable: " + error
            )

        elif data:

            boxscore = data.get("boxscore") or {}

            if boxscore.get("players"):
                st.subheader("Player statistics")

                for group in boxscore["players"]:

                    st.write(
                        group.get("team", {}).get(
                            "displayName", "Team"
                        )
                    )

                    for stat_group in group.get("statistics", []):

                        labels = stat_group.get("labels", [])
                        athletes = stat_group.get("athletes", [])

                        rows = []

                        for athlete in athletes:

                            player = athlete.get("athlete", {})

                            values = athlete.get("stats", [])

                            row = {
                                "Player": player.get(
                                    "displayName", "Unknown"
                                )
                            }

                            for i, value in enumerate(values):

                                if i < len(labels):
                                    row[labels[i]] = value

                            rows.append(row)

                        if rows:
                            st.dataframe(
                                pd.DataFrame(rows),
                                use_container_width=True
                            )

            if data.get("leaders"):
                st.subheader("Match leaders")

                for group in data["leaders"]:

                    st.write(
                        group.get("displayName", "Statistics")
                    )

                    for leader in group.get("leaders", []):

                        athlete = leader.get("athlete", {})

                        st.write(
                            athlete.get("displayName", "Player"),
                            "-",
                            leader.get("displayValue", "")
                        )

            if data.get("plays"):
                st.write(
                    "Play-by-play records:",
                    len(data["plays"])
                )

            if not boxscore and not data.get("leaders"):
                st.info(
                    "ESPN returned a summary, but detailed "
                    "statistics are not available for this match."
                )


# ---------------- STANDINGS ----------------

@st.cache_data(ttl=900, show_spinner=False)
def get_standings(competition):

    path = COMPETITIONS[competition]["path"]

    url = f"{ESPN_V2}/{path}/standings"

    try:
        data = get_json(url)

        standings = data.get("standings") or {}

        entries = standings.get("entries") or []

        rows = []

        for entry in entries:

            team = entry.get("team") or {}

            stats = {}

            for stat in entry.get("stats", []):

                name = stat.get("name") or stat.get("abbreviation")

                stats[name] = stat.get(
                    "displayValue",
                    stat.get("value", "")
                )

            rows.append({
                "Team": team.get("displayName", "Unknown"),
                "Wins": stats.get("wins", ""),
                "Losses": stats.get("losses", ""),
                "Played": stats.get("gamesPlayed", ""),
                "Points": stats.get("points", ""),
                "Goal Difference": stats.get("pointDifferential", ""),
                "Percentage": stats.get("winPercent", "")
            })

        return rows, None

    except Exception as exc:
        return [], str(exc)


# ---------------- DASHBOARD UI ----------------

st.title("🐾 SportyClaw AI")

st.caption(
    "Sports statistics, match information and educational analysis"
)

st.sidebar.title("🐾 Navigation")

page = st.sidebar.radio(
    "Select section",
    [
        "Dashboard",
        "Upcoming Matches",
        "Live Matches",
        "Results",
        "Match Details",
        "Team Analysis",
        "Basketball Score Model",
        "League Tables",
        "Statistics",
        "Daily Analysis",
        "Feed Health"
    ]
)

with st.spinner("Loading sports data..."):

    all_matches, feed_health = load_all_matches()

COLUMNS = [
    "ID", "Competition", "Sport",
    "Home", "Away", "Home ID", "Away ID",
    "Home Score", "Away Score",
    "Home Record", "Away Record",
    "Date", "Status", "Category",
    "Venue", "City", "Country",
    "Round", "Source"
]

df = pd.DataFrame(
    all_matches,
    columns=COLUMNS
)

st.sidebar.divider()

selected_competitions = st.sidebar.multiselect(
    "Competitions",
    list(COMPETITIONS.keys()),
    default=list(COMPETITIONS.keys())
)

filtered = df[
    df["Competition"].isin(selected_competitions)
].copy()

if not filtered.empty:

    filtered["_sort_date"] = pd.to_datetime(
        filtered["Date"],
        errors="coerce",
        utc=True
    )

    filtered = filtered.sort_values(
        "_sort_date",
        ascending=True
    )

st.sidebar.caption(
    f"Matches loaded: {len(filtered)}"
)

# ---------------- MATCH TABLE ----------------

def show_matches(data):

    if data.empty:
        st.info(
            "No matches returned for this selection."
        )
        return

    display = data.copy()

    display["Kickoff (Nigeria)"] = display["Date"].apply(
        local_time
    )

    display["Score"] = display.apply(
        lambda row:
        (
            f'{int(row["Home Score"])} - '
            f'{int(row["Away Score"])}'
        )
        if pd.notna(row["Home Score"])
        and pd.notna(row["Away Score"])
        else "Not played",
        axis=1
    )

    display = display[
        [
            "Competition",
            "Home",
            "Away",
            "Score",
            "Category",
            "Status",
            "Kickoff (Nigeria)"
        ]
    ]

    st.dataframe(
        display,
        use_container_width=True,
        hide_index=True
    )


if page == "Dashboard":

    st.subheader("Sports Overview")

    a, b, c, d = st.columns(4)

    a.metric("Total Matches", len(filtered))

    b.metric(
        "Live",
        len(filtered[filtered["Category"] == "Live"])
    )

    c.metric(
        "Upcoming",
        len(filtered[filtered["Category"] == "Upcoming"])
    )

    d.metric(
        "Finished",
        len(filtered[filtered["Category"] == "Finished"])
    )

    st.divider()

    st.subheader("All Available Matches")

    show_matches(filtered)

    st.divider()

    st.subheader("Matches by Competition")

    if not filtered.empty:

        counts = (
            filtered.groupby("Competition")
            .size()
            .reset_index(name="Matches")
        )

        st.bar_chart(
            counts.set_index("Competition")
        )

elif page == "Upcoming Matches":

    st.subheader("Upcoming Matches")

    upcoming = filtered[
        filtered["Category"] == "Upcoming"
    ]

    show_matches(upcoming)

elif page == "Live Matches":

    st.subheader("Live Matches")

    live = filtered[
        filtered["Category"] == "Live"
    ]

    show_matches(live)

elif page == "Results":

    st.subheader("Completed Matches")

    results = filtered[
        filtered["Category"] == "Finished"
    ]

    show_matches(results)

elif page == "Match Details":

    st.subheader("Match Details")

    if filtered.empty:

        st.info("No matches available.")

    else:

        choices = {
            (
                f'{row["Competition"]}: '
                f'{row["Home"]} vs {row["Away"]} '
                f'({local_time(row["Date"])})'
            ): row["ID"]
            for _, row in filtered.iterrows()
        }

        selected = st.selectbox(
            "Select a match",
            list(choices.keys())
        )

        match = next(
            (
                x for x in all_matches
                if x["ID"] == choices[selected]
            ),
            None
        )

        if match:
            display_match_details(match)

elif page == "Team Analysis":

    st.subheader("Team Analysis")

    if filtered.empty:

        st.info("No team data available.")

    else:

        teams = sorted(
            set(filtered["Home"].tolist())
            | set(filtered["Away"].tolist())
        )

        selected_team = st.selectbox(
            "Choose team",
            teams
        )

        team_match = filtered[
            (filtered["Home"] == selected_team)
            | (filtered["Away"] == selected_team)
        ]

        st.write("Competition records")

        show_matches(team_match)

        selected_comp = st.selectbox(
            "Competition for historical analysis",
            sorted(
                team_match["Competition"].unique().tolist()
            )
        )

        team_row = team_match[
            team_match["Competition"] == selected_comp
        ].iloc[0]

        team_id = (
            team_row["Home ID"]
            if team_row["Home"] == selected_team
            else team_row["Away ID"]
        )

        try:

            with st.spinner("Loading team history..."):

                history = get_team_history(
                    selected_comp,
                    team_id
                )

            stats = team_history_stats(history)

            if stats:

                st.subheader("Recent five-game statistics")

                x, y, z = st.columns(3)

                x.metric(
                    "Scoring Average",
                    stats["Scoring Average"]
                )

                y.metric(
                    "Conceding Average",
                    stats["Conceding Average"]
                )

                z.metric(
                    "Games Loaded",
                    stats["Recent Games"]
                )

                st.dataframe(
                    pd.DataFrame(history[:10]),
                    use_container_width=True
                )

            else:
                st.info(
                    "No completed team history was returned."
                )

        except Exception as exc:

            st.warning(
                "Team history unavailable: "
                + str(exc)[:200]
            )

elif page == "Basketball Score Model":

    st.subheader("🏀 Basketball Score Model")

    basketball_matches = filtered[
        filtered["Competition"].isin(BASKETBALL)
    ]

    if basketball_matches.empty:

        st.info(
            "No NBA or NCAA matches are currently loaded."
        )

    else:

        options = {}

        for _, row in basketball_matches.iterrows():

            label = (
                f'{row["Competition"]}: '
                f'{row["Home"]} vs {row["Away"]}'
            )

            options[label] = row

        selected_label = st.selectbox(
            "Select basketball match",
            list(options.keys())
        )

        selected_match = options[selected_label]

        st.write(
            "Model uses available completed team games. "
            "It is an educational statistical estimate, "
            "not a guaranteed result."
        )

        try:

            with st.spinner("Calculating team averages..."):

                home_history = get_team_history(
                    selected_match["Competition"],
                    selected_match["Home ID"]
                )

                away_history = get_team_history(
                    selected_match["Competition"],
                    selected_match["Away ID"]
                )

            projection = calculate_projection(
                home_history,
                away_history
            )

            if projection:

                x, y, z = st.columns(3)

                x.metric(
                    selected_match["Home"] + " estimate",
                    projection["Home Expected"]
                )

                y.metric(
                    selected_match["Away"] + " estimate",
                    projection["Away Expected"]
                )

                z.metric(
                    "Combined estimate",
                    projection["Total Expected"]
                )

                st.write(
                    "Home recent scoring average:",
                    projection["Home Average"]
                )

                st.write(
                    "Away recent scoring average:",
                    projection["Away Average"]
                )

                st.caption(
                    "Simple average-based model. "
                    "Does not account for injuries, lineups, "
                    "or every game-specific factor."
                )

            else:

                st.warning(
                    "Not enough completed games to calculate "
                    "a reliable estimate."
                )

        except Exception as exc:

            st.error(
                "Model data error: " + str(exc)[:200]
            )
            
# ---------------- LEAGUE TABLES ----------------

elif page == "League Tables":

    st.subheader("League Tables")

    competition = st.selectbox(
        "Choose competition",
        [
            "Premier League",
            "La Liga",
            "Bundesliga",
            "Serie A",
            "Ligue 1",
            "NBA",
            "NCAA Basketball",
            "NHL"
        ]
    )

    with st.spinner("Loading standings..."):

        rows, error = get_standings(competition)

    if error:

        st.warning(
            "Standings unavailable: " + error
        )

    elif rows:

        st.dataframe(
            pd.DataFrame(rows),
            use_container_width=True,
            hide_index=True
        )

    else:

        st.info(
            "No standings were returned by the data provider."
        )


# ---------------- STATISTICS ----------------

elif page == "Statistics":

    st.subheader("Competition Statistics")

    if filtered.empty:

        st.info("No statistics available.")

    else:

        competition = st.selectbox(
            "Choose competition",
            sorted(filtered["Competition"].unique())
        )

        comp_data = filtered[
            filtered["Competition"] == competition
        ]

        total = len(comp_data)

        completed = comp_data[
            comp_data["Category"] == "Finished"
        ]

        st.metric("Matches loaded", total)

        st.metric(
            "Completed matches",
            len(completed)
        )

        if not completed.empty:

            valid = completed.dropna(
                subset=["Home Score", "Away Score"]
            ).copy()

            if not valid.empty:

                valid["Total Score"] = (
                    valid["Home Score"]
                    + valid["Away Score"]
                )

                st.metric(
                    "Average combined score",
                    round(valid["Total Score"].mean(), 2)
                )

                st.subheader("Score distribution")

                st.bar_chart(
                    valid[
                        ["Home Score", "Away Score"]
                    ]
                )

                st.subheader("Highest scoring matches")

                st.dataframe(
                    valid.sort_values(
                        "Total Score",
                        ascending=False
                    )[
                        [
                            "Home",
                            "Away",
                            "Home Score",
                            "Away Score",
                            "Total Score"
                        ]
                    ].head(10),
                    use_container_width=True,
                    hide_index=True
                )

            else:

                st.info(
                    "Completed matches have no usable scores."
                )


# ---------------- DAILY ANALYSIS ----------------

elif page == "Daily Analysis":

    st.subheader("Daily Match Analysis")

    selected_date = st.date_input(
        "Select date",
        value=datetime.now(
            timezone.utc
        ).date()
    )

    if not filtered.empty:

        dates = pd.to_datetime(
            filtered["Date"],
            errors="coerce",
            utc=True
        )

        # Convert event times to Nigerian local dates.
        nigeria_dates = dates.dt.tz_convert(
            LAGOS
        ).dt.date

        daily = filtered[
            nigeria_dates == selected_date
        ]

        if daily.empty:

            st.info(
                "No matches found for this Nigerian calendar date."
            )

        else:

            st.metric(
                "Matches scheduled",
                len(daily)
            )

            show_matches(daily)

    else:

        st.info("No match data available.")


# ---------------- FEED HEALTH ----------------

elif page == "Feed Health":

    st.subheader("📡 Data Feed Health")

    st.write(
        "These statuses describe the response received "
        "from each ESPN competition feed."
    )

    healthy = sum(
        1 for value in feed_health.values()
        if value.startswith("Responded:")
        or value.startswith("Partial:")
    )

    a, b = st.columns(2)

    a.metric(
        "Responding feeds",
        healthy
    )

    b.metric(
        "Total feeds",
        len(feed_health)
    )

    health_rows = []

    for competition, status in feed_health.items():

        count = sum(
            1 for match in all_matches
            if match["Competition"] == competition
        )

        health_rows.append({
            "Competition": competition,
            "Status": status,
            "Matches loaded": count
        })

    if health_rows:

        st.dataframe(
            pd.DataFrame(health_rows),
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    st.subheader("Feed interpretation")

    st.write(
        "- Responded: The feed returned match data or "
        "successfully returned an empty result."
    )

    st.write(
        "- Partial: Some requests returned data while "
        "other requests failed."
    )

    st.write(
        "- Unavailable: The feed requests failed or "
        "could not be processed."
    )

    if healthy == 0:

        st.error(
            "No feeds have returned usable data. "
            "Check the individual feed error messages."
        )

    elif healthy < len(feed_health):

        st.warning(
            "Some competition feeds need attention."
        )

    else:

        st.success(
            "All competition feeds responded."
        )


# ---------------- FOOTER ----------------

st.divider()

st.caption(
    "🐾 SportyClaw AI | Sports Statistics & Analysis"
)

st.caption(
    "Data source: ESPN public feeds. "
    "Availability and coverage depend on the provider."
)

st.caption(
    "All displayed times use Africa/Lagos (WAT)."
)
