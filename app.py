
import streamlit as st
import pandas as pd
import numpy as np
import requests
import plotly.express as px
from datetime import date, timedelta

st.set_page_config(
    page_title="Sports Analytics AI",
    page_icon="📊",
    layout="wide"
)

st.markdown("""
<style>
.stApp {background:#0b1120;color:white;}
section[data-testid="stSidebar"] {background:#111827;}
</style>
""", unsafe_allow_html=True)

SPORTS = [
    "Football",
    "Basketball",
    "Tennis",
    "NHL Ice Hockey"
]

if "history" not in st.session_state:
    st.session_state.history = []

st.sidebar.title("SPORTS ANALYTICS AI")
sport = st.sidebar.selectbox("Select Sport", SPORTS)

page = st.sidebar.radio(
    "Navigation",
    ["Dashboard", "Fixtures", "Match Analysis",
     "Statistics", "Analysis History"]
)

@st.cache_data(ttl=900)
def get_sample_results():
    return pd.DataFrame({
        "Sport": ["Football", "Basketball", "Tennis"],
        "Competition": [
            "Sample League",
            "Sample League",
            "Sample Tournament"
        ],
        "Status": ["Demo", "Demo", "Demo"]
    })

if page == "Dashboard":
    st.title("📊 SPORTS ANALYTICS AI")
    st.caption("Worldwide Sports Research Centre")

    a, b, c = st.columns(3)
    a.metric("Sports", "5")
    b.metric("Analysis Engine", "Active")
    c.metric("Live Data", "Not Connected")

    st.subheader("Sports Centre")

    for s in SPORTS:
        st.write("🏆", s)

    st.info(
        "This is the demonstration dashboard. "
        "Live fixtures will be connected after "
        "testing compatible data sources."
    )



elif page == "Fixtures":
    st.title("🌍 Worldwide Fixtures")

    selected_sport = st.selectbox(
        "Choose Sport",
        [
            "Football",
            "Basketball",
            "Tennis",
            "Table Tennis",
            "NHL Ice Hockey"
        ]
    )

    if selected_sport == "NHL Ice Hockey":

        @st.cache_data(ttl=300)
        def load_nhl_matches():
            url = "https://api-web.nhle.com/v1/schedule/now"
            response = requests.get(url, timeout=20)
            response.raise_for_status()
            return response.json()

        if st.button("🔄 Load NHL Matches"):
            st.cache_data.clear()

        try:
            with st.spinner("Loading NHL schedule..."):
                data = load_nhl_matches()

            games = []

            for day in data.get("gameWeek", []):
                for game in day.get("games", []):
                    away = game.get("awayTeam", {})
                    home = game.get("homeTeam", {})

                    away_name = (
                        away.get("commonName", {}).get("default")
                        or away.get("abbrev", "Away")
                    )

                    home_name = (
                        home.get("commonName", {}).get("default")
                        or home.get("abbrev", "Home")
                    )

                    games.append({
                        "Date": game.get("gameDate", ""),
                        "Away Team": away_name,
                        "Away Score": away.get("score", ""),
                        "Home Team": home_name,
                        "Home Score": home.get("score", ""),
                        "Status": game.get("gameState", "")
                    })

                                if games:
                st.success(f"Loaded {len(games)} NHL games")

                for game in games:
                    away_score = game.get("Away Score")
                    home_score = game.get("Home Score")

                    away_score = "—" if away_score is None or away_score == "" else away_score
                    home_score = "—" if home_score is None or home_score == "" else home_score

                    with st.container(border=True):
                        st.caption(f"📅 {game['Date']} | {game['Status']}")
                        st.markdown(f"### ✈️ {game['Away Team']} — {away_score}")
                        st.markdown("**VS**")
                        st.markdown(f"### 🏠 {game['Home Team']} — {home_score}")

            else:
                st.info("No NHL games found in this schedule.")

            st.caption("NHL schedule data. Feed may change.")

        except Exception as e:
            st.error(f"NHL connection error: {e}")

    elif selected_sport in ["Football", "Basketball", "Tennis"]:

        sport_options = {
            "Football": "football",
            "Basketball": "basketball",
            "Tennis": "tennis"
        }

        @st.cache_data(ttl=300)
        def load_matches(sport):
            url = "https://sportscore.com/api/widget/matches/"
            response = requests.get(
                url,
                params={"sport": sport, "limit": 30},
                timeout=20
            )
            response.raise_for_status()
            return response.json().get("matches", [])

        if st.button("🔄 Load Latest Matches"):
            st.cache_data.clear()

        
        try:
            with st.spinner("Loading matches..."):
                matches = load_matches(
                    sport_options[selected_sport]
                )

            if matches:
                st.success(f"Loaded {len(matches)} matches")

                for match in matches:
                    home = match.get("home", "Home")
                    away = match.get("away", "Away")

                    with st.container(border=True):
                        st.markdown(f"### 🏠 {home}")
                        st.markdown("**VS**")
                        st.markdown(f"### ✈️ {away}")

            else:
                st.info("No matches returned right now.")

            st.markdown(
                "[Powered by SportScore](https://sportscore.com/)"
            )

        except Exception as e:
            st.error(f"Data connection error: {e}")
            
            
    else:
        st.warning(
            "Table Tennis data connection has not been added yet."
        )
        

elif page == "Match Analysis":
    st.title(f"📈 {sport} Match Analysis")

    home = st.text_input("Competitor 1")
    away = st.text_input("Competitor 2")

    st.subheader("Last Five Results")

    col1, col2 = st.columns(2)

    with col1:
        st.write("Competitor 1")
        first = [
            st.number_input(
                f"Match {i}",
                min_value=0.0,
                max_value=300.0,
                key=f"first_{i}"
            )
            for i in range(1, 6)
        ]

    with col2:
        st.write("Competitor 2")
        second = [
            st.number_input(
                f"Match {i}",
                min_value=0.0,
                max_value=300.0,
                key=f"second_{i}"
            )
            for i in range(1, 6)
        ]

    if st.button("Analyse Performance"):
        if not home or not away:
            st.error("Enter both competitor names.")
        else:
            avg1 = float(np.mean(first))
            avg2 = float(np.mean(second))

            st.subheader("Results")

            x, y = st.columns(2)
            x.metric(home, f"{avg1:.2f}")
            y.metric(away, f"{avg2:.2f}")

            st.metric(
                "Combined Average",
                f"{avg1 + avg2:.2f}"
            )

            df = pd.DataFrame({
                "Match": range(1, 6),
                home: first,
                away: second
            })

            fig = px.line(
                df,
                x="Match",
                y=[home, away],
                markers=True,
                title="Recent Performance"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

            st.session_state.history.append({
                "Sport": sport,
                "Match": f"{home} vs {away}",
                "Average 1": avg1,
                "Average 2": avg2,
                "Combined": avg1 + avg2
            })

            st.success("Analysis saved.")

elif page == "Statistics":
    st.title("📊 Statistics Centre")

    if st.session_state.history:
        df = pd.DataFrame(st.session_state.history)
        st.dataframe(df, use_container_width=True)
    else:
        st.info("No analysis available yet.")

elif page == "Analysis History":
    st.title("📚 Analysis History")

    if st.session_state.history:
        st.dataframe(
            pd.DataFrame(st.session_state.history),
            use_container_width=True
        )

        if st.button("Clear History"):
            st.session_state.history = []
            st.rerun()
    else:
        st.info("No saved analyses yet.")
        
