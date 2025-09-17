import streamlit as st
import os
import uuid
from pathlib import Path
import requests
import sqlite3
import yt_dlp
import re
import certifi
import ssl

# === CONFIG ===
GEMINI_API_KEY = st.secrets.get('GEMINI_API_KEY')  # set in Streamlit secrets or env var
WORKDIR = Path('data')
WORKDIR.mkdir(exist_ok=True)

# simple sqlite store
conn = sqlite3.connect('transcripts.db', check_same_thread=False)
conn.execute('''CREATE TABLE IF NOT EXISTS transcripts(id TEXT PRIMARY KEY, url TEXT, text TEXT)''')

WORKDIR = Path("data")
WORKDIR.mkdir(exist_ok=True)

def download_subs(youtube_url: str) -> Path:
    """Download English subtitles (auto or manual) using yt_dlp, Windows-safe SSL"""
    uid = str(uuid.uuid4())
    out_dir = WORKDIR / uid
    out_dir.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["en"],
        "subtitlesformat": "vtt",
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "nocheckcertificate": True,  # Windows SSL fix
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.extract_info(youtube_url, download=True)

    vtt_files = list(out_dir.glob("*.vtt")) + list(out_dir.glob("*.en*.vtt"))
    if not vtt_files:
        raise RuntimeError("No subtitles found for this video.")
    return vtt_files[0]

def parse_vtt(vtt_path: Path) -> str:
    """Convert VTT file into plain text transcript"""
    raw = vtt_path.read_text(encoding="utf-8")
    text = re.sub(r"\d+:\d+:\d+\.\d+ --> .*", "", raw)
    text = re.sub(r"WEBVTT.*", "", text)
    text = re.sub(r"\n+", "\n", text)
    return text.strip()


def call_gemini_refine(text: str, task: str = 'summarize') -> str:
    url = 'https://api.ai.google/v1/generateText'  # placeholder — update with correct endpoint
    headers = {'Authorization': f'Bearer {GEMINI_API_KEY}', 'Content-Type': 'application/json'}
    payload = {
        'prompt': f"Task: {task}\n\nText:\n" + text,
        'maxOutputTokens': 800
    }
    r = requests.post(url, json=payload, headers=headers)
    r.raise_for_status()
    return r.json().get('candidates', [{}])[0].get('output', '')

def generate_quiz_from_transcript(transcript: str, n_questions=5):
    prompt = f"You are a helpful quiz generator. Create {n_questions} multiple choice questions (4 options each) from the following transcript. Provide correct answer index and an explanation for each.\n\n{transcript}"
    ai_resp = call_gemini_refine(prompt, task='generate_quiz')
    return ai_resp

# === Streamlit UI ===
st.title('YouTube → Text + Quiz (Gemini)')
url = st.text_input('Paste YouTube URL')

text = ""
tid = None

if st.button('Extract Transcript') and url:
    try:
        with st.spinner('Downloading subtitles...'):
            sub_path = download_subs(url)
            text = parse_vtt(sub_path)
            tid = str(uuid.uuid4())
            conn.execute('INSERT INTO transcripts(id,url,text) VALUES (?,?,?)', (tid, url, text))
            conn.commit()
        st.success('Transcript extraction done')
    except Exception as e:
        st.error(f'Failed: {e}')

if text:
    st.text_area('Transcript', value=text, height=400)
    if tid:
        st.write('Transcript id:', tid)

if st.button('Generate Quiz'):
    row = conn.execute('SELECT id,text FROM transcripts ORDER BY ROWID DESC LIMIT 1').fetchone()
    if not row:
        st.error('No transcript available — extract a transcript first')
    else:
        tid, transcript = row
        with st.spinner('Generating quiz using Gemini...'):
            quiz = generate_quiz_from_transcript(transcript, n_questions=5)
        st.markdown('### Quiz')
        st.write(quiz)
