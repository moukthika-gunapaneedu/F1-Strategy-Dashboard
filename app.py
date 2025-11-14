import warnings
warnings.filterwarnings("ignore")

import os
import fastf1
import streamlit as st
import pandas as pd
import plotly.express as px

# ---------------------------
# FASTF1 CACHE
# ---------------------------
os.makedirs("cache", exist_ok=True)
fastf1.Cache.enable_cache("cache")

# ---------------------------
# STREAMLIT PAGE CONFIG
# ---------------------------
st.set_page_config(
    page_title="F1 Team Strategy Dashboard",
    layout="wide",
    page_icon="🏎️",
)

# Light creme background + base typography
st.markdown(
    """
    <style>
    .main {
        background-color: #fdf7ee;
        color: #222222;
        font-family: "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
    }
    h1, h2, h3 {
        color: #222222 !important;
        letter-spacing: 0.02em;
    }
    .block-container {
        padding-top: 1rem;
        padding-bottom: 2rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------
# COLOR PALETTE (no green, no red)
# ---------------------------
BLUE = "#4A90E2"          # main accent blue
BLUE_DARK = "#274B7A"     # darker blue
GREY_DARK = "#4A4A4A"     # dark grey
GREY_MED = "#7A7A7A"      # medium grey

SINGLE = [BLUE]  # single-series charts
PALETTE = [BLUE, BLUE_DARK, GREY_DARK, GREY_MED]  # multiple drivers


# ---------------------------
# HELPERS
# ---------------------------
@st.cache_data
def load_schedule(year: int) -> pd.DataFrame:
    schedule = fastf1.get_event_schedule(year)
    schedule = schedule[schedule["EventFormat"].isin(["conventional", "sprint"])]
    return schedule[["RoundNumber", "EventName", "EventFormat"]].reset_index(drop=True)


@st.cache_data
def load_session_data(year: int, round_number: int):
    """Load race session and create laps + pits tables."""
    session = fastf1.get_session(year, round_number, "R")
    session.load()

    laps = session.laps.copy()
    laps = laps[~laps["LapTime"].isna()].copy()

    laps["lap"] = laps["LapNumber"].astype(int)
    laps["driver"] = laps["Driver"]
    laps["team"] = laps["Team"]
    laps["compound"] = laps["Compound"]
    laps["stint"] = laps["Stint"].astype("Int64")
    laps["lap_time_s"] = laps["LapTime"].dt.total_seconds()

    # Pit info (relaxed so we don't lose rows)
    pit_laps = laps[~laps["PitOutTime"].isna()].copy()
    pit_laps["pit_in"] = pit_laps["PitInTime"]
    pit_laps["pit_out"] = pit_laps["PitOutTime"]
    pit_laps["pit_duration_s"] = (
        pit_laps["pit_out"] - pit_laps["pit_in"]
    ).dt.total_seconds()

    pits = pit_laps[["driver", "team", "lap", "pit_duration_s", "compound", "stint"]].copy()

    return laps, pits


# ---------------------------
# SIDEBAR
# ---------------------------
st.sidebar.title("Controls")

years = list(range(2018, 2025))
year = st.sidebar.selectbox("Season", years, index=len(years) - 2)

schedule = load_schedule(year)
event_name = st.sidebar.selectbox("Grand Prix", schedule["EventName"].tolist())

event_row = schedule[schedule["EventName"] == event_name].iloc[0]
round_number = int(event_row["RoundNumber"])

st.sidebar.write(f"**Round:** {round_number}")
st.sidebar.write(f"**Format:** {event_row['EventFormat'].capitalize()}")
st.sidebar.markdown("---")
st.sidebar.caption("First load for a race can take a little while (FastF1 download).")

# ---------------------------
# LOAD DATA
# ---------------------------
with st.spinner("Loading race data..."):
    try:
        laps, pits = load_session_data(year, round_number)
    except Exception as e:
        st.error(f"Error loading data: {e}")
        st.stop()

if laps.empty:
    st.warning("No lap data available for this race.")
    st.stop()

# ---------------------------
# TEAM & DRIVER SELECTION
# ---------------------------
teams = sorted(laps["team"].dropna().unique().tolist())
team = st.sidebar.selectbox("Team", teams)

team_laps = laps[laps["team"] == team].copy()
team_pits = pits[pits["team"] == team].copy()

drivers = sorted(team_laps["driver"].dropna().unique().tolist())
drivers_selected = st.sidebar.multiselect(
    "Drivers",
    options=drivers,
    default=drivers,
)

team_laps = team_laps[team_laps["driver"].isin(drivers_selected)]
team_pits = team_pits[team_pits["driver"].isin(drivers_selected)]

# ---------------------------
# TITLE
# ---------------------------
st.title("F1 Team Strategy Dashboard")
st.markdown(
    f"**Race:** {year} {event_name}  •  **Team:** {team}  \n"
    "Simple, high-level view of tyre choices, pit strategy, and race pace for the selected team."
)

# ---------------------------
# KPI BAR (Power BI style)
# ---------------------------
st.markdown("---")

kpi_col1, kpi_col2, kpi_col3, kpi_col4 = st.columns(4)

if not team_laps.empty:
    total_laps = len(team_laps)
    avg_lap_time = team_laps["lap_time_s"].mean()
    fastest_lap = team_laps["lap_time_s"].min()
else:
    total_laps = 0
    avg_lap_time = None
    fastest_lap = None

total_pitstops = len(team_pits) if not team_pits.empty else 0

# Average pit duration (if available)
if not team_pits.empty and "pit_duration_s" in team_pits.columns:
    valid_pits = team_pits.dropna(subset=["pit_duration_s"])
    avg_pit_duration = (
        valid_pits["pit_duration_s"].mean() if not valid_pits.empty else None
    )
else:
    avg_pit_duration = None

kpi_col1.metric("Laps completed", f"{total_laps}")
kpi_col2.metric("Total pit stops", f"{total_pitstops}")
kpi_col3.metric(
    "Avg lap time (s)",
    f"{avg_lap_time:.2f}" if avg_lap_time is not None else "–"
)
kpi_col4.metric(
    "Avg pit duration (s)",
    f"{avg_pit_duration:.2f}" if avg_pit_duration is not None else "–"
)

st.markdown("---")

# ---------------------------
# TYRE USAGE (BAR)
# ---------------------------
st.subheader("Tyre usage (laps on each compound)")

if not team_laps.empty:
    tyre_counts = (
        team_laps.groupby("compound")
        .size()
        .reset_index(name="laps")
        .sort_values("laps", ascending=True)
    )

    fig_tyre = px.bar(
        tyre_counts,
        x="laps",
        y="compound",
        orientation="h",
        template="simple_white",
        color_discrete_sequence=SINGLE,
        labels={"laps": "Number of laps", "compound": "Tyre compound"},
    )
    fig_tyre.update_layout(
        margin=dict(l=10, r=10, t=30, b=30),
        showlegend=False,
    )
    st.plotly_chart(fig_tyre, use_container_width=True)
    st.caption(
        "Soft tyres are faster but wear out quickly; hard tyres are slower but last longer. "
        "This chart shows how many laps the team spent on each compound."
    )
else:
    st.info("No lap data for this team.")

st.markdown("---")

# ---------------------------
# RACE PACE (LINE)
# ---------------------------
st.subheader("Race pace (lap time across the race)")

if not team_laps.empty:
    fig_pace = px.line(
        team_laps,
        x="lap",
        y="lap_time_s",
        color="driver",
        template="simple_white",
        color_discrete_sequence=PALETTE,
        labels={"lap": "Lap number", "lap_time_s": "Lap time (seconds)"},
    )
    fig_pace.update_layout(
        margin=dict(l=10, r=10, t=30, b=30),
    )
    st.plotly_chart(fig_pace, use_container_width=True)
    st.caption(
        "Each line shows lap time over the race for a driver. Lower lines mean faster laps. "
        "Use this to see how pace changes after pit stops or tyre changes."
    )
else:
    st.info("No lap data for this team.")

st.markdown("---")

# ---------------------------
# PIT TIMELINE (SCATTER)
# ---------------------------
st.subheader("When pit stops happened")

if not team_pits.empty:
    use_size = (
        "pit_duration_s" in team_pits.columns
        and not team_pits["pit_duration_s"].isna().all()
        and team_pits["pit_duration_s"].nunique() > 1
    )

    if use_size:
        fig_timeline = px.scatter(
            team_pits,
            x="lap",
            y="driver",
            color="driver",
            size="pit_duration_s",
            size_max=16,
            template="simple_white",
            color_discrete_sequence=PALETTE,
            labels={
                "lap": "Lap number",
                "driver": "Driver",
                "pit_duration_s": "Pit duration (s)",
            },
            hover_data={"compound": True, "stint": True},
        )
    else:
        fig_timeline = px.scatter(
            team_pits,
            x="lap",
            y="driver",
            color="driver",
            template="simple_white",
            color_discrete_sequence=PALETTE,
            labels={"lap": "Lap number", "driver": "Driver"},
            hover_data={"compound": True, "stint": True},
        )

    fig_timeline.update_layout(
        margin=dict(l=10, r=10, t=30, b=30),
    )
    st.plotly_chart(fig_timeline, use_container_width=True)
    st.caption(
        "Each point is a pit stop. The lap axis shows *when* the stop happened; the driver axis shows "
        "who stopped. Bubble size (when available) reflects how long the stop took."
    )
else:
    st.info("No pit stops recorded for this selection.")

st.markdown("---")

# ---------------------------
# STINT PACE (AVG LAP BY STINT)
# ---------------------------
st.subheader("Average lap time by stint")

if not team_laps.empty and "stint" in team_laps.columns:
    stint_data = team_laps.dropna(subset=["stint"]).copy()
    if not stint_data.empty:
        avg_stints = (
            stint_data.groupby(["driver", "stint"])
            .agg(avg_lap_time=("lap_time_s", "mean"))
            .reset_index()
        )

        fig_stint = px.line(
            avg_stints,
            x="stint",
            y="avg_lap_time",
            color="driver",
            markers=True,
            template="simple_white",
            color_discrete_sequence=PALETTE,
            labels={"stint": "Stint number", "avg_lap_time": "Average lap time (s)"},
        )
        fig_stint.update_layout(
            margin=dict(l=10, r=10, t=30, b=30),
        )
        st.plotly_chart(fig_stint, use_container_width=True)
        st.caption(
            "A stint is the group of laps between pit stops on the same tyre set. "
            "Lower points mean faster average pace in that stint. Compare how drivers perform on different stints."
        )
    else:
        st.info("No stint information available for this team.")
else:
    st.info("No stint information available in the lap data.")

st.markdown("---")

# ---------------------------
# RESOURCES
# ---------------------------
st.subheader("Resources")
st.markdown(
    """
- Data powered by **FastF1** (Python library for working with Formula 1 timing and telemetry data).
- Visual design inspired by **storytelling with data** principles: simple charts, minimal colours, and clear labels.
- This dashboard is intended as a learning and exploration tool, not an official F1 analytics product.
"""
)
