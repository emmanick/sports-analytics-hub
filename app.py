
import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import requests

st.set_page_config(
    page_title="Sports Analytics AI",
    page_icon="📊",
    layout="wide"
)

st.title("📊 SPORTS ANALYTICS AI")
st.caption("Worldwide Sports Statistics & Analysis")

SPORTS = [
    "Football",
    "Basketball",
    "Tennis",
    "Table Tennis",
    "NHL Ice Hockey"
]

sport = st.sidebar.selectbox("Select Sport", SPORTS)

page = st.sidebar.radio(
    "Navigation",
    ["Dashboard", "Match Analysis", "Statistics", "Analysis History"]
)

if "history" not in st.session_state:
    st.session_state.history = []

if page == "Dashboard":
    st.title("Welcome to Sports Analytics AI")

    a, b, c = st.columns(3)
    a.metric("Sports", "5")
    b.metric("Analysis Engine", "Active")
    c.metric("Data API", "Not Connected")

    st.subheader("Sports Centre")

    for s in SPORTS:
        st.write("🏆", s)

    st.info("Enter recent results in Match Analysis to begin.")

elif page == "Match Analysis":

    st.header(f"{sport} Analysis")

    st.subheader("Match Details")

    home = st.text_input("First Team / Player")
    away = st.text_input("Second Team / Player")

    st.subheader("Recent Results")

    st.write("Enter the last five results for each competitor.")

    col1, col2 = st.columns(2)

    with col1:
        st.write(home if home else "Competitor 1")
        first = [
            st.number_input(f"Result {i}", min_value=0.0,
                            max_value=300.0, key=f"a{i}")
            for i in range(1, 6)
        ]

    with col2:
        st.write(away if away else "Competitor 2")
        second = [
            st.number_input(f"Result {i}", min_value=0.0,
                            max_value=300.0, key=f"b{i}")
            for i in range(1, 6)
        ]

    if st.button("Calculate Statistics"):
        if home and away:

            avg1 = np.mean(first)
            avg2 = np.mean(second)

            st.subheader("Statistical Results")

            x, y = st.columns(2)

            x.metric(f"{home} Average", f"{avg1:.2f}")
            y.metric(f"{away} Average", f"{avg2:.2f}")

            difference = avg1 - avg2

            st.metric("Average Difference", f"{difference:.2f}")

            data = pd.DataFrame({
                "Match": range(1, 6),
                home: first,
                away: second
            })

            fig = px.line(
                data,
                x="Match",
                y=[home, away],
                markers=True,
                title="Recent Performance"
            )

            st.plotly_chart(fig, use_container_width=True)

            st.info(
                "These are descriptive averages, not verified "
                "match outcome probabilities."
            )

            st.session_state.history.append({
                "Sport": sport,
                "Match": f"{home} vs {away}",
                "Average 1": round(avg1, 2),
                "Average 2": round(avg2, 2)
            })

        else:
            st.error("Enter both competitor names.")

elif page == "Statistics":

    st.header("Statistics Centre")

    if st.session_state.history:
        df = pd.DataFrame(st.session_state.history)
        st.dataframe(df, use_container_width=True)
    else:
        st.info("No analysis available yet.")

elif page == "Analysis History":

    st.header("Analysis History")

    if st.session_state.history:
        st.dataframe(
            pd.DataFrame(st.session_state.history),
            use_container_width=True
        )
    else:
        st.info("Your saved analyses will appear here.")
        
