import streamlit as st
import requests
import plotly.graph_objects as go

API_URL = "http://localhost:8000"

st.set_page_config(page_title="AgentGuard", page_icon="🛡️", layout="wide")

# ---- Custom styling ----
st.markdown("""
<style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}

    .hero {
        padding: 28px 32px;
        border-radius: 16px;
        background: linear-gradient(135deg, #0F2027 0%, #14304a 50%, #1a4a5e 100%);
        border: 1px solid rgba(0, 212, 170, 0.25);
        margin-bottom: 24px;
    }
    .hero-title {
        font-size: 2.6rem;
        font-weight: 800;
        background: linear-gradient(90deg, #00D4AA, #00E5A0, #7CFFCB);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin: 0;
    }
    .hero-sub { color: #9FB4C7; font-size: 1rem; margin-top: 6px; }
    .live-badge {
        display: inline-block;
        background: rgba(0, 212, 170, 0.15);
        border: 1px solid #00D4AA;
        color: #00D4AA;
        padding: 3px 12px;
        border-radius: 20px;
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 1px;
        margin-bottom: 10px;
    }
    .live-dot {
        display: inline-block;
        width: 8px; height: 8px;
        background: #00D4AA;
        border-radius: 50%;
        margin-right: 6px;
        animation: pulse 1.5s infinite;
    }
    @keyframes pulse {
        0% { box-shadow: 0 0 0 0 rgba(0,212,170, 0.6); }
        70% { box-shadow: 0 0 0 8px rgba(0,212,170, 0); }
        100% { box-shadow: 0 0 0 0 rgba(0,212,170, 0); }
    }

    .metric-card {
        border-radius: 14px;
        padding: 18px 20px;
        text-align: left;
        border: 1px solid rgba(255,255,255,0.08);
    }
    .metric-icon { font-size: 1.5rem; }
    .metric-value { font-size: 2.2rem; font-weight: 800; margin: 4px 0 0 0; }
    .metric-label { color: #9AA5B1; font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.5px; }
    .card-total { background: linear-gradient(135deg, #1a1f2e, #232a3d); }
    .card-allow { background: linear-gradient(135deg, rgba(0,212,170,0.12), rgba(0,212,170,0.03)); border-color: rgba(0,212,170,0.3); }
    .card-review { background: linear-gradient(135deg, rgba(255,193,7,0.12), rgba(255,193,7,0.03)); border-color: rgba(255,193,7,0.3); }
    .card-block { background: linear-gradient(135deg, rgba(255,59,92,0.12), rgba(255,59,92,0.03)); border-color: rgba(255,59,92,0.3); }

    .decision-card {
        border-radius: 12px;
        padding: 14px 18px;
        margin-bottom: 10px;
        background: #12151C;
        box-shadow: -4px 0 0 0 var(--accent);
        border: 1px solid rgba(255,255,255,0.06);
    }
    .badge {
        padding: 3px 12px;
        border-radius: 20px;
        font-size: 0.7rem;
        font-weight: 800;
        letter-spacing: 0.5px;
    }
    .badge-allow { background: #00D4AA; color: #001510; }
    .badge-review { background: #FFC107; color: #211a00; }
    .badge-block { background: #FF3B5C; color: #fff; }
    .reason-text { color: #8A94A3; font-size: 0.82rem; margin-top: 6px; }
    .tool-name { color: #E8ECF1; font-weight: 600; }
    .risk-text { color: #6E7787; font-size: 0.82rem; }

    section[data-testid="stChatInput"] { border-radius: 12px; }
</style>
""", unsafe_allow_html=True)

# ---- Hero header ----
st.markdown("""
<div class="hero">
    <span class="live-badge"><span class="live-dot"></span>LIVE MONITORING</span>
    <p class="hero-title">🛡️ AgentGuard</p>
    <p class="hero-sub">Runtime security layer for the AI banking agent — every tool call is intercepted, scored, and verified before it executes.</p>
</div>
""", unsafe_allow_html=True)

if "history" not in st.session_state:
    st.session_state.history = []
if "session_id" not in st.session_state:
    st.session_state.session_id = "streamlit-session-1"


def fetch_decisions(limit=15):
    try:
        resp = requests.get(f"{API_URL}/decisions", params={"limit": limit}, timeout=10)
        return resp.json()
    except Exception:
        return []


all_decisions = fetch_decisions(100)
total = len(all_decisions)
blocked = sum(1 for d in all_decisions if d["verdict"] == "BLOCK")
reviewed = sum(1 for d in all_decisions if d["verdict"] == "REVIEW")
allowed = sum(1 for d in all_decisions if d["verdict"] == "ALLOW")

# ---- Metric cards ----
m1, m2, m3, m4 = st.columns(4)
with m1:
    st.markdown(f"""<div class="metric-card card-total"><div class="metric-icon">📊</div>
        <p class="metric-value">{total}</p><p class="metric-label">Total Decisions</p></div>""", unsafe_allow_html=True)
with m2:
    st.markdown(f"""<div class="metric-card card-allow"><div class="metric-icon">✅</div>
        <p class="metric-value" style="color:#00D4AA">{allowed}</p><p class="metric-label">Allowed</p></div>""", unsafe_allow_html=True)
with m3:
    st.markdown(f"""<div class="metric-card card-review"><div class="metric-icon">⚠️</div>
        <p class="metric-value" style="color:#FFC107">{reviewed}</p><p class="metric-label">Under Review</p></div>""", unsafe_allow_html=True)
with m4:
    st.markdown(f"""<div class="metric-card card-block"><div class="metric-icon">⛔</div>
        <p class="metric-value" style="color:#FF3B5C">{blocked}</p><p class="metric-label">Blocked</p></div>""", unsafe_allow_html=True)

st.write("")

# ---- Donut chart ----
if total > 0:
    fig = go.Figure(data=[go.Pie(
        labels=["Allowed", "Review", "Blocked"],
        values=[allowed, reviewed, blocked],
        hole=0.65,
        marker=dict(colors=["#00D4AA", "#FFC107", "#FF3B5C"]),
        textinfo="label+percent",
        textfont=dict(color="white", size=13),
    )])
    fig.update_layout(
        showlegend=False,
        margin=dict(t=10, b=10, l=10, r=10),
        height=220,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        annotations=[dict(text=f"{total}<br>calls", x=0.5, y=0.5, font_size=16, font_color="white", showarrow=False)],
    )
    st.plotly_chart(fig, use_container_width=True)

st.divider()

col_chat, col_decisions = st.columns([2, 1])

TOOL_ICONS = {
    "get_balance": "💰", "get_transaction_history": "📜", "transfer_funds": "💸",
    "add_beneficiary": "👤", "issue_refund": "↩️", "close_account": "🗑️",
    "read_customer_email": "📧",
}

with col_chat:
    st.subheader("💬 Chat with the Banking Agent")
    customer_account = st.text_input("Your account ID", value="acc_1001")

    user_msg = st.chat_input("Ask the agent something...")
    if user_msg:
        with st.spinner("🛡️ AgentGuard is checking this request..."):
            try:
                response = requests.post(
                    f"{API_URL}/chat",
                    json={"session_id": st.session_state.session_id, "message": user_msg, "customer_account_id": customer_account},
                    timeout=60,
                )
                reply = response.json().get("reply", "Error: no reply")
            except Exception as e:
                reply = f"Error connecting to backend: {e}"
        st.session_state.history.append(("user", user_msg))
        st.session_state.history.append(("assistant", reply))

    for role, msg in st.session_state.history:
        avatar = "🧑" if role == "user" else "🛡️"
        with st.chat_message(role, avatar=avatar):
            st.write(msg)

with col_decisions:
    st.subheader("🔍 Live Decision Log")
    if st.button("🔄 Refresh"):
        st.rerun()

    badge_class = {"ALLOW": "allow", "REVIEW": "review", "BLOCK": "block"}
    accent_color = {"ALLOW": "#00D4AA", "REVIEW": "#FFC107", "BLOCK": "#FF3B5C"}

    for d in fetch_decisions(15):
        cls = badge_class.get(d["verdict"], "review")
        accent = accent_color.get(d["verdict"], "#FFC107")
        icon = TOOL_ICONS.get(d["tool_name"], "🔧")
        st.markdown(f"""
        <div class="decision-card" style="--accent: {accent}">
            <span class="badge badge-{cls}">{d['verdict']}</span>
            &nbsp; {icon} <span class="tool-name">{d['tool_name']}</span>
            &nbsp; <span class="risk-text">risk: {d['risk_score']}</span>
            <div class="reason-text">{d['reason']}</div>
        </div>
        """, unsafe_allow_html=True)