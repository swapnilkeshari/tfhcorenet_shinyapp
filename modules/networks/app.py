from pathlib import Path
import pandas as pd
import numpy as np
import networkx as nx
import plotly.graph_objects as go

from shiny import App, Inputs, Outputs, Session, reactive, render, ui, module
from shinywidgets import output_widget, render_plotly

# =========================
# Configuration
# =========================
app_dir = Path(__file__).parent
NODES_PATH = app_dir / "data/full_corenet_labels.csv"
EDGES_PATH = app_dir / "data/full_corenet_with_edges_and_labels.csv"

NODE_LABEL_COLORS = {
    "PPI": "#1f77b4",
    "GRN": "#ff7f0e",
    "DI": "#2ca02c",
    "PPI & GRN": "#d62728",
}

# =========================
# Graph utilities
# =========================
def load_network_data(nodes_path, edges_path):
    nodes_df = pd.read_csv(nodes_path)
    edges_df = pd.read_csv(edges_path)
    return nodes_df, edges_df

def build_multigraph(edges_df):
    G = nx.from_pandas_edgelist(
        edges_df,
        source="Prot_1",
        target="Prot_2",
        edge_attr=["Edge_label"],
        create_using=nx.MultiGraph(),
    )
    labels1 = edges_df[["Prot_1", "Prot_1_Label"]].drop_duplicates().set_index("Prot_1")["Prot_1_Label"].to_dict()
    labels2 = edges_df[["Prot_2", "Prot_2_Label"]].drop_duplicates().set_index("Prot_2")["Prot_2_Label"].to_dict()
    nx.set_node_attributes(G, {**labels1, **labels2}, name="label")
    return G

def filter_graph_by_node_labels(G, allowed_labels):
    keep = [n for n, d in G.nodes(data=True) if d.get("label") in set(allowed_labels)]
    return G.subgraph(keep).copy()

def compute_layout(G, seed=42, k=None):
    if G.number_of_nodes() == 0:
        return {}
    # Use lower iterations for speed, fixed seed for reproducibility
    pos = nx.spring_layout(G, k=k, iterations=5, seed=seed)
    return pos

def extract_subnetwork(G, node, degree):
    if node not in G:
        return nx.Graph()
    nodes = set([node])
    current_level = set([node])
    for _ in range(degree):
        next_level = set()
        for n in current_level:
            next_level.update(G.neighbors(n))
        current_level = next_level - nodes
        nodes.update(current_level)
    return G.subgraph(nodes).copy()

def make_plot(G, pos):
    edge_x, edge_y = [], []
    for u, v in G.edges():
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        edge_x += [x0, x1, None]
        edge_y += [y0, y1, None]
    edge_trace = go.Scatter(
        x=edge_x, y=edge_y,
        mode="lines",
        line=dict(width=1.2, color="rgba(120,120,120,0.35)"),
        hoverinfo="none"
    )

    node_x, node_y, sizes, colors, hover, texts = [], [], [], [], [], []
    deg = dict(G.degree())
    labels = nx.get_node_attributes(G, "label")

    for n in G.nodes():
        x, y = pos[n]
        node_x.append(x)
        node_y.append(y)
        sizes.append(18)
        lbl = labels.get(n, "Other")
        hover.append(f"{n}<br>label: {lbl}<br>deg: {deg.get(n,0)}")
        texts.append(n)
        colors.append(NODE_LABEL_COLORS.get(lbl, "#888888"))

    node_trace = go.Scatter(
        x=node_x, y=node_y,
        mode="markers+text",
        text=texts,
        textposition="top center",
        textfont=dict(size=14),
        texttemplate="%{text}",
        hoverinfo="text",
        textfont_color="#000",
        marker=dict(size=sizes, color=colors, line=dict(width=1, color="#222")),
    )

    # Build legend as separate traces
    edge_trace.showlegend = False
    node_trace.showlegend = False
    legend_traces = []
    for label, color in NODE_LABEL_COLORS.items():
        legend_traces.append(
            go.Scatter(
                x=[None], y=[None],
                mode="markers",
                marker=dict(size=12, color=color),
                name=label,
                showlegend=True
            )
        )

    fig = go.Figure(data=[edge_trace, node_trace]+legend_traces)
    fig.update_layout(
        showlegend=True,
        legend=dict(title="Legend"),
        hovermode="closest",
        margin=dict(b=20,l=5,r=5,t=40),
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        height=750,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)"
    )
    return fig

# =========================
# Load data once for dropdowns
# =========================
nodes_df, edges_df = load_network_data(NODES_PATH, EDGES_PATH)
ALL_GENES = sorted(nodes_df['Prot'].unique())

# =========================
# UI
# =========================
@module.ui
def networks_ui():
    return ui.page_sidebar(
        ui.sidebar(
            ui.h4("Networks by node label", style="color:#003594"),
            ui.input_checkbox_group("labels_mask", "Select node labels:",
                                choices=list(NODE_LABEL_COLORS.keys()),
                                selected=None),
        ui.input_action_button("run_mask", "Build Filtered Network", class_="btn-primary"),
        ui.p("Filter the full network by selecting node labels and clicking 'Build Filtered Network'."),
        ui.hr(),
        width=300
    ),
    ui.card(output_widget("network_mask_plot"), full_screen=True),
    fillable=True,
)

# =========================
# Server
# =========================
@module.server
def networks_server(input, output, session):

    # --- Mask by node labels ---
    # Precompute full graph layout once for speed
    full_graph = build_multigraph(edges_df)
    full_layout = compute_layout(full_graph, k=1.0)

    @reactive.calc
    @reactive.event(input.run_mask)
    def graph_masked():
        labels = input.labels_mask()
        G = filter_graph_by_node_labels(full_graph, labels)
        # Keep positions for filtered nodes
        pos = {n: full_layout[n] for n in G.nodes()}
        return G, pos

    @output
    @render_plotly
    def network_mask_plot():
        G, pos = graph_masked()
        return make_plot(G, pos)
