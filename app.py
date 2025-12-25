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
# 🎭 VOICE TEAMS (Siri-Quality + Roleplay)
# ==========================================
# We use the highest fidelity voices available for that "Google Assistant" clarity
VOICE_PAIRS = {
    "Female (Standard)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (Clear Guide)
        "target": "EXAVITQu4vr4xnSDxMaL"   # Sarah (The "Siri" of ElevenLabs - Soft/Clear)
    },
    "Male (Standard)": {
        "source": "TxGEqnHWrfWFTfGW9XjX",  # Josh (Deep Guide)
        "target": "ErXwobaYiN019PkySvjV"   # Antoni (Crisp/Polite Target)
    },
    "Child (Young)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (Teacher)
        "target": "SOYHLrjzK2X1ezoPC6cr"   # Harry (Child)
    },
    "Teacher (Warm)": {
        "source": "ErXwobaYiN019PkySvjV",  # Antoni (Student asking)
        "target": "IKne3meq5aSn9XLyUdCD"   # Charlie (Professor answering)
    },
    "Professional (Business)": {
        "source": "N2lVS1w4Ejp13jTc3m5t",  # Callum (Narrator)
        "target": "TxGEqnHWrfWFTfGW9XjX"   # Josh (Authority)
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
# 😊 HUMAN EMOTION PRESETS (Slowed Down)
# ==========================================
# KEY FIX: All speeds are reduced (0.75 - 0.80) to meet the "25% Slower" requirement.
# Stability is balanced to ensure "Siri-like" clarity while keeping "Human" acting.

EMOTION_PRESETS = {
    "Calm":          {"stability": 0.85, "style": 0.10, "speed": 0.75}, # Very stable/slow
    "Friendly":      {"stability": 0.70, "style": 0.35, "speed": 0.75}, # Warm
    "Happy":         {"stability": 0.60, "style": 0.55, "speed": 0.78}, # Slightly brighter
    "Professional":  {"stability": 0.90, "style": 0.05, "speed": 0.75}, # Max clarity
    "Curious":       {"stability": 0.65, "style": 0.45, "speed": 0.78}, # Rising intonation
    "Encouraging":   {"stability": 0.65, "style": 0.45, "speed": 0.78}, # Soft/Pushing
    "Surprised":     {"stability": 0.50, "style": 0.70, "speed": 0.80}, # Higher variation
    "Understanding": {"stability": 0.80, "style": 0.20, "speed": 0.75}, # Soft/Nodding
    "Neutral":       {"stability": 0.85, "style": 0.00, "speed": 0.75}  # Default
}

# Guide is max stability for perfect clarity
GUIDE_SETTINGS = {"stability": 0.95, "style": 0.0, "speed": 0.75}

# Dropdown Vibe Groups (Restored "Serious" and "Energetic")
MOOD_POOLS = {
    "Calm / Relaxed": ["Calm", "Professional", "Understanding", "Friendly"],
    "Happy / Warm":   ["Friendly", "Happy", "Encouraging", "Curious"],
    "Energetic / Fun": ["Happy", "Surprised", "Curious", "Friendly"],
    "Serious / Focus": ["Professional", "Calm", "Understanding"],
    "Mixed / Natural": ["Calm", "Friendly", "Curious", "Happy", "Surprised", "Understanding"]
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
# 🧠 THE BRAIN
# ==========================================
def smart_segment_sentence(english, target, target_lang_name):
    if not english or not target: return []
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
        return [{"en": english, "tg": target}]

# ==========================================
# 🎙️ AUDIO GENERATOR (Human + Slow)
# ==========================================
def generate_audio_segment(text, voice_id, emotion_name="Calm", is_guide=False):
    if not text or len(text.strip()) == 0:
        return AudioSegment.silent(duration=100)

    # 1. Select Settings
    if is_guide:
        settings = GUIDE_SETTINGS
    else:
        settings = EMOTION_PRESETS.get(emotion_name, EMOTION_PRESETS["Calm"])

    try:
        # 2. Generate
        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=text,
            model_id="eleven_multilingual_v2",
            voice_settings=VoiceSettings(
                stability=settings["stability"], 
                similarity_boost=0.75, 
                style=settings["style"],
                use_speaker_boost=True
            )
        )
        audio_data = io.BytesIO(b"".join(audio_gen))
        seg = AudioSegment.from_file(audio_data, format="mp3")
        
        # 3. Apply Slow Speed (0.75x) without Pitch Distortion
        target_speed = settings.get("speed", 0.75)
        if target_speed != 1.0:
            new_rate = int(seg.frame_rate * target_speed)
            seg = seg._spawn(seg.raw_data, overrides={'frame_rate': new_rate})
            seg = seg.set_frame_rate(44100)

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
    
    # Security
    if not access_password:
        raise gr.Error("⚠️ Password missing! Please enter the Access Key.")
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
    pair = VOICE_PAIRS.get(voice_pair_name, VOICE_PAIRS["Female (Standard)"])
    source_voice_id = pair["source"]
    target_voice_id = pair["target"]
    
    available_emotions = MOOD_POOLS.get(mood_type, MOOD_POOLS["Mixed / Natural"])
    
    # Generate
    final_audio = AudioSegment.empty()
    
    # Pauses (Slightly extended for beginner clarity)
    pause_long = AudioSegment.silent(duration=1800) 
    pause_short = AudioSegment.silent(duration=1100)
    pause_micro = AudioSegment.silent(duration=600)

    for english_sent, target_sent in sentences:
        
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        for item in segments:
            en_text = item.get('en', '')
            tg_text = item.get('tg', '')
            if not en_text or not tg_text: continue

            # --- A. GUIDE ---
            en_audio = generate_audio_segment(en_text, source_voice_id, is_guide=True)
            
            # --- B. TARGET (Rep 1) ---
            # RESTORED: Now randomly selects an emotion (e.g., Happy, Calm) instead of just "Professional"
            # This brings back the human variation immediately.
            emo_1 = random.choice(available_emotions)
            tg_audio_1 = generate_audio_segment(tg_text, target_voice_id, emotion_name=emo_1)
            
            # --- C. TARGET (Rep 2) ---
            # Selects a DIFFERENT random emotion
            emo_2 = random.choice(available_emotions)
            tg_audio_2 = generate_audio_segment(tg_text, target_voice_id, emotion_name=emo_2)
            
            # Stitch
            final_audio += en_audio + pause_short + tg_audio_1 + pause_long
            final_audio += en_audio + pause_short + tg_audio_2 + pause_long
            
            # --- D. THE BURST (Slow/Clear but Modulated) ---
            b1 = generate_audio_segment(tg_text, target_voice_id, "Calm") 
            b2 = generate_audio_segment(f"{tg_text}?", target_voice_id, "Curious") 
            b3 = generate_audio_segment(f"{tg_text}!", target_voice_id, "Encouraging") 

            final_audio += b1 + pause_micro + b2 + pause_micro + b3
            
            final_audio += pause_long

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
                voice_drop = gr.Dropdown(list(VOICE_PAIRS.keys()), label="👥 Voice Team", value="Female (Standard)")
            
            with gr.Row():
                mood_drop = gr.Dropdown(list(MOOD_POOLS.keys()), label="😊 Vibe / Emotion", value="Mixed / Natural")
                bgm_drop = gr.Dropdown(list(BGM_LINKS.keys()), label="🎵 Background Music", value="Relaxing (Piano)")

            btn = gr.Button("Generate Drill 🚀", variant="primary")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_drop, mood_drop, bgm_drop, password_input], outputs=out)

app.launch()