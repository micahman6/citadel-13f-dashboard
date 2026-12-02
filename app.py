from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard_data import (
    asset_type_mix,
    filter_positions,
    load_positions,
    position_change_counts,
    position_price_share_changes,
    summarize_positions,
    top_issuer_values,
    value_bridge,
)


DATA_PATH = Path(__file__).with_name("citadel_13f_cleaned.csv")


@st.cache_data
def get_positions(path: str):
    return load_positions(path)


def select_issuer_from_chart() -> None:
    selection = st.session_state.get("holdings_chart")
    points = selection.get("selection", {}).get("points", []) if selection else []
    if points:
        custom_data = points[-1].get("customdata")
        issuer = custom_data[0] if isinstance(custom_data, (list, tuple)) else custom_data
        if isinstance(issuer, str):
            st.session_state["issuer_filter"] = issuer


def clear_issuer_filter() -> None:
    st.session_state["issuer_filter"] = "All"


def format_total_value(value: float) -> str:
    if abs(value) >= 1_000_000_000_000:
        return f"${value / 1_000_000_000_000:,.2f}T"
    if abs(value) >= 1_000_000_000:
        return f"${value / 1_000_000_000:,.1f}B"
    if abs(value) >= 1_000_000:
        return f"${value / 1_000_000:,.1f}M"
    return f"${value:,.0f}"


st.set_page_config(page_title="Citadel 13F Dashboard", layout="wide")
st.title("Citadel 13F Holdings")

if not DATA_PATH.is_file():
    st.error(f"Could not find the cleaned dataset: {DATA_PATH}")
    st.stop()

positions = get_positions(str(DATA_PATH))

if "issuer_filter" not in st.session_state:
    st.session_state["issuer_filter"] = "All"

with st.sidebar:
    st.header("Filters")
    selected_quarter = st.selectbox("Quarter", ["Q1", "Q2"], index=1)
    st.caption(
        "Q1: March 31, 2026  |  Q2: June 30, 2026"
    )
    if st.session_state["issuer_filter"] != "All":
        st.caption(f"Issuer: {st.session_state['issuer_filter']}")
        st.button("Clear issuer filter", on_click=clear_issuer_filter)

asset_type = st.selectbox(
    "Asset type",
    ["All", "Direct", "Call", "Put"],
    key="asset_type_filter",
)

filtered = filter_positions(
    positions,
    asset_type,
    st.session_state["issuer_filter"],
)
summary = summarize_positions(filtered, selected_quarter)
total_value, position_count, issuer_count = st.columns(3)
total_value.metric(
    "Total value",
    format_total_value(summary["total_value"]),
    help=f"Exact amount: ${summary['total_value']:,.0f} USD",
)
position_count.metric("Number of positions", f"{summary['position_count']:,}")
issuer_count.metric("Number of issuers", f"{summary['issuer_count']:,}")

left, right = st.columns([1.7, 1])
with left:
    st.subheader("Top 10 holdings by issuer")
    st.caption(
        "Ranked by Q2 value; bars show both quarters. "
        "The quarter filter applies to the summary and asset type mix."
    )
    log_value_scale = st.checkbox("Use logarithmic value scale", value=False, key="top_holdings_log_scale")  # AI GENERATED (Copilot)
    chart_data = top_issuer_values(filtered)
    if chart_data.empty:
        st.info("No holdings match the selected filters.")
    else:
        chart_data["pct_change"] = (chart_data["Q2_value_usd"] - chart_data["Q1_value_usd"]) / chart_data["Q1_value_usd"] # Human Improvement  
        chart_long = chart_data.melt(
            id_vars="issuer",
            value_vars=["Q1_value_usd", "Q2_value_usd"],
            var_name="quarter",
            value_name="value_usd",
        )
        chart_long["quarter"] = chart_long["quarter"].str.replace(
            "_value_usd", "", regex=False
        )
        chart = px.bar(
            chart_long,
            x="issuer",
            y="value_usd",
            color="quarter",
            barmode="group",
            custom_data=["issuer"],
            labels={"issuer": "Issuer", "value_usd": "Value (USD)", "quarter": "Quarter"},
        )
        chart.update_layout(
            xaxis_title=None,
            yaxis_title="Value (USD)",
            yaxis_type="log" if log_value_scale else "linear",  # AI GENERATED (Copilot)
            legend_title="Quarter",
            clickmode="event+select",
            margin=dict(l=10, r=10, t=10, b=100),
        )
        chart.update_xaxes(tickangle=-35)
        chart.update_traces(
            hovertemplate="%{x}<br>%{fullData.name}: $%{y:,.0f}<extra></extra>"
        )
        chart.update_traces(selector=dict(name="Q2"), text=[str(round(pct*100)) + "%" for pct in chart_data["pct_change"]], textposition="outside", textfont_size=9, constraintext="none") # Human Improvement  
        st.plotly_chart(
            chart,
            width="stretch",
            key="holdings_chart",
            on_select=select_issuer_from_chart,
            selection_mode="points",
        )

with right:
    st.subheader(f"{selected_quarter} asset type mix")
    show_value_labels = st.checkbox("Show abbreviated USD values on slices", value=False, key="asset_mix_show_values")  # AI GENERATED (Copilot)
    mix_data = asset_type_mix(
        positions,
        selected_quarter,
        st.session_state["issuer_filter"],
    )
    if mix_data["value_usd"].sum() == 0:
        st.info("No holdings match the selected filters.")
    else:
        donut = px.pie(
            mix_data,
            names="put_call",
            values="value_usd",
            hole=0.55,
            category_orders={"put_call": ["Direct", "Call", "Put"]},
        )
        donut.update_traces(
            text=[format_total_value(float(value)) for value in mix_data["value_usd"]],  # AI GENERATED (Copilot)
            textposition="inside",
            textinfo="percent",
            texttemplate=("%{percent}<br>%{text}" if show_value_labels else "%{percent}"),  # AI GENERATED (Copilot)
            hovertemplate="%{label}<br>$%{value:,.0f}<br>%{percent}<extra></extra>",
        )
        pull_list = []  # Human Improvement
        for name in donut.data[0].labels:  # Human Improvement
            if name == asset_type:  # Human Improvement
                pull_list.append(0.15)  # Human Improvement
            else:  # Human Improvement
                pull_list.append(0)  # Human Improvement
        donut.update_traces(pull=pull_list)  # Human Improvement
        donut.update_layout(
            showlegend=True,
            legend_title="Asset type",
            margin=dict(l=10, r=10, t=10, b=10),
        )
        st.plotly_chart(donut, width="stretch")

st.subheader("Position changes")
change_counts = position_change_counts(filtered)
column_totals = change_counts.sum(axis=0)  # Human Improvement
action_options = change_counts.index.tolist()  # Human Improvement
picked_actions = st.multiselect("Show actions", action_options, default=action_options)  # Human Improvement
change_counts = change_counts[change_counts.index.isin(picked_actions)]  # Human Improvement
change_display_mode = st.radio("Heatmap values", ["Count", "% within asset type"], horizontal=True, key="position_change_display")  # AI GENERATED (Copilot)
if change_display_mode == "Count":  # AI GENERATED (Copilot)
    heatmap_values = change_counts.to_numpy()  # AI GENERATED (Copilot)
    heatmap_text = change_counts.astype(str).to_numpy()  # AI GENERATED (Copilot)
    heatmap_colorbar_title = "Count"  # AI GENERATED (Copilot)
    heatmap_hovertemplate = "%{y}<br>%{x}<br>Count: %{z}<extra></extra>"  # AI GENERATED (Copilot)
else:  # AI GENERATED (Copilot)
    action_percentages = change_counts.astype(float) / column_totals.replace(0, 1) * 100 # AI GENERATED (Copilot) then Human Improvement
    heatmap_values = action_percentages.to_numpy()  # AI GENERATED (Copilot)
    heatmap_text = action_percentages.round(1).astype(str).add("%").to_numpy()  # AI GENERATED (Copilot)
    heatmap_colorbar_title = "Percent"  # AI GENERATED (Copilot)
    heatmap_hovertemplate = "%{y}<br>%{x}<br>%{z:.1f}%<extra></extra>"  # AI GENERATED (Copilot)
heatmap = go.Figure(
    data=go.Heatmap(
        z=heatmap_values,  # AI GENERATED (Copilot)
        x=change_counts.columns.tolist(),
        y=change_counts.index.tolist(),
        colorscale="Blues",
        text=heatmap_text,  # AI GENERATED (Copilot)
        texttemplate="%{text}",
        colorbar={"title": heatmap_colorbar_title},  # AI GENERATED (Copilot)
        hovertemplate=heatmap_hovertemplate,  # AI GENERATED (Copilot)
    )
)
heatmap.update_layout(
    xaxis_title="put_call",
    yaxis_title="Action",
    margin=dict(l=10, r=10, t=10, b=10),
)
st.plotly_chart(heatmap, width="stretch")

st.subheader("Price move vs position change")
scatter_data = position_price_share_changes(filtered)
price_range = st.slider("Price change range (%)", -100, 500, (-100, 200))  # Human Improvement
share_range = st.slider("Share change range (%)", -100, 1000, (-100, 300))  # Human Improvement
scatter_data = scatter_data.loc[scatter_data["price_change_pct"].between(price_range[0], price_range[1]) & scatter_data["share_change_pct"].between(share_range[0], share_range[1])]  # Human Improvement
if scatter_data.empty:
    st.info("No positions are held in both quarters for the selected filters.")
else:
    scatter = px.scatter(
        scatter_data,
        x="price_change_pct",
        y="share_change_pct",
        size="Q2_value_usd",
        hover_name="issuer",
        hover_data=["cusip", "put_call", "Q2_value_usd"],
        labels={
            "price_change_pct": "Price change (%)",
            "share_change_pct": "Share change (%)",
            "Q2_value_usd": "Q2 value (USD)",
        },
    )
    scatter.update_layout(
        margin=dict(l=10, r=10, t=10, b=10),
    )
    scatter.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.7)  # AI GENERATED (Copilot)
    scatter.add_vline(x=0, line_dash="dash", line_color="gray", opacity=0.7)  # AI GENERATED (Copilot)
    st.plotly_chart(scatter, width="stretch")

st.subheader("Q1 to Q2 value bridge")
bridge = value_bridge(filtered)
bridge_labels = list(bridge)
bridge_values = [bridge[label] for label in bridge_labels]
bridge_display_options = ["USD", "% of Q1 total"] if bridge["Q1 total"] > 0 else ["USD"]  # AI GENERATED (Copilot)
bridge_display = st.radio("Bridge values", bridge_display_options, horizontal=True, key="bridge_value_display")  # AI GENERATED (Copilot)
bridge_is_percent = bridge_display == "% of Q1 total"  # AI GENERATED (Copilot)
bridge_scale = 100 / bridge["Q1 total"] if bridge_is_percent else 1  # AI GENERATED (Copilot)
bridge_plot_values = [value * bridge_scale for value in bridge_values]  # AI GENERATED (Copilot)
bridge_text = [f"{value:,.1f}%" for value in bridge_plot_values] if bridge_is_percent else [f"${value:,.0f}" for value in bridge_values]  # AI GENERATED (Copilot)
if not bridge_is_percent:  # Human Improvement
    bridge_text = []  # Human Improvement
    for value in bridge_values:  # Human Improvement
        bridge_text.append(format_total_value(value))  # Human Improvement
bridge_hovertemplate = "%{x}<br>%{y:,.1f}%<extra></extra>" if bridge_is_percent else "%{x}<br>$%{y:,.0f}<extra></extra>"  # AI GENERATED (Copilot)
waterfall = go.Figure(
    go.Waterfall(
        x=bridge_labels,
        y=bridge_plot_values[:-1] + [0],  # AI GENERATED (Copilot)
        measure=["absolute", "relative", "relative", "relative", "relative", "relative", "total"],
        text=bridge_text,  # AI GENERATED (Copilot)
        textposition="outside",
        connector={"line": {"color": "gray"}},
        hovertemplate=bridge_hovertemplate,  # AI GENERATED (Copilot)
    )
)
waterfall.update_layout(
    yaxis_title="Percent of Q1 total" if bridge_is_percent else "Value (USD)",  # AI GENERATED (Copilot)
    margin=dict(l=10, r=10, t=10, b=10),
)
st.plotly_chart(waterfall, width="stretch")