import gradio as gr
from elevenlabs import VoiceSettings, ElevenLabs
from pydub import AudioSegment
from openai import OpenAI
import pandas as pd
import json
import io
import os
import uuid
import requests

# ==========================================
# 🔐 SECURE KEY LOADING
# ==========================================
ELEVENLABS_KEY = os.getenv("ELEVEN_KEY")
OPENAI_KEY = os.getenv("OPENAI_KEY")

# ==========================================
# 🎭 VOICE TEAMS (The "Cast")
# ==========================================
# We define distinct pairings for maximum contrast and realism.

VOICE_PAIRS = {
    "Male (Standard)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (Female Guide) - Contrast makes it easier to hear
        "target": "ErXwobaYiN019PkySvjV"   # Antoni (Male Target)
    },
    "Female (Standard)": {
        "source": "nPczCjz8PgMEmE1xrlxC",  # Brian (Male Guide) - Contrast
        "target": "21m00Tcm4TlvDq8ikWAM"   # Rachel (Female Target)
    },
    "Child (Fun)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (The Teacher)
        "target": "SOYHLrjzK2X1ezoPC6cr"   # Harry (The Child Student)
    },
    "Teacher (Warm)": {
        "source": "ErXwobaYiN019PkySvjV",  # Antoni (The Student asking)
        "target": "IKne3meq5aSn9XLyUdCD"   # Charlie (The Professor answering)
    },
    "Professional (Deep)": {
        "source": "N2lVS1w4Ejp13jTc3m5t",  # Callum (Serious Narrator)
        "target": "TxGEqnHWrfWFTfGW9XjX"   # Josh (Deep Authority Voice)
    }
}

# ==========================================
# 🎵 BACKGROUND MUSIC LIBRARY
# ==========================================
BGM_LINKS = {
    "None": None,
    "Relaxing (Piano)": "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3",
    "Focus (Ambient)": "https://cdn.pixabay.com/download/audio/2022/03/15/audio_c8c8a73467.mp3",
    "Melody (Guitar)": "https://cdn.pixabay.com/download/audio/2022/01/18/audio_d0a13f69d2.mp3",
    "Upbeat (EDM)": "https://cdn.pixabay.com/download/audio/2022/03/10/audio_55b2909f2e.mp3"
}

# ==========================================
# 😊 MOOD & SPEED SETTINGS
# ==========================================
# Guide Voice (English) always stays clear (Relaxing settings)
GUIDE_SETTINGS = {"stability": 0.95, "style": 0.0, "speed": 0.95}

MOOD_MAP = {
    "Calm":      {"stability": 0.90, "style": 0.0, "speed": 0.90}, 
    "Relaxing":  {"stability": 0.95, "style": 0.0, "speed": 0.85}, 
    "Happy":     {"stability": 0.40, "style": 0.6, "speed": 1.00}, 
    "Fun":       {"stability": 0.35, "style": 0.8, "speed": 1.05}, 
    "Energetic": {"stability": 0.50, "style": 0.5, "speed": 1.15} 
}

# ==========================================
# ⚙️ SETUP
# ==========================================
try:
    client_el = ElevenLabs(api_key=ELEVENLABS_KEY)
    client_ai = OpenAI(api_key=OPENAI_KEY)
except Exception as e:
    print(f"Startup Error: Keys missing? {e}")

# ==========================================
# 🧠 THE BRAIN
# ==========================================
def smart_segment_sentence(english, target, target_lang_name):
    prompt = f"""
    Act as a linguistic drill instructor. I have a sentence in English: "{english}" 
    and its translation in {target_lang_name}: "{target}".

    Break this into a teaching sequence JSON with TWO parts:
    1. Key Word Pairs (Subject, Verb, Object).
    2. Phrase Pairs.
    
    Return ONLY valid JSON in this format:
    {{
        "pairs": [
            {{"en": "word/phrase", "tg": "translation", "type": "word"}},
            {{"en": "phrase", "tg": "translation", "type": "phrase"}}
        ]
    }}
    """
    try:
        response = client_ai.chat.completions.create(
            model="gpt-4o-mini", 
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"}
        )
        data = json.loads(response.choices[0].message.content)
        return data.get('pairs', [])
    except Exception as e:
        print(f"OpenAI Error: {e}")
        return []

# ==========================================
# 🎙️ AUDIO GENERATOR
# ==========================================
def generate_audio_segment(text, voice_id, mood_settings, is_burst=False):
    try:
        stability = mood_settings["stability"]
        style = mood_settings["style"]
        speed = mood_settings["speed"]

        if is_burst:
            speed = max(speed, 1.15) 
            stability = max(stability - 0.2, 0.3)

        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=text,
            model_id="eleven_multilingual_v2",
            voice_settings=VoiceSettings(stability=stability, similarity_boost=0.75, style=style)
        )
        audio_data = io.BytesIO(b"".join(audio_gen))
        seg = AudioSegment.from_file(audio_data, format="mp3")
        
        # Apply Speed
        if speed != 1.0:
            new_rate = int(seg.frame_rate * speed)
            seg = seg._spawn(seg.raw_data, overrides={'frame_rate': new_rate})
            seg = seg.set_frame_rate(44100) 
            
        return seg
    except Exception as e:
        print(f"Voice Gen Error: {e}")
        return AudioSegment.silent(duration=500) 

# ==========================================
# 🎶 MUSIC MIXER
# ==========================================
def add_background_music(voice_audio, bgm_name):
    url = BGM_LINKS.get(bgm_name)
    if not url: return voice_audio 

    try:
        print(f"Downloading BGM: {bgm_name}...")
        response = requests.get(url)
        bgm_data = io.BytesIO(response.content)
        bgm_seg = AudioSegment.from_file(bgm_data, format="mp3")
        
        # Lower BGM volume (-18dB)
        bgm_seg = bgm_seg - 18 
        
        # Loop to match voice length
        voice_len = len(voice_audio)
        bgm_len = len(bgm_seg)
        loops = (voice_len // bgm_len) + 2
        bgm_looped = bgm_seg * loops
        
        # Trim & Fade
        bgm_final = bgm_looped[:voice_len + 1500] 
        bgm_final = bgm_final.fade_out(2500)
        
        # Mix
        mixed = voice_audio.overlay(bgm_final)
        return mixed
    except Exception as e:
        print(f"BGM Error: {e}")
        return voice_audio

# ==========================================
# 🏗️ BUILDER LOGIC
# ==========================================
def create_sonolingo_drill(file_path, target_lang_name, voice_pair_name, mood_type, bgm_type, access_password):
    
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD.")
    
    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing!")

    if file_path is None:
        raise gr.Error("Please upload a file.")
        
    # --- 1. READ FILE ---
    sentences = [] 
    if file_path.endswith(".xlsx"):
        try:
            df = pd.read_excel(file_path, header=None)
            for index, row in df.iterrows():
                if pd.notna(row[0]) and pd.notna(row[1]):
                    sentences.append((str(row[0]).strip(), str(row[1]).strip()))
        except Exception as e:
            raise gr.Error(f"Error reading Excel: {e}")
    else: 
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            lines = content.split('\n')
            for line in lines:
                if "|" in line:
                    parts = line.split("|")
                    sentences.append((parts[0].strip(), parts[1].strip()))
        except Exception as e:
            raise gr.Error(f"Error reading Text file: {e}")

    # --- 2. SETUP TEAMS ---
    # Get the pair IDs
    pair = VOICE_PAIRS.get(voice_pair_name, VOICE_PAIRS["Male (Standard)"])
    source_voice_id = pair["source"]
    target_voice_id = pair["target"]
    
    selected_mood = MOOD_MAP.get(mood_type, MOOD_MAP["Calm"])
    
    # --- 3. GENERATE ---
    final_audio = AudioSegment.empty()
    
    pause_long = AudioSegment.silent(duration=1500) 
    pause_short = AudioSegment.silent(duration=800)
    pause_micro = AudioSegment.silent(duration=200)

    for english_sent, target_sent in sentences:
        
        # AI Segment
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        for item in segments:
            en_text = item['en']
            tg_text = item['tg']
            
            # --- SOURCE (English) ---
            # Always uses Guide Settings (Clear/Neutral)
            en_audio = generate_audio_segment(en_text, source_voice_id, GUIDE_SETTINGS)
            
            # --- TARGET (German) ---
            # Uses Mood Settings (Happy/Calm/etc)
            tg_audio = generate_audio_segment(tg_text, target_voice_id, selected_mood)
            
            # --- PATTERN STITCHING ---
            
            # Rep 1 (English ... Target)
            final_audio += en_audio + pause_short + tg_audio + pause_long
            
            # Rep 2 (English ... Target)
            final_audio += en_audio + pause_short + tg_audio + pause_long
            
            # Burst (Target ... Target? ... Target!)
            burst_1 = generate_audio_segment(tg_text, target_voice_id, selected_mood, is_burst=True)
            burst_2 = generate_audio_segment(f"{tg_text}?", target_voice_id, selected_mood, is_burst=True)
            burst_3 = generate_audio_segment(f"{tg_text}!", target_voice_id, selected_mood, is_burst=True)

            final_audio += burst_1 + pause_micro + burst_2 + pause_micro + burst_3
            
            final_audio += pause_long

    # --- 4. MIX BGM ---
    if bgm_type != "None":
        final_audio = add_background_music(final_audio, bgm_type)

    out_name = f"SonoLingo_Roleplay_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 UI
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo Ultimate", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Roleplay Edition")
    
    with gr.Row():
        with gr.Column():
            password_input = gr.Textbox(label="🔑 Access Key", type="password")
            
            file_input = gr.File(label="Upload File (.xlsx / .txt)", type="filepath")
            
            with gr.Row():
                lang_drop = gr.Dropdown(["German", "French", "Spanish", "Italian"], label="Target Language", value="German")
                voice_drop = gr.Dropdown(list(VOICE_PAIRS.keys()), label="👥 Voice Team", value="Male (Standard)")
            
            with gr.Row():
                mood_drop = gr.Dropdown(list(MOOD_MAP.keys()), label="😊 Mood", value="Calm")
                bgm_drop = gr.Dropdown(list(BGM_LINKS.keys()), label="🎵 Background Music", value="Relaxing (Piano)")

            btn = gr.Button("Generate Roleplay Drill 🚀", variant="primary")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_drop, mood_drop, bgm_drop, password_input], outputs=out)

app.launch()