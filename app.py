
import streamlit as st
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============================================================
# SPORTYCLAW AI — educational sports statistics dashboard
# ============================================================

st.set_page_config(page_title="SportyClaw AI", page_icon="🐾", layout="wide")

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_V2 = "https://site.api.espn.com/apis/v2/sports"
CITO = "https://api.citoapi.com/api/v1/tennis"
HEADERS = {"User-Agent": "SportyClawAI/3.0"}
LAGOS = "Africa/Lagos"

COMPETITIONS = {
    "Premier League": {"sport": "Football", "path": "soccer/eng.1"},
    "La Liga": {"sport": "Football", "path": "soccer/esp.1"},
    "Bundesliga": {"sport": "Football", "path": "soccer/ger.1"},
    "Serie A": {"sport": "Football", "path": "soccer/ita.1"},
    "Ligue 1": {"sport": "Football", "path": "soccer/fra.1"},
    "NBA": {"sport": "Basketball", "path": "basketball/nba"},
    "NCAA Basketball": {"sport": "Basketball", "path": "basketball/mens-college-basketball"},
    "NHL": {"sport": "Ice Hockey", "path": "hockey/nhl"},
}
ALL_COMPETITIONS = list(COMPETITIONS) + ["ITF Tennis"]
BASKETBALL = {"NBA", "NCAA Basketball"}


# --------------------------- helpers ---------------------------

def safe_num(value):
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_text(value, default="Not available"):
    return default if value in (None, "") else str(value)


def local_time(value):
    if not value:
        return "Not available"
    try:
        return pd.to_datetime(value, utc=True).tz_convert(LAGOS).strftime(
            "%d %b %Y, %I:%M %p"
        ) + " WAT"
    except Exception:
        return str(value)


def status_category(description, completed=False, state=""):
    raw = f"{description or ''} {state or ''}".lower()
    if completed or any(x in raw for x in ("final", "finished", "full time", "completed")):
        return "Finished"
    if any(x in raw for x in ("in progress", "live", "halftime", "half time",
                              "quarter", "overtime", "period", "top ", "bottom ")):
        return "Live"
    return "Upcoming"


def get_json(url, params=None, timeout=18):
    response = requests.get(url, headers=HEADERS, params=params or {}, timeout=timeout)
    response.raise_for_status()
    return response.json()


def team_label(competitor):
    team = competitor.get("team") or {}
    return safe_text(team.get("displayName") or team.get("name"), "Unknown")


def parse_event(event, competition):
    comps = event.get("competitions") or []
    if not comps:
        return None
    game = comps[0]
    competitors = game.get("competitors") or []
    home = next((x for x in competitors if x.get("homeAway") == "home"), None)
    away = next((x for x in competitors if x.get("homeAway") == "away"), None)
    if not home or not away:
        return None

    status = game.get("status") or event.get("status") or {}
    stype = status.get("type") or {}
    description = stype.get("description") or stype.get("detail") or "Unknown"
    state = stype.get("state", "")
    category = status_category(description, stype.get("completed", False), state)
    venue = game.get("venue") or {}
    address = venue.get("address") or {}

    def record(c):
        records = c.get("records") or []
        return records[0].get("summary", "Not available") if records else "Not available"

    return {
        "ID": str(event.get("id", "")),
        "Competition": competition,
        "Sport": COMPETITIONS[competition]["sport"],
        "Home": team_label(home),
        "Away": team_label(away),
        "Home ID": str((home.get("team") or {}).get("id", "")),
        "Away ID": str((away.get("team") or {}).get("id", "")),
        "Home Score": safe_text(home.get("score"), ""),
        "Away Score": safe_text(away.get("score"), ""),
        "Home Record": record(home),
        "Away Record": record(away),
        "Status": description,
        "Category": category,
        "Date": event.get("date", ""),
        "Venue": safe_text(venue.get("fullName")),
        "City": safe_text(address.get("city")),
        "Country": safe_text(address.get("country")),
        "Round": safe_text((event.get("season") or {}).get("name")),
        "Source": "ESPN",
    }


# ----------------------- ESPN scoreboards -----------------------

@st.cache_data(ttl=240, show_spinner=False)
def get_espn_competition(competition, days_back=2, days_forward=7):
    """Fetch individual calendar days. NCAA uses a larger group/limit to widen coverage."""
    path = COMPETITIONS[competition]["path"]
    url = f"{ESPN}/{path}/scoreboard"
    today = datetime.now(timezone.utc).date()
    offsets = range(-days_back, days_forward + 1) if competition in BASKETBALL else range(0, 1)
    found = {}
    errors = []

    for offset in offsets:
        day = today + timedelta(days=offset)
        params = {"dates": day.strftime("%Y%m%d"), "limit": 500 if competition == "NCAA Basketball" else 100}
        if competition == "NCAA Basketball":
            params["groups"] = 50
        try:
            data = get_json(url, params)
            for event in data.get("events") or []:
                parsed = parse_event(event, competition)
                if parsed:
                    found[parsed["ID"]] = parsed
        except Exception as exc:
            errors.append(f"{day}: {str(exc)[:130]}")

    return list(found.values()), errors


@st.cache_data(ttl=600, show_spinner=False)
def get_team_schedule(competition, team_id):
    """Fetch the team's schedule for season-level and recent scoring calculations."""
    path = COMPETITIONS[competition]["path"]
    url = f"{ESPN}/{path}/teams/{team_id}/schedule"
    data = get_json(url, {"limit": 1000})
    games = []
    for event in data.get("events") or []:
        parsed = parse_event(event, competition)
        if parsed and parsed["Category"] == "Finished":
            h, a = safe_num(parsed["Home Score"]), safe_num(parsed["Away Score"])
            if h is not None and a is not None:
                if parsed["Home ID"] == str(team_id):
                    games.append({"date": parsed["Date"], "scored": h, "allowed": a,
                                  "opponent": parsed["Away"], "home": True})
                elif parsed["Away ID"] == str(team_id):
                    games.append({"date": parsed["Date"], "scored": a, "allowed": h,
                                  "opponent": parsed["Home"], "home": False})
    games.sort(key=lambda x: x["date"] or "", reverse=True)
    return games


def basketball_projection(competition, match):
    """Estimate team points from actual completed schedule results; never fills missing data."""
    if competition not in BASKETBALL:
        return None
    hid, aid = match.get("Home ID"), match.get("Away ID")
    if not hid or not aid:
        return None
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fh = pool.submit(get_team_schedule, competition, hid)
            fa = pool.submit(get_team_schedule, competition, aid)
            hg, ag = fh.result(), fa.result()
    except Exception:
        return None

    if len(hg) < 3 or len(ag) < 3:
        return {"available": False, "reason": "Not enough completed team games in the feed.",
                "home_games": len(hg), "away_games": len(ag)}

    def averages(games):
        season_for = sum(x["scored"] for x in games) / len(games)
        season_against = sum(x["allowed"] for x in games) / len(games)
        recent = games[:5]
        recent_for = sum(x["scored"] for x in recent) / len(recent)
        recent_against = sum(x["allowed"] for x in recent) / len(recent)
        return {
            "for": season_for, "against": season_against,
            "recent_for": recent_for, "recent_against": recent_against,
            "count": len(games), "recent_count": len(recent)
        }

    h, a = averages(hg), averages(ag)

    # Blend season and recent performance, then match each offence against opponent defence.
    h_off = 0.65 * h["for"] + 0.35 * h["recent_for"]
    h_def = 0.65 * h["against"] + 0.35 * h["recent_against"]
    a_off = 0.65 * a["for"] + 0.35 * a["recent_for"]
    a_def = 0.65 * a["against"] + 0.35 * a["recent_against"]

    home_points = (h_off + a_def) / 2
    away_points = (a_off + h_def) / 2
    # Small home-court adjustment; different game environments remain separately calculated.
    home_points += 1.5 if competition == "NBA" else 2.0
    home_points = round(home_points)
    away_points = round(away_points)

    # Descriptive data-coverage indicator, not a probability of winning.
    coverage = min(100, round((min(h["count"], 20) + min(a["count"], 20)) / 40 * 100))
    if min(h["count"], a["count"]) >= 10:
        confidence = "Stronger data coverage"
    elif min(h["count"], a["count"]) >= 5:
        confidence = "Moderate data coverage"
    else:
        confidence = "Limited data coverage"

    return {
        "available": True, "home_points": home_points, "away_points": away_points,
        "total": home_points + away_points, "home_stats": h, "away_stats": a,
        "coverage": coverage, "confidence": confidence
    }


# -------------------------- standings --------------------------

@st.cache_data(ttl=900, show_spinner=False)
def get_standings(competition):
    if competition not in COMPETITIONS or COMPETITIONS[competition]["sport"] != "Football":
        return None, "Standings endpoint is only configured for the football leagues."
    path = COMPETITIONS[competition]["path"]
    url = f"{ESPN_V2}/{path}/standings"
    try:
        data = get_json(url)
        rows = []
        def walk(node):
            if isinstance(node, dict):
                entries = node.get("standings", {}).get("entries") if isinstance(node.get("standings"), dict) else None
                if entries:
                    for entry in entries:
                        team = entry.get("team") or {}
                        row = {"Team": team.get("displayName", team.get("name", "Unknown"))}
                        for stat in entry.get("stats") or []:
                            name = stat.get("name") or stat.get("abbreviation") or stat.get("displayName")
                            if name:
                                row[str(name)] = stat.get("displayValue", stat.get("value", ""))
                        rows.append(row)
                for child in node.get("children") or []:
                    walk(child)
        walk(data)
        if rows:
            return pd.DataFrame(rows), None
        return None, "Feed responded, but its standings format contained no table rows."
    except Exception as exc:
        return None, str(exc)


# --------------------------- ITF feed ---------------------------

def cito_key():
    try:
        return st.secrets.get("CITO_API_KEY", "")
    except Exception:
        return ""


def cito_request(endpoint, params=None):
    key = cito_key()
    if not key:
        raise ValueError("CITO_API_KEY is not configured in Streamlit Secrets.")
    response = requests.get(f"{CITO}/{endpoint}", headers={
        "x-api-key": key, "User-Agent": HEADERS["User-Agent"]
    }, params=params or {}, timeout=18)
    response.raise_for_status()
    return response.json()


def player_name(value):
    if isinstance(value, dict):
        return value.get("name") or value.get("full_name") or "Unknown"
    return value if isinstance(value, str) else "Unknown"


def normalize_itf(item, category):
    players = item.get("players") or []
    p1 = item.get("player1") or {}
    p2 = item.get("player2") or {}
    one = player_name(players[0]) if len(players) >= 2 else player_name(p1)
    two = player_name(players[1]) if len(players) >= 2 else player_name(p2)
    return {
        "ID": str(item.get("id", "")), "Competition": "ITF Tennis", "Sport": "Tennis",
        "Home": one, "Away": two, "Home ID": "", "Away ID": "",
        "Home Score": "", "Away Score": "", "Home Record": "", "Away Record": "",
        "Score": safe_text(item.get("score"), ""), "Status": safe_text(item.get("status"), category),
        "Category": category, "Date": item.get("scheduled_at") or item.get("match_date") or item.get("date", ""),
        "Venue": safe_text(item.get("court")), "City": safe_text(item.get("tournament_name")),
        "Country": safe_text(item.get("country")), "Round": safe_text(item.get("round_name") or item.get("round")),
        "Surface": safe_text(item.get("surface")), "Tournament": safe_text(item.get("tournament_name")),
        "Sets": item.get("sets") or [], "Source": "Cito"
    }


@st.cache_data(ttl=300, show_spinner=False)
def get_itf_matches():
    results, health = [], {}
    for endpoint, category, params in [
        ("matches/upcoming", "Upcoming", {"level": "itf", "limit": 100}),
        ("matches/live", "Live", {"level": "itf", "limit": 100}),
        ("matches/recent", "Finished", {"level": "itf", "limit": 100}),
    ]:
        try:
            data = cito_request(endpoint, params)
            items = data.get("items") if isinstance(data, dict) else data
            if not isinstance(items, list):
                raise ValueError("Unexpected response format: expected a list of matches.")
            for item in items:
                if isinstance(item, dict):
                    results.append(normalize_itf(item, category))
            health[f"ITF {category}"] = f"Responded: {len(items)} records"
        except Exception as exc:
            health[f"ITF {category}"] = f"Unavailable: {str(exc)[:180]}"
    return results, health


# -------------------------- data loading --------------------------

@st.cache_data(ttl=240, show_spinner=False)
def load_all_espn():
    all_matches, health = [], {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = {pool.submit(get_espn_competition, name): name for name in COMPETITIONS}
        for future in as_completed(jobs):
            name = jobs[future]
            try:
                games, errors = future.result()
                all_matches.extend(games)
                if errors and not games:
                    health[name] = f"Unavailable: {errors[0]}"
                elif errors:
                    health[name] = f"Partial: {len(games)} matches; {len(errors)} date request(s) failed"
                else:
                    health[name] = f"Responded: {len(games)} matches"
            except Exception as exc:
                health[name] = f"Unavailable: {str(exc)[:180]}"
    return all_matches, health


def show_matches(data):
    if not data:
        st.info("No match records were returned for this selection.")
        return
    for m in data:
        with st.container(border=True):
            st.caption(f"{m['Competition']} · {m['Status']} · {local_time(m.get('Date'))}")
            left, score, right = st.columns([4, 2, 4])
            left.markdown(f"**{m['Home']}**")
            if m.get("Home Record"):
                left.caption(m["Home Record"])
            if m.get("Score"):
                score.markdown(f"### {m['Score']}")
            elif m["Category"] == "Upcoming":
                score.markdown("### vs")
            else:
                score.markdown(f"### {m['Home Score']} – {m['Away Score']}")
            right.markdown(f"**{m['Away']}**")
            if m.get("Away Record"):
                right.caption(m["Away Record"])
            with st.expander("Match information"):
                a, b = st.columns(2)
                a.write("**Sport:**", m.get("Sport"))
                a.write("**Venue:**", m.get("Venue"))
                a.write("**City:**", m.get("City"))
                b.write("**Round/season:**", m.get("Round"))
                b.write("**Status:**", m.get("Status"))
                b.write("**Source:**", m.get("Source", "ESPN"))
                if m.get("Surface"):
                    b.write("**Surface:**", m["Surface"])
                if m.get("Sets"):
                    st.json(m["Sets"])


def team_games_from_loaded(matches, team_name):
    games = []
    for m in matches:
        if m["Category"] != "Finished" or m["Sport"] == "Tennis":
            continue
        hs, aw = safe_num(m.get("Home Score")), safe_num(m.get("Away Score"))
        if hs is None or aw is None:
            continue
        if team_name.lower() == m["Home"].lower():
            games.append({"Date": m["Date"], "Opponent": m["Away"], "Scored": hs, "Conceded": aw})
        elif team_name.lower() == m["Away"].lower():
            games.append({"Date": m["Date"], "Opponent": m["Home"], "Scored": aw, "Conceded": hs})
    return sorted(games, key=lambda x: x["Date"] or "", reverse=True)


# ----------------------------- UI -----------------------------

st.title("🐾 SportyClaw AI")
st.caption("Multi-sport fixtures, results and statistical performance analysis")
st.info("Educational sports statistics only. No betting picks or odds.")

st.sidebar.title("SportyClaw Menu")
page = st.sidebar.radio("Navigation", [
    "Dashboard", "Upcoming Matches", "Live Matches", "Results",
    "Match Details", "Team Analysis", "Basketball Score Model",
    "League Tables", "Statistics", "Daily AI Analysis", "Feed Health"
])
if st.sidebar.button("Refresh All Data"):
    st.cache_data.clear()
    st.rerun()
st.sidebar.caption("Times are displayed in Nigeria time (WAT).")

with st.spinner("Loading competition feeds..."):
    matches, feed_health = load_all_espn()
    itf_matches, itf_health = get_itf_matches()
    matches.extend(itf_matches)
    feed_health.update(itf_health)

# Remove duplicates without hiding different event states.
dedup = {}
for m in matches:
    key = (m.get("Competition"), m.get("ID"), m.get("Category"))
    dedup[key] = m
matches = list(dedup.values())

st.sidebar.divider()
sport_filter = st.sidebar.selectbox("Sport", ["All Sports", "Football", "Basketball", "Ice Hockey", "Tennis"])
competition_filter = st.sidebar.selectbox("Competition", ["All Competitions"] + ALL_COMPETITIONS)
filtered = matches
if sport_filter != "All Sports":
    filtered = [m for m in filtered if m["Sport"] == sport_filter]
if competition_filter != "All Competitions":
    filtered = [m for m in filtered if m["Competition"] == competition_filter]

upcoming = [m for m in filtered if m["Category"] == "Upcoming"]
live = [m for m in filtered if m["Category"] == "Live"]
finished = [m for m in filtered if m["Category"] == "Finished"]

if page == "Dashboard":
    st.subheader("Main dashboard")
    cols = st.columns(4)
    for col, label, value in zip(cols, ["Matches", "Upcoming", "Live", "Completed"],
                                 [len(filtered), len(upcoming), len(live), len(finished)]):
        col.metric(label, value)
    st.divider()
    st.subheader("Live matches")
    show_matches(live[:10])
    st.subheader("Upcoming matches")
    show_matches(upcoming[:15])
    st.subheader("Latest results")
    show_matches(finished[:10])

elif page == "Upcoming Matches":
    st.subheader("Upcoming fixtures")
    show_matches(upcoming)

elif page == "Live Matches":
    st.subheader("Live matches")
    show_matches(live)

elif page == "Results":
    st.subheader("Completed matches")
    show_matches(finished)

elif page == "Match Details":
    st.subheader("Match details")
    choices = [m for m in filtered if m.get("ID")]
    if not choices:
        st.info("No match events are available.")
    else:
        labels = {f"{m['Competition']} · {m['Home']} vs {m['Away']} · {local_time(m['Date'])}": m for m in choices}
        selected = st.selectbox("Choose a match", list(labels))
        m = labels[selected]
        show_matches([m])
        if m["Competition"] in COMPETITIONS:
            if st.button("Load detailed ESPN summary"):
                try:
                    s
