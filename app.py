
import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(
    page_title="Sports Analytics Hub",
    page_icon="📊",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background: #0b1120;
    color: #f1f5f9;
}
[data-testid="stMetric"] {
    background: #172033;
    padding: 15px;
    border-radius: 12px;
}
h1, h2, h3 {
    color: #38bdf8;
}
</style>
""", unsafe_allow_html=True)

st.title("🏆 SPORTS ANALYTICS HUB")
st.caption("Tennis • Table Tennis | Worldwide Statistics")

sport = st.sidebar.selectbox(
    "Choose sport",
    ["Tennis", "Table Tennis"]
)

st.sidebar.markdown("---")
st.sidebar.info("Upload your match data to begin.")

st.header(f"{sport} Analytics")

uploaded = st.file_uploader(
    "Upload match data (CSV or Excel)",
    type=["csv", "xlsx"]
)

if uploaded:
    try:
        if uploaded.name.endswith(".csv"):
            df = pd.read_csv(uploaded)
        else:
            excel = pd.ExcelFile(uploaded)
            sheet = st.selectbox("Choose worksheet", excel.sheet_names)
            df = pd.read_excel(uploaded, sheet_name=sheet)

        st.success("Data loaded successfully!")
        st.subheader("Dataset preview")
        st.dataframe(df.head(20), use_container_width=True)

        st.subheader("Dataset overview")
        a, b = st.columns(2)
        a.metric("Total records", len(df))
        b.metric("Total columns", len(df.columns))

        st.subheader("Column settings")
        st.write("Select the columns that identify the players and dates.")

        player_col = st.selectbox(
            "Player column",
            ["Not selected"] + list(df.columns)
        )

        date_col = st.selectbox(
            "Date column",
            ["Not selected"] + list(df.columns)
        )

        result_col = st.selectbox(
            "Result column (optional)",
            ["Not selected"] + list(df.columns)
        )

        if player_col != "Not selected":
            players = sorted(
                df[player_col].dropna().astype(str).unique()
            )

            selected_player = st.selectbox(
                "Choose player",
                players
            )

            player_data = df[
                df[player_col].astype(str) == selected_player
            ].copy()

            if date_col != "Not selected":
                player_data[date_col] = pd.to_datetime(
                    player_data[date_col], errors="coerce"
                )
                player_data = player_data.sort_values(
                    date_col, ascending=False
                )

            st.subheader(f"Player profile: {selected_player}")
            st.metric("Matches in dataset", len(player_data))

            st.dataframe(
                player_data.head(20),
                use_container_width=True
            )

            if result_col != "Not selected":
                st.subheader("Result distribution")
                counts = (
                    player_data[result_col]
                    .astype(str)
                    .value_counts()
                    .reset_index()
                )
                counts.columns = ["Result", "Matches"]

                fig = px.bar(
                    counts,
                    x="Result",
                    y="Matches",
                    title="Recorded results"
                )
                st.plotly_chart(fig, use_container_width=True)

        st.subheader("Full dataset")
        st.dataframe(df, use_container_width=True)

    except Exception as error:
        st.error(f"Could not read this file: {error}")

else:
    st.info(
        "Upload a tennis or table tennis CSV/Excel file "
        "to explore your match statistics."
    )

st.markdown("---")
st.caption("Sports Analytics Hub | Statistics and research")

