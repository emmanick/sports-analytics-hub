
import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import date
import urllib.request
import urllib.error
import json
import base64

def github_request(method, payload=None):
    token = st.secrets["GITHUB_TOKEN"]
    repo = st.secrets["GITHUB_REPO"]

    url = f"https://api.github.com/repos/{repo}/contents/table_tennis_matches.csv"

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    if payload is not None:
        payload["message"] = "Update Table Tennis match records"
        data = json.dumps(payload).encode("utf-8")
    else:
        data = None

    request = urllib.request.Request(
        url, data=data, headers=headers, method=method
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise

def load_matches():
    result = github_request("GET")

    columns = [
        "Date", "Country", "Competition / League",
        "Format", "Player A", "Player B",
        "A Sets Won", "B Sets Won",
        "A Points Won", "B Points Won"
    ]

    if result is None:
        return pd.DataFrame(columns=columns)

    content = base64.b64decode(result["content"]).decode("utf-8")
    return pd.read_csv(pd.io.common.StringIO(content))

def save_match(new_match):
    current = load_matches()

    updated = pd.concat(
        [current, pd.DataFrame([new_match])],
        ignore_index=True
    )

    github_request(
        "PUT",
        {
            "message": "Add new table tennis match",
            "content": base64.b64encode(
                updated.to_csv(index=False).encode()
            ).decode()
        }
    )

    return updated
def fetch_yesterday_results():
    url = "https://api.tabletennisapi.com/v1/results/yesterday"

    
    headers = {
        "Authorization": f"Bearer {st.secrets['TABLE_TENNIS_API_KEY']}",
        "Accept": "application/json"
    }

    request = urllib.request.Request(url, headers=headers)

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))

    return result.get("data", [])

    content = base64.b64encode(
        updated.to_csv(index=False).encode("utf-8")
    ).decode("utf-8")

    old = github_request("GET")
    payload = {"content": content}

    if old:
        payload["sha"] = old["sha"]

    github_request("PUT", payload)
    return updated
st.set_page_config(
    page_title="Sports Analytics Hub",
    page_icon="🏓",
    layout="wide"
)

st.markdown("""
<style>
.stApp {background:#0b1120;color:#f1f5f9}
[data-testid="stMetric"] {
    background:#172338;padding:15px;border-radius:12px
}
h1,h2,h3 {color:#38bdf8}
</style>
""", unsafe_allow_html=True)

st.title("🏆 SPORTS ANALYTICS HUB")
st.caption("Worldwide Sports Performance Analysis")

if "matches" not in st.session_state:
    try:
        st.session_state.matches = load_matches()
    except Exception as e:
        st.error(f"Could not load saved match data: {e}")
        st.stop()

st.sidebar.title("Navigation")

page = st.sidebar.radio(
    "Choose Section",
    [
        "Dashboard",
        "Add Match",
        "Automatic Results",
        "Player Analysis",
        "Player Comparison"
    ]
)

st.sidebar.caption("Table Tennis Analytics")
    
if page == "Automatic Results":
    st.header("🌍 Automatic Table Tennis Results")

    st.write("Fetch completed matches from the data provider.")

    if st.button("Fetch Yesterday's Results"):
        try:
            with st.spinner("Fetching results..."):
                results = fetch_yesterday_results()

            st.success(f"Retrieved {len(results)} records.")

            if results:
                st.json(results)
            else:
                st.info("No results were returned.")

        except Exception as e:
            st.error(f"Could not fetch results: {e}")
if page == "Add Match":
    st.header("➕ Enter Completed Match")

    with st.form("match_form"):
        match_date = st.date_input("Match Date", value=date.today())
        country = st.text_input("Country")
        competition = st.text_input("Competition / League")
        match_format = st.selectbox(
            "Format", ["Singles", "Doubles", "Team"]
        )

        player_a = st.text_input("Player A")
        player_b = st.text_input("Player B")

        c1, c2 = st.columns(2)

        with c1:
            sets_a = st.number_input(
                "Player A Sets Won", min_value=0, max_value=10, value=0
            )
            points_a = st.number_input(
                "Player A Total Points Won", min_value=0, value=0
            )

        with c2:
            sets_b = st.number_input(
                "Player B Sets Won", min_value=0, max_value=10, value=0
            )
            points_b = st.number_input(
                "Player B Total Points Won", min_value=0, value=0
            )

        submitted = st.form_submit_button("Save Match")

        if submitted:
            if not all([
                country.strip(), competition.strip(),
                player_a.strip(), player_b.strip()
            ]):
                st.error("Complete all player, country and competition fields.")
            elif player_a.strip().casefold() == player_b.strip().casefold():
                st.error("Enter two different players.")
            elif sets_a == sets_b:
                st.error("The completed match must have a winner.")
            else:
                new_match = {
                    "Date": pd.Timestamp(match_date),
                    "Country": country.strip(),
                    "Competition / League": competition.strip(),
                    "Format": match_format,
                    "Player A": player_a.strip(),
                    "Player B": player_b.strip(),
                    "A Sets Won": sets_a,
                    "B Sets Won": sets_b,
                    "A Points Won": points_a,
                    "B Points Won": points_b
                }

            
            try:
                st.session_state.matches = save_match(new_match)
                st.success("Match saved permanently to your private GitHub repository!")
            except Exception as e:
                st.error(f"Could not save match: {e}") 


elif page == "Dashboard":
    st.header("📊 Dashboard")

    df = st.session_state.matches

    a, b, c = st.columns(3)
    a.metric("Matches Recorded", len(df))

    if len(df):
        players = pd.unique(
            pd.concat([df["Player A"], df["Player B"]])
        )
        b.metric("Players", len(players))
        c.metric("Competitions", df["Competition / League"].nunique())

        st.subheader("Latest Match Records")
        st.dataframe(df, use_container_width=True)
    else:
        b.metric("Players", 0)
        c.metric("Competitions", 0)
        st.info("Start by adding completed matches in Add Match.")

elif page == "Player Analysis":
    st.header("📈 Player Analysis")

    df = st.session_state.matches

    if df.empty:
        st.info("Add completed matches first.")
    else:
        players = sorted(set(
            df["Player A"].tolist() + df["Player B"].tolist()
        ))

        player = st.selectbox("Select Player", players)
        period = st.selectbox("Recent Matches", [5, 10, 20, 50])

        a = df[df["Player A"] == player].copy()
        b = df[df["Player B"] == player].copy()

        a["Sets For"] = a["A Sets Won"]
        a["Sets Against"] = a["B Sets Won"]
        a["Points For"] = a["A Points Won"]
        a["Points Against"] = a["B Points Won"]

        b["Sets For"] = b["B Sets Won"]
        b["Sets Against"] = b["A Sets Won"]
        b["Points For"] = b["B Points Won"]
        b["Points Against"] = b["A Points Won"]

        a["Result"] = (a["A Sets Won"] > a["B Sets Won"]).map(
            {True: "Win", False: "Loss"}
        )
        b["Result"] = (b["B Sets Won"] > b["A Sets Won"]).map(
            {True: "Win", False: "Loss"}
        )

        history = pd.concat([a, b]).sort_values(
            "Date", ascending=False
        ).head(period)

        played = len(history)
        wins = (history["Result"] == "Win").sum()

        win_rate = wins / played * 100 if played else 0

        x, y, z = st.columns(3)
        x.metric("Matches", played)
        y.metric("Wins", int(wins))
        z.metric("Win Rate", f"{win_rate:.1f}%")

        x, y, z = st.columns(3)
        x.metric("Average Sets Won", f"{history['Sets For'].mean():.2f}")
        y.metric("Average Sets Lost", f"{history['Sets Against'].mean():.2f}")
        z.metric("Average Points Won", f"{history['Points For'].mean():.1f}")

        st.subheader("Recent Match History")
        st.dataframe(history, use_container_width=True)

        chart = history.copy()
        chart["Match"] = range(1, len(chart) + 1)

        fig = px.bar(
            chart,
            x="Match",
            y="Sets For",
            color="Result",
            title="Sets Won in Recent Matches"
        )
        st.plotly_chart(fig, use_container_width=True)

elif page == "Player Comparison":
    st.header("⚔️ Player Comparison")

    df = st.session_state.matches

    if df.empty:
        st.info("Add completed matches first.")
    else:
        players = sorted(set(
            df["Player A"].tolist() + df["Player B"].tolist()
        ))

        if len(players) < 2:
            st.info("Add matches involving at least two players.")
        else:
            p1 = st.selectbox("First Player", players)
            p2 = st.selectbox(
                "Second Player", players,
                index=1
            )

            def player_stats(name):
                a = df[df["Player A"] == name].copy()
                b = df[df["Player B"] == name].copy()

                a["Sets For"] = a["A Sets Won"]
                a["Sets Against"] = a["B Sets Won"]
                a["Win"] = a["A Sets Won"] > a["B Sets Won"]

                b["Sets For"] = b["B Sets Won"]
                b["Sets Against"] = b["A Sets Won"]
                b["Win"] = b["B Sets Won"] > b["A Sets Won"]

                history = pd.concat([a, b]).sort_values(
                    "Date", ascending=False
                ).head(5)

                n = len(history)

                return {
                    "Player": name,
                    "Matches": n,
                    "Wins": int(history["Win"].sum()),
                    "Win Rate": round(
                        history["Win"].mean() * 100, 1
                    ) if n else 0,
                    "Average Sets Won": round(
                        history["Sets For"].mean(), 2
                    ) if n else 0,
                    "Average Sets Lost": round(
                        history["Sets Against"].mean(), 2
                    ) if n else 0
                }

            if p1 == p2:
                st.warning("Choose two different players.")
            else:
                st.dataframe(
                    pd.DataFrame([
                        player_stats(p1),
                        player_stats(p2)
                    ]),
                    use_container_width=True,
                    hide_index=True
                )

st.divider()

st.subheader("📥 Export Your Match Records")

df = st.session_state.matches

st.download_button(
    "Download Match Data CSV",
    data=df.to_csv(index=False).encode("utf-8"),
    file_name="table_tennis_matches.csv",
    mime="text/csv"
)
