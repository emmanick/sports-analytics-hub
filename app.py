
import streamlit as st
import pandas as pd

st.set_page_config(
    page_title="Sports Analytics AI",
    page_icon="📊",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background: #0b1120;
    color: white;
}
section[data-testid="stSidebar"] {
    background: #111827;
}
</style>
""", unsafe_allow_html=True)

st.title("📊 SPORTS ANALYTICS AI")
st.caption("Worldwide Sports Intelligence Platform")

sports = [
    "Football",
    "Basketball",
    "Tennis",
    "Table Tennis",
    "NHL Ice Hockey"
]

sport = st.sidebar.selectbox("Select Sport", sports)

page = st.sidebar.radio(
    "Navigation",
    ["Dashboard", "Match Analysis", "Statistics", "Analysis History"]
)

st.sidebar.success("System Online")

if page == "Dashboard":
    st.title("Welcome to Sports Analytics AI")
    st.write("Your worldwide sports analysis centre.")

    col1, col2, col3 = st.columns(3)
    col1.metric("Sports Covered", "5")
    col2.metric("Analysis Engine", "Ready")
    col3.metric("Data Connection", "Pending")

    st.subheader("Available Sports")

    for name in sports:
        st.write("🏆", name)

elif page == "Match Analysis":
    st.title(f"{sport} Analysis")

    home = st.text_input("First Team / Player")
    away = st.text_input("Second Team / Player")

    if st.button("Analyse Match"):
        if home and away:
            st.info(
                f"Analysis request: {home} vs {away}"
            )
            st.warning(
                "Live statistical data connection "
                "will be added in the next development stage."
            )
        else:
            st.error("Enter both competitors.")

elif page == "Statistics":
    st.title("Sports Statistics")
    st.info("Historical statistics engine coming next.")

elif page == "Analysis History":
    st.title("Saved Analysis")
    st.info("Your saved match analyses will appear here.")
    
