import gradio as gr
from elevenlabs import VoiceSettings, ElevenLabs
from pydub import AudioSegment
from openai import OpenAI
import pandas as pd
import json
import io
import os
import uuid

# ==========================================
# 🔐 SECURE KEY LOADING
# ==========================================
ELEVENLABS_KEY = os.getenv("ELEVEN_KEY")
OPENAI_KEY = os.getenv("OPENAI_KEY")

# ==========================================
# 🎭 VOICE & MOOD CONFIGURATION
# ==========================================

# 1. Voice Library (Map user choice to ElevenLabs IDs)
VOICE_MAP = {
    "Male (Standard)": "ErXwobaYiN019PkySvjV",   # Antoni
    "Female (Standard)": "21m00Tcm4TlvDq8ikWAM", # Rachel
    "Child (Young)": "SOYHLrjzK2X1ezoPC6cr",     # Harry/Young
    "Teacher (Warm)": "IKne3meq5aSn9XLyUdCD",    # Charlie
    "Professional (Deep)": "TxGEqnHWrfWFTfGW9XjX" # Josh
}

# 2. Mood Engine (Map user choice to Settings)
# Stability: High (1.0) = Monotone/Calm. Low (0.3) = Expressive/Emotional.
# Speed: 1.0 = Normal. 0.85 = Relaxed. 1.1 = Energetic.
MOOD_MAP = {
    "Calm":      {"stability": 0.90, "style": 0.0, "speed": 0.90}, # Very steady, slightly slow
    "Relaxing":  {"stability": 0.95, "style": 0.0, "speed": 0.85}, # Super steady, very slow (Hypnotic)
    "Happy":     {"stability": 0.35, "style": 0.6, "speed": 1.00}, # Varied pitch, expressive
    "Fun":       {"stability": 0.30, "style": 0.8, "speed": 1.05}, # Highly variable, bouncy
    "Energetic": {"stability": 0.50, "style": 0.5, "speed": 1.15}  # Punchy, fast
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
# 🧠 THE BRAIN (GPT-4o-mini)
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
# 🎙️ THE VOICE ENGINE (With Speed & Mood Control)
# ==========================================
def generate_audio_segment(text, voice_id, mood_settings, is_burst=False):
    try:
        # Unpack settings
        stability = mood_settings["stability"]
        style = mood_settings["style"]
        speed = mood_settings["speed"]

        # If it's the "Burst" mode (Ich, Ich, Ich), we force it to be faster/punchier
        if is_burst:
            speed = max(speed, 1.1) 
            stability = max(stability - 0.2, 0.3) # Make it more expressive

        # Generate raw audio from ElevenLabs
        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=text,
            model_id="eleven_multilingual_v2",
            voice_settings=VoiceSettings(stability=stability, similarity_boost=0.75, style=style)
        )
        audio_data = io.BytesIO(b"".join(audio_gen))
        seg = AudioSegment.from_file(audio_data, format="mp3")
        
        # Apply Speed Change (Pydub trick)
        if speed != 1.0:
            new_rate = int(seg.frame_rate * speed)
            seg = seg._spawn(seg.raw_data, overrides={'frame_rate': new_rate})
            seg = seg.set_frame_rate(44100) 
            
        return seg
    except Exception as e:
        print(f"Voice Gen Error: {e}")
        return AudioSegment.silent(duration=500) 

# ==========================================
# 🏗️ THE DRILL BUILDER
# ==========================================
def create_sonolingo_drill(file_path, target_lang_name, voice_type, mood_type, access_password):
    
    # --- 🔒 PASSWORD CHECK ---
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD.")
    
    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing!")

    if file_path is None:
        raise gr.Error("Please upload a file first.")
        
    # --- 📂 FILE PROCESSING ---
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

    # --- 🎭 RESOLVE SETTINGS ---
    selected_voice_id = VOICE_MAP.get(voice_type, "ErXwobaYiN019PkySvjV") # Default to Male
    selected_mood = MOOD_MAP.get(mood_type, MOOD_MAP["Calm"])
    
    english_guide_voice = "21m00Tcm4TlvDq8ikWAM" # Rachel (English) - always consistent
    
    # --- 🔊 AUDIO GENERATION LOOP ---
    final_audio = AudioSegment.empty()
    
    # Pauses (Adjusted for "Calm" feel)
    pause_long = AudioSegment.silent(duration=1500) 
    pause_short = AudioSegment.silent(duration=800)
    pause_micro = AudioSegment.silent(duration=200)

    for english_sent, target_sent in sentences:
        
        # 1. Ask AI to segment
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        # 2. Generate Audio
        for item in segments:
            en_text = item['en']
            tg_text = item['tg']
            
            # Use "Relaxed" settings for the English guide regardless of user mood (keeps it grounded)
            guide_settings = MOOD_MAP["Relaxing"]
            
            # --- DRILL PATTERN ---
            
            # A. First Repetition (Slow & Clear)
            en_audio = generate_audio_segment(en_text, english_guide_voice, guide_settings)
            tg_audio = generate_audio_segment(tg_text, selected_voice_id, selected_mood)
            
            final_audio += en_audio + pause_short + tg_audio + pause_long
            
            # B. Second Repetition (Slightly Faster)
            # We reuse the audio but cut the pause to make it flow
            final_audio += en_audio + pause_short + tg_audio + pause_long
            
            # C. The Burst (Target Language Only - 3x)
            # Uses the "Burst" logic (faster/punchier)
            burst_1 = generate_audio_segment(tg_text, selected_voice_id, selected_mood, is_burst=True)
            burst_2 = generate_audio_segment(f"{tg_text}?", selected_voice_id, selected_mood, is_burst=True) # Inflection change
            burst_3 = generate_audio_segment(f"{tg_text}!", selected_voice_id, selected_mood, is_burst=True) # Inflection change

            final_audio += burst_1 + pause_micro + burst_2 + pause_micro + burst_3
            
            # End of segment pause
            final_audio += pause_long

    out_name = f"SonoLingo_{mood_type}_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 USER INTERFACE
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo Pro", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Pro")
    
    with gr.Row():
        with gr.Column():
            password_input = gr.Textbox(label="🔑 Access Key", type="password")
            
            # 1. File Upload
            file_input = gr.File(label="Upload File (.xlsx or .txt)", type="filepath")
            
            # 2. Configuration Dropdowns
            with gr.Row():
                lang_drop = gr.Dropdown(["German", "French", "Spanish", "Italian"], label="Target Language", value="German")
                voice_drop = gr.Dropdown(list(VOICE_MAP.keys()), label="Voice Type", value="Male (Standard)")
                mood_drop = gr.Dropdown(list(MOOD_MAP.keys()), label="Mood / Vibe", value="Calm")

            btn = gr.Button("Generate Drill 🚀", variant="primary")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_drop, mood_drop, password_input], outputs=out)

app.launch()