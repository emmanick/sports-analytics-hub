
import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(
    page_title="Sports Analytics Hub",
    page_icon="🏓",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background: #0b1120;
    color: #f1f5f9;
}
[data-testid="stMetric"] {
    background: #172338;
    padding: 15px;
    border-radius: 12px;
}
h1, h2, h3 {
    color: #38bdf8;
}
</style>
""", unsafe_allow_html=True)

st.title("🏆 SPORTS ANALYTICS HUB")
st.caption("Worldwide Sports Performance Analysis")

sport = st.sidebar.selectbox(
    "Select Sport",
    ["Table Tennis", "Tennis"]
)

st.sidebar.info("Upload your match dataset to begin.")

uploaded = st.file_uploader(
    "Upload your Excel or CSV dataset",
    type=["xlsx", "xls", "csv"]
)

if uploaded is None:
    st.info("Upload your match dataset to start analysing.")
    st.stop()

try:
    if uploaded.name.endswith(".csv"):
        df = pd.read_csv(uploaded)
    else:
        excel = pd.ExcelFile(uploaded)
        sheet = st.selectbox(
            "Choose worksheet",
            excel.sheet_names
        )
        df = pd.read_excel(uploaded, sheet_name=sheet)

except Exception as e:
    st.error(f"Could not read file: {e}")
    st.stop()

df.columns = [str(c).strip() for c in df.columns]

st.subheader("Dataset Overview")

# Table Tennis workbook structure
required = [
    "Date", "Competition / League", "Country",
    "Format", "Player A", "Player B",
    "A Sets Won", "B Sets Won",
    "A Points Won", "B Points Won"
]

if sport == "Table Tennis":

    missing = [c for c in required if c not in df.columns]

    if missing:
        st.error("This worksheet does not have the expected Table Tennis columns.")
        st.write("Available columns:", list(df.columns))
        st.stop()

    data = df.copy()

    data["Date"] = pd.to_datetime(
        data["Date"], errors="coerce"
    )

    numeric = [
        "A Sets Won", "B Sets Won",
        "A Points Won", "B Points Won"
    ]

    for col in numeric:
        data[col] = pd.to_numeric(
            data[col], errors="coerce"
        )

    data = data.dropna(
        subset=[
            "Player A", "Player B",
            "A Sets Won", "B Sets Won"
        ]
    )

    data = data[
        (data["Player A"].astype(str).str.strip() != "") &
        (data["Player B"].astype(str).str.strip() != "")
    ].copy()

    data["Winner"] = data.apply(
        lambda r: r["Player A"]
        if r["A Sets Won"] > r["B Sets Won"]
        else (
            r["Player B"]
            if r["B Sets Won"] > r["A Sets Won"]
            else "Draw"
        ),
        axis=1
    )

    data["Total Sets"] = (
        data["A Sets Won"] + data["B Sets Won"]
    )

    if data.empty:
        st.warning(
            "No completed matches found. "
            "Your MATCH DATA sheet is currently a blank template. "
            "Add completed match records before analysis."
        )
        st.stop()

    st.success("Table Tennis data loaded successfully.")

    c1, c2, c3 = st.columns(3)
    c1.metric("Completed Matches", len(data))
    c2.metric(
        "Unique Players",
        pd.unique(
            pd.concat([data["Player A"], data["Player B"]])
        ).size
    )
    c3.metric(
        "Competitions",
        data["Competition / League"].nunique()
    )

    st.divider()

    st.subheader("Filter Matches")

    countries = sorted(
        data["Country"].dropna().astype(str).unique()
    )
    competitions = sorted(
        data["Competition / League"].dropna().astype(str).unique()
    )

    selected_countries = st.multiselect(
        "Country", countries, default=countries
    )

    selected_competitions = st.multiselect(
        "Competition", competitions,
        default=competitions
    )

    filtered = data[
        data["Country"].astype(str).isin(selected_countries) &
        data["Competition / League"].astype(str).isin(selected_competitions)
    ].copy()

    st.subheader("Player Performance")

    players = sorted(
        pd.unique(
            pd.concat([
                filtered["Player A"],
                filtered["Player B"]
            ])
        ).tolist()
    )

    if not players:
        st.warning("No players match the selected filters.")
        st.stop()

    player = st.selectbox("Choose Player", players)

    def player_matches(name):
        a = filtered[filtered["Player A"] == name].copy()
        b = filtered[filtered["Player B"] == name].copy()

        a["Sets For"] = a["A Sets Won"]
        a["Sets Against"] = a["B Sets Won"]
        a["Points For"] = a["A Points Won"]
        a["Points Against"] = a["B Points Won"]

        b["Sets For"] = b["B Sets Won"]
        b["Sets Against"] = b["A Sets Won"]
        b["Points For"] = b["B Points Won"]
        b["Points Against"] = b["A Points Won"]

        a["Result"] = a["Winner"].apply(
            lambda x: "Win" if x == name else "Loss"
        )
        b["Result"] = b["Winner"].apply(
            lambda x: "Win" if x == name else "Loss"
        )

        result = pd.concat([a, b])

        return result.sort_values(
            "Date", ascending=False, na_position="last"
        )

    matches = player_matches(player)

    st.write(f"### {player}")

    last_period = st.selectbox(
        "Recent match sample",
        [5, 10, 20, 50, 100],
        index=0
    )

    recent = matches.head(last_period)

    played = len(recent)
    wins = (recent["Result"] == "Win").sum()
    losses = (recent["Result"] == "Loss").sum()

    win_rate = wins / played * 100 if played else 0

    avg_sets_for = recent["Sets For"].mean()
    avg_sets_against = recent["Sets Against"].mean()

    avg_points_for = recent["Points For"].mean()
    avg_points_against = recent["Points Against"].mean()

    m1, m2, m3 = st.columns(3)
    m1.metric("Matches", played)
    m2.metric("Wins", int(wins))
    m3.metric("Win Rate", f"{win_rate:.1f}%")

    m4, m5, m6 = st.columns(3)
    m4.metric("Average Sets Won", f"{avg_sets_for:.2f}")
    m5.metric("Average Sets Lost", f"{avg_sets_against:.2f}")
    m6.metric("Average Points Won", f"{avg_points_for:.1f}")

    st.metric(
        "Average Points Conceded",
        f"{avg_points_against:.1f}"
    )

    st.subheader("Recent Match History")

    display_cols = [
        "Date", "Competition / League", "Country",
        "Player A", "Player B", "A Sets Won",
        "B Sets Won", "Winner"
    ]

    st.dataframe(
        recent[display_cols],
        use_container_width=True
    )

    st.subheader("Recent Results Chart")

    chart = recent.copy()
    chart["Match"] = range(1, len(chart) + 1)

    fig = px.bar(
        chart.sort_values("Match"),
        x="Match",
        y="Sets For",
        color="Result",
        title=f"{player} - Sets Won in Recent Matches"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.divider()

    st.subheader("Player Comparison")

    col1, col2 = st.columns(2)

    with col1:
        player_a = st.selectbox(
            "First Player", players, key="compare_a"
        )

    with col2:
        player_b = st.selectbox(
            "Second Player", players,
            index=min(1, len(players)-1),
            key="compare_b"
        )

    if player_a != player_b:

        def summary(name):
            recent_player = player_matches(name).head(5)
            count = len(recent_player)

            return {
                "Player": name,
                "Matches": count,
                "Wins": int(
                    (recent_player["Result"] == "Win").sum()
                ),
                "Win Rate": (
                    round(
                        (recent_player["Result"] == "Win").mean() * 100,
                        1
                    ) if count else 0
                ),
                "Avg Sets Won": round(
                    recent_player["Sets For"].mean(), 2
                ) if count else 0,
                "Avg Sets Lost": round(
                    recent_player["Sets Against"].mean(), 2
                ) if count else 0
            }

        comparison = pd.DataFrame([
            summary(player_a),
            summary(player_b)
        ])

        st.dataframe(
            comparison,
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    st.subheader("All Uploaded Match Records")

    st.dataframe(
        filtered,
        use_container_width=True
    )

else:
    st.info(
        "The Tennis analysis module will be added next. "
        "Upload a tennis dataset after selecting Tennis."
    )
    
