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
import random

# ==========================================
# 🔐 SECURE KEY LOADING
# ==========================================
ELEVENLABS_KEY = os.getenv("ELEVEN_KEY")
OPENAI_KEY = os.getenv("OPENAI_KEY")

# ==========================================
# 🎭 VOICE TEAMS
# ==========================================
VOICE_PAIRS = {
    "Female": { 
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel
        "target": "EXAVITQu4vr4xnSDxMaL"   # Sarah
    },
    "Male": { 
        "source": "TxGEqnHWrfWFTfGW9XjX",  # Josh
        "target": "nPczCjz8PgMEmE1xrlxC"   # Brian
    },
    "Child": { 
        "source": "21m00Tcm4TlvDq8ikWAM", 
        "target": "SOYHLrjzK2X1ezoPC6cr"   # Harry
    },
    "Teacher": { 
        "source": "ErXwobaYiN019PkySvjV", 
        "target": "IKne3meq5aSn9XLyUdCD"   # Charlie
    },
    "Professional": { 
        "source": "N2lVS1w4Ejp13jTc3m5t", 
        "target": "FGY2WhTYpPnrIDTdsKH5"   # Laura
    }
}

# ==========================================
# 🎵 BACKGROUND MUSIC
# ==========================================
BGM_LINKS = {
    "None": None,
    "Relaxing (Piano)": "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3",
    "Focus (Ambient)": "https://cdn.pixabay.com/download/audio/2022/03/15/audio_c8c8a73467.mp3",
    "Happy (Guitar)": "https://cdn.pixabay.com/download/audio/2022/01/18/audio_d0a13f69d2.mp3",
    "Upbeat (Pop)": "https://cdn.pixabay.com/download/audio/2022/03/10/audio_55b2909f2e.mp3"
}

# ==========================================
# 😊 SETTINGS (CLEANED)
# ==========================================

# 1. GUIDE (English)
# Stability 0.90 ensures crisp "Want to" (No slurring)
GUIDE_SETTINGS = {"stability": 0.90, "style": 0.0, "similarity": 0.8}

# 2. TARGET (German/French etc.)
# We removed the ".." prefix so no "Uhh".
# Stability 0.50 is the safe zone: High enough to avoid "Uhh", Low enough for Emotion.
EMOTION_PRESETS = {
    "Calm":          {"stability": 0.50, "style": 0.40}, 
    "Friendly":      {"stability": 0.50, "style": 0.55},
    "Happy":         {"stability": 0.45, "style": 0.65}, 
    "Curious":       {"stability": 0.45, "style": 0.50},
    "Encouraging":   {"stability": 0.45, "style": 0.50},
    "Understanding": {"stability": 0.55, "style": 0.35},
    "Professional":  {"stability": 0.75, "style": 0.20} 
}

MOOD_POOLS = {
    "Calm / Relaxed": ["Calm", "Professional", "Understanding", "Friendly"],
    "Happy / Warm":   ["Friendly", "Happy", "Encouraging", "Curious"],
    "Mixed / Natural": ["Calm", "Friendly", "Curious", "Happy", "Understanding"]
}

# ==========================================
# ⚙️ CLIENT SETUP
# ==========================================
try:
    client_el = ElevenLabs(api_key=ELEVENLABS_KEY)
    client_ai = OpenAI(api_key=OPENAI_KEY)
except Exception as e:
    print(f"Startup Error: {e}")

# ==========================================
# 🧠 THE BRAIN (SAFEGUARDS INCLUDED)
# ==========================================
def smart_segment_sentence(english, target, target_lang_name):
    if not english or not target: return []
    
    # 1. GPT Segmentation
    prompt = f"""
    I have a sentence in English: "{english}" 
    and its translation in {target_lang_name}: "{target}".

    Break this into a teaching sequence JSON.
    CRITICAL: The 'tg' field MUST be in {target_lang_name}. Do NOT translate it back to English.

    Return ONLY valid JSON:
    {{
        "pairs": [
            {{"en": "english substring", "tg": "{target_lang_name} substring", "type": "word"}},
            {{"en": "english phrase", "tg": "{target_lang_name} phrase", "type": "phrase"}}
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
        segments = data.get('pairs', [])
        
        # 2. MALE VOICE FIX (The Safeguard)
        # If GPT lazily returns English in the 'tg' field, we catch it.
        for item in segments:
            if item['tg'].lower().strip() == item['en'].lower().strip():
                # GPT failed. Force the original German target.
                return [{"en": english, "tg": target}]
                
        return segments

    except Exception as e:
        print(f"GPT Error: {e}")
        return [{"en": english, "tg": target}]

# ==========================================
# 🎙️ AUDIO GENERATOR (CLEAN - NO FILLERS)
# ==========================================
def generate_audio_segment(text, voice_id, emotion_name="Calm", is_guide=False):
    if not text or len(text.strip()) == 0:
        return AudioSegment.silent(duration=100)

    # 1. APPLY SETTINGS
    if is_guide:
        # Guide: High Stability (Clean English)
        s_val = GUIDE_SETTINGS["stability"]
        st_val = GUIDE_SETTINGS["style"]
        sim_val = GUIDE_SETTINGS["similarity"]
    else:
        # Target: Balanced Emotion
        settings = EMOTION_PRESETS.get(emotion_name, EMOTION_PRESETS["Calm"])
        s_val = settings["stability"]
        st_val = settings["style"]
        sim_val = 0.75

    try:
        # 2. GENERATE
        # model="eleven_multilingual_v2" is critical. 
        # It natively understands "Ich" is German. No hacks needed.
        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=text, # CLEAN TEXT (No ".." prefix)
            model_id="eleven_multilingual_v2", 
            voice_settings=VoiceSettings(
                stability=s_val, 
                similarity_boost=sim_val, 
                style=st_val,
                use_speaker_boost=True
            )
        )
        audio_data = io.BytesIO(b"".join(audio_gen))
        seg = AudioSegment.from_file(audio_data, format="mp3")
        return seg

    except Exception as e:
        print(f"Gen Error ({text}): {e}")
        return AudioSegment.silent(duration=500) 

# ==========================================
# 🎶 BGM MIXER
# ==========================================
def add_background_music(voice_audio, bgm_name):
    url = BGM_LINKS.get(bgm_name)
    if not url: return voice_audio 

    try:
        response = requests.get(url)
        bgm_data = io.BytesIO(response.content)
        bgm_seg = AudioSegment.from_file(bgm_data, format="mp3")
        bgm_seg = bgm_seg - 22 
        
        voice_len = len(voice_audio)
        bgm_len = len(bgm_seg)
        loops = (voice_len // bgm_len) + 2
        bgm_looped = bgm_seg * loops
        bgm_final = bgm_looped[:voice_len + 1500] 
        bgm_final = bgm_final.fade_out(3000)
        
        return voice_audio.overlay(bgm_final)
    except Exception as e:
        return voice_audio

# ==========================================
# 🏗️ MAIN ENGINE
# ==========================================
def create_sonolingo_drill(file_path, target_lang_name, voice_pair_name, mood_type, bgm_type, access_password):
    
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD.")
    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing!")
    if file_path is None:
        raise gr.Error("Please upload a file.")
        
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
                lines = f.read().split('\n')
            for line in lines:
                if "|" in line:
                    parts = line.split("|")
                    sentences.append((parts[0].strip(), parts[1].strip()))
        except Exception as e:
            raise gr.Error(f"Error reading Text file: {e}")

    # Config
    clean_voice_name = str(voice_pair_name).strip()
    if clean_voice_name in VOICE_PAIRS:
        pair = VOICE_PAIRS[clean_voice_name]
    else:
        pair = VOICE_PAIRS["Female"]
        
    source_voice_id = pair["source"]
    target_voice_id = pair["target"]
    
    available_emotions = MOOD_POOLS.get(mood_type, MOOD_POOLS["Mixed / Natural"])
    
    final_audio = AudioSegment.empty()
    
    pause_long = AudioSegment.silent(duration=1800) 
    pause_short = AudioSegment.silent(duration=1100)
    pause_micro = AudioSegment.silent(duration=600)

    for english_sent, target_sent in sentences:
        
        # Pass target_lang_name to Segmentation to fix Male English Bug
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        for item in segments:
            en_text = item.get('en', '')
            tg_text = item.get('tg', '')
            if not en_text or not tg_text: continue

            # A. GUIDE (English)
            en_audio = generate_audio_segment(en_text, source_voice_id, is_guide=True)
            
            # B. TARGET (German)
            emo_1 = random.choice(available_emotions)
            tg_audio_1 = generate_audio_segment(tg_text, target_voice_id, emotion_name=emo_1)
            
            emo_2 = random.choice(available_emotions)
            tg_audio_2 = generate_audio_segment(tg_text, target_voice_id, emotion_name=emo_2)
            
            # Stitch
            final_audio += en_audio + pause_short + tg_audio_1 + pause_long
            final_audio += en_audio + pause_short + tg_audio_2 + pause_long
            
            # C. BURST
            b1 = generate_audio_segment(tg_text, target_voice_id, "Calm") 
            b2 = generate_audio_segment(f"{tg_text}?", target_voice_id, "Curious") 
            b3 = generate_audio_segment(f"{tg_text}!", target_voice_id, "Happy") 

            final_audio += b1 + pause_micro + b2 + pause_micro + b3
            final_audio += pause_long
            
            # YIELD for Stop Button
            yield final_audio

    if bgm_type != "None":
        final_audio = add_background_music(final_audio, bgm_type)

    out_name = f"SonoLingo_Final_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 UI
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo Final", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Final")
    
    with gr.Row():
        with gr.Column():
            password_input = gr.Textbox(label="🔑 Access Key", type="password", placeholder="Enter Password...")
            file_input = gr.File(label="Upload File", type="filepath")
            
            with gr.Row():
                lang_drop = gr.Dropdown(["German", "French", "Spanish", "Italian"], label="Target Language", value="German")
                voice_drop = gr.Dropdown(["Female", "Male", "Child", "Teacher", "Professional"], label="👥 Voice Team", value="Female")
            
            with gr.Row():
                mood_drop = gr.Dropdown(list(MOOD_POOLS.keys()), label="😊 Vibe", value="Mixed / Natural")
                bgm_drop = gr.Dropdown(list(BGM_LINKS.keys()), label="🎵 Background Music", value="Relaxing (Piano)")

            with gr.Row():
                # Start Button
                start_btn = gr.Button("Generate Drill 🚀", variant="primary")
                # Stop Button
                stop_btn = gr.Button("⛔ Stop Generation", variant="stop")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    # EVENT LOGIC
    generate_event = start_btn.click(
        create_sonolingo_drill, 
        inputs=[file_input, lang_drop, voice_drop, mood_drop, bgm_drop, password_input], 
        outputs=out
    )
    
    # STOP LOGIC
    stop_btn.click(fn=None, inputs=None, outputs=None, cancels=[generate_event])

app.launch()