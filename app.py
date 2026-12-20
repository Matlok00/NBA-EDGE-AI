from __future__ import annotations

import datetime as dt
import os
import streamlit as st

from nba_edge_ai.db import (
    init_db, create_conversation, list_conversations, save_message,
    save_analysis_event, get_messages,
)
from nba_edge_ai.llm import chat, FULL_SLATE_COMMAND
from nba_edge_ai.slate import build_connector_data

st.set_page_config(
    page_title="NBA EDGE AI",
    page_icon="🏀",
    layout="wide",
    initial_sidebar_state="expanded",
)
init_db()


@st.cache_data(ttl=600, show_spinner=False)
def load_connector_data(date_iso: str, lines_text: str, refresh_token: int) -> str:
    return build_connector_data(dt.date.fromisoformat(date_iso), lines_text, force=bool(refresh_token))

# Clean, mobile-friendly dark interface.
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Manrope:wght@400;500;600;700;800&display=swap');
:root { color-scheme: dark; }
.stApp {
    background: radial-gradient(ellipse at 50% -18%, #26163d 0%, #100d18 42%, #0b0a10 78%);
    color: #f5f1fb;
    font-family: 'Manrope', sans-serif;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stToolbar"] { right: 1rem; }
.block-container { max-width: 920px; padding: 2rem 1.25rem 7rem; }
[data-testid="stSidebar"] {
    background: #100e17;
    border-right: 1px solid #282131;
}
[data-testid="stSidebar"] > div { padding-top: 1.4rem; }
.brand {
    display: flex; align-items: center; gap: 12px;
    padding: 8px 4px 22px; border-bottom: 1px solid #292333; margin-bottom: 18px;
}
.brand-ball {
    width: 42px; height: 42px; display: grid; place-items: center;
    border-radius: 13px; background: linear-gradient(145deg,#8b5cf6,#5b35a5);
    font-size: 22px; box-shadow: 0 7px 24px #6d42b544;
}
.brand-name { font-weight: 800; letter-spacing: .04em; font-size: 15px; }
.brand-sub { color: #958ba6; font: 10px 'DM Mono', monospace; letter-spacing: .13em; margin-top: 3px; }
.section-label {
    color: #81778f; font: 10px 'DM Mono', monospace; letter-spacing: .14em;
    text-transform: uppercase; margin: 18px 4px 9px;
}
.hero { text-align: center; padding: 22px 10px 24px; }
.hero-kicker { color: #b69af7; font: 11px 'DM Mono', monospace; letter-spacing: .2em; }
.hero h1 { font-size: clamp(30px,5vw,43px); font-weight: 800; letter-spacing: -.055em; margin: 10px 0 7px; }
.hero p { color: #a69caf; font-size: 14px; margin: 0; }
.hero-line {
    width: 54px; height: 3px; border-radius: 4px; margin: 20px auto 0;
    background: linear-gradient(90deg,#8b5cf6,#c4a8ff);
}
div[data-testid="stChatMessage"] {
    background: #15121d; border: 1px solid #2b2435;
    border-radius: 17px; padding: 15px 17px; margin-bottom: 13px;
}
div[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
    background: #211832; border-color: #3a2a51;
}
[data-testid="stChatInput"] {
    border: 1px solid #49365f !important; border-radius: 18px !important;
    background: #17131f !important; box-shadow: 0 10px 35px #0005;
}
[data-testid="stChatInput"] textarea { color: #f5f1fb !important; }
.stButton > button {
    border: 1px solid #342a42; border-radius: 12px; background: #17131f;
    color: #e8e0f3; transition: .15s ease; min-height: 42px;
}
.stButton > button:hover { border-color: #8b5cf6; color: white; background: #211832; }
.primary-action .stButton > button {
    background: linear-gradient(110deg,#7045bd,#583493); border: 0; color: white; font-weight: 700;
}
.status-note {
    border: 1px solid #342a42; background: #15121d; border-radius: 13px;
    padding: 12px 14px; color: #a99fb5; font-size: 12px; line-height: 1.55;
}
.status-dot { color: #d7ad62; }
footer { visibility: hidden; }
@media (max-width: 640px) {
    .block-container { padding: 1rem .75rem 6rem; }
    .hero { padding: 18px 4px 20px; }
    div[data-testid="stChatMessage"] { padding: 12px; }
}
</style>
""", unsafe_allow_html=True)

if "conversation_id" not in st.session_state:
    existing = list_conversations(1)
    st.session_state.conversation_id = existing[0]["id"] if existing else create_conversation()

# Sidebar: only conversation navigation and concise system status.
with st.sidebar:
    st.markdown("""
    <div class="brand">
      <div class="brand-ball">🏀</div>
      <div><div class="brand-name">NBA EDGE AI</div>
      <div class="brand-sub">PLAYER PROPS ANALYST</div></div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown('<div class="section-label">Workspace</div>', unsafe_allow_html=True)
    st.markdown('<div class="primary-action">', unsafe_allow_html=True)
    if st.button("＋  Nowa rozmowa", use_container_width=True):
        st.session_state.conversation_id = create_conversation()
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="primary-action">', unsafe_allow_html=True)
    if st.button("🏀  Pełna analiza kolejki", use_container_width=True):
        st.session_state.suggested_prompt = FULL_SLATE_COMMAND
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="section-label">Dane do analizy</div>', unsafe_allow_html=True)
    st.session_state.analysis_date = st.date_input("Data meczów (czas USA)", value=st.session_state.get("analysis_date", dt.date.today()))
    st.session_state.manual_lines = st.text_area(
        "Linie z Twojego bukmachera (opcjonalnie)", value=st.session_state.get("manual_lines", ""),
        placeholder="Nikola Jokic PTS 25.5\nLuka Doncic AST 8.5", height=110,
        help="Jedna linia na wiersz: Zawodnik RYNEK LINIA. Rynki: PTS, REB, AST, 3PM, PRA. "
             "Tylko te linie będą traktowane jako VERIFIED MARKET LINE.")
    if st.button("↻  Odśwież dane", use_container_width=True):
        st.session_state.refresh_token = st.session_state.get("refresh_token", 0) + 1
        load_connector_data.clear()
        st.rerun()

    st.markdown('<div class="section-label">Historia rozmów</div>', unsafe_allow_html=True)
    conversations = list_conversations()
    if not conversations:
        st.caption("Twoje rozmowy pojawią się tutaj.")
    for item in conversations:
        label = (item["title"] or f"Rozmowa {item['id']}").strip()
        if len(label) > 27:
            label = label[:27].rstrip() + "…"
        if st.button("▸  " + label, key=f"conv_{item['id']}",
                     use_container_width=True,
                     type="primary" if item["id"] == st.session_state.conversation_id else "secondary"):
            st.session_state.conversation_id = item["id"]
            st.rerun()

    st.markdown('<div class="section-label">Status systemu</div>', unsafe_allow_html=True)
    model_name = os.getenv("NBA_EDGE_OLLAMA_MODEL", "qwen2.5:7b")
    st.markdown(
        f'<div class="status-note"><span class="status-dot">●</span> Pamięć rozmów: aktywna<br>'
        f'AI: {model_name}<br>Dane: ESPN + nba_api (darmowe, nieoficjalne). Linie: tylko wpisane ręcznie. Rozliczanie: jeszcze brak.</div>',
        unsafe_allow_html=True,
    )

st.markdown("""
<div class="hero">
  <div class="hero-kicker">MATCHUP · MINUTES · OPPORTUNITY · EDGE</div>
  <h1>NBA EDGE AI</h1>
  <p>Analityk NBA Player Props. Konkretne argumenty, bez zgadywania danych.</p>
  <div class="hero-line"></div>
</div>
""", unsafe_allow_html=True)

messages = get_messages(st.session_state.conversation_id)
if not messages:
    st.markdown(
        "<div style='text-align:center;color:#8f859c;font-size:13px;padding:8px 0 18px'>"
        "Rozpocznij analizę. Możesz zapytać o zawodnika, matchup, całą kolejkę lub wcześniejsze wnioski.</div>",
        unsafe_allow_html=True,
    )
    prompt_examples = [
        "Przeanalizuj dzisiejszą kolejkę NBA",
        "Znajdź najlepsze matchupy pod asysty",
        "Sprawdź wpływ absencji na minuty i usage",
    ]
    cols = st.columns(3)
    for i, example in enumerate(prompt_examples):
        with cols[i]:
            if st.button(example, key=f"example_{i}", use_container_width=True):
                st.session_state.suggested_prompt = example
                st.rerun()

for message in messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

prompt = st.chat_input("Napisz, co analizujemy…")
if not prompt and st.session_state.get("suggested_prompt"):
    prompt = st.session_state.pop("suggested_prompt")

if prompt:
    save_message(st.session_state.conversation_id, "user", prompt)
    with st.chat_message("user"):
        st.markdown(prompt)

    current_messages = get_messages(st.session_state.conversation_id)
    with st.chat_message("assistant"):
        with st.spinner("Analizuję pytanie i przeszukuję pamięć…"):
            connector_data = load_connector_data(
                st.session_state.analysis_date.isoformat(),
                st.session_state.manual_lines,
                st.session_state.get("refresh_token", 0),
            )
            answer = chat(current_messages, connector_data=connector_data)
        st.markdown(answer)
    save_message(st.session_state.conversation_id, "assistant", answer)
    save_analysis_event(
        st.session_state.conversation_id,
        user_request=prompt,
        assistant_response=answer,
        event_type="chat_analysis",
        source_status="CONNECTORS_V1",
    )
    st.rerun()
