import gradio as gr
from elevenlabs import VoiceSettings, ElevenLabs
from pydub import AudioSegment
from openai import OpenAI
import pandas as pd
import json
import io
import os
import uuid
import requests  # Needed to download BGM

# ==========================================
# 🔐 SECURE KEY LOADING
# ==========================================
ELEVENLABS_KEY = os.getenv("ELEVEN_KEY")
OPENAI_KEY = os.getenv("OPENAI_KEY")

# ==========================================
# 🎵 BGM LIBRARY (Royalty Free Links)
# ==========================================
# These are direct MP3 links. You can replace them with your own hosted URLs later.
BGM_LINKS = {
    "None": None,
    "Relaxing": "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3", # Soft Piano
    "Focus": "https://cdn.pixabay.com/download/audio/2022/03/15/audio_c8c8a73467.mp3",    # Binaural/Ambient
    "Melody": "https://cdn.pixabay.com/download/audio/2022/01/18/audio_d0a13f69d2.mp3",   # Guitar/Acoustic
    "EDM": "https://cdn.pixabay.com/download/audio/2022/03/10/audio_55b2909f2e.mp3"       # Upbeat
}

# ==========================================
# 🎭 VOICE & MOOD CONFIGURATION
# ==========================================
VOICE_MAP = {
    "Male (Standard)": "ErXwobaYiN019PkySvjV",   # Antoni
    "Female (Standard)": "21m00Tcm4TlvDq8ikWAM", # Rachel
    "Child (Young)": "SOYHLrjzK2X1ezoPC6cr",     # Harry
    "Teacher (Warm)": "IKne3meq5aSn9XLyUdCD",    # Charlie
    "Professional (Deep)": "TxGEqnHWrfWFTfGW9XjX" # Josh
}

MOOD_MAP = {
    "Calm":      {"stability": 0.90, "style": 0.0, "speed": 0.90}, 
    "Relaxing":  {"stability": 0.95, "style": 0.0, "speed": 0.85}, 
    "Happy":     {"stability": 0.40, "style": 0.6, "speed": 1.00}, 
    "Fun":       {"stability": 0.30, "style": 0.8, "speed": 1.05}, 
    "Energetic": {"stability": 0.50, "style": 0.5, "speed": 1.15} 
}

# ==========================================
# ⚙️ CLIENT SETUP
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
        
        if speed != 1.0:
            new_rate = int(seg.frame_rate * speed)
            seg = seg._spawn(seg.raw_data, overrides={'frame_rate': new_rate})
            seg = seg.set_frame_rate(44100) 
            
        return seg
    except Exception as e:
        print(f"Voice Gen Error: {e}")
        return AudioSegment.silent(duration=500) 

# ==========================================
# 🎶 BGM MIXER
# ==========================================
def add_background_music(voice_audio, bgm_name):
    url = BGM_LINKS.get(bgm_name)
    if not url:
        return voice_audio # No music selected

    try:
        # 1. Download the MP3
        print(f"Downloading BGM: {bgm_name}...")
        response = requests.get(url)
        bgm_data = io.BytesIO(response.content)
        bgm_seg = AudioSegment.from_file(bgm_data, format="mp3")
        
        # 2. Adjust Volume (Background should be quiet)
        bgm_seg = bgm_seg - 18 # Reduce by 18dB
        
        # 3. Loop BGM to match Voice length
        voice_len = len(voice_audio)
        bgm_len = len(bgm_seg)
        
        # Loop enough times to cover the voice
        loops = (voice_len // bgm_len) + 2
        bgm_looped = bgm_seg * loops
        
        # Cut to exact length
        bgm_final = bgm_looped[:voice_len + 1000] # Add 1 sec fade out buffer
        
        # 4. Fade out
        bgm_final = bgm_final.fade_out(2000)
        
        # 5. Overlay
        mixed = voice_audio.overlay(bgm_final)
        return mixed
        
    except Exception as e:
        print(f"BGM Error: {e}")
        return voice_audio

# ==========================================
# 🏗️ MAIN LOGIC
# ==========================================
def create_sonolingo_drill(file_path, target_lang_name, voice_type, mood_type, bgm_type, access_password):
    
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD.")
    
    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing!")

    if file_path is None:
        raise gr.Error("Please upload a file first.")
        
    # --- FILE READ ---
    sentences = [] 
    if file_path.endswith(".xlsx"):
        try:
            df = pd.read_excel(file_path, header=None)
            for index, row in df.iterrows():
                if pd.notna(row[0]) and pd.notna(row[1]):
                    sentences.append((str(row[0]).strip(), str(row[1]).strip()))
        except Exception as e:
            raise gr.Error(f"Error reading Excel file: {e}")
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

    # --- SETTINGS ---
    # !! WHOLE AUDIO CHANGE !!
    # We now use this voice_id for BOTH English and Target
    main_voice_id = VOICE_MAP.get(voice_type, "ErXwobaYiN019PkySvjV") 
    
    selected_mood = MOOD_MAP.get(mood_type, MOOD_MAP["Calm"])
    
    # --- GENERATION ---
    final_audio = AudioSegment.empty()
    
    pause_long = AudioSegment.silent(duration=1500) 
    pause_short = AudioSegment.silent(duration=800)
    pause_micro = AudioSegment.silent(duration=200)

    for english_sent, target_sent in sentences:
        
        # AI Segmentation
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        for item in segments:
            en_text = item['en']
            tg_text = item['tg']
            
            # 1. English (Now uses MAIN VOICE)
            en_audio = generate_audio_segment(en_text, main_voice_id, selected_mood)
            
            # 2. Target (Uses MAIN VOICE)
            tg_audio = generate_audio_segment(tg_text, main_voice_id, selected_mood)
            
            # --- PATTERN ---
            
            # Rep 1
            final_audio += en_audio + pause_short + tg_audio + pause_long
            
            # Rep 2
            final_audio += en_audio + pause_short + tg_audio + pause_long
            
            # Burst (Target 3x)
            burst_1 = generate_audio_segment(tg_text, main_voice_id, selected_mood, is_burst=True)
            burst_2 = generate_audio_segment(f"{tg_text}?", main_voice_id, selected_mood, is_burst=True)
            burst_3 = generate_audio_segment(f"{tg_text}!", main_voice_id, selected_mood, is_burst=True)

            final_audio += burst_1 + pause_micro + burst_2 + pause_micro + burst_3
            
            final_audio += pause_long

    # --- MIX BACKGROUND MUSIC ---
    if bgm_type != "None":
        final_audio = add_background_music(final_audio, bgm_type)

    out_name = f"SonoLingo_Full_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 UI
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo Ultimate", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Ultimate")
    
    with gr.Row():
        with gr.Column():
            password_input = gr.Textbox(label="🔑 Access Key", type="password")
            
            file_input = gr.File(label="Upload File", type="filepath")
            
            with gr.Row():
                lang_drop = gr.Dropdown(["German", "French", "Spanish", "Italian"], label="Target Language", value="German")
                voice_drop = gr.Dropdown(list(VOICE_MAP.keys()), label="🎙️ Voice (Whole Audio)", value="Male (Standard)")
            
            with gr.Row():
                mood_drop = gr.Dropdown(list(MOOD_MAP.keys()), label="😊 Mood", value="Calm")
                bgm_drop = gr.Dropdown(list(BGM_LINKS.keys()), label="🎵 Background Music", value="Relaxing")

            btn = gr.Button("Generate Full Drill 🚀", variant="primary")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_drop, mood_drop, bgm_drop, password_input], outputs=out)

app.launch()