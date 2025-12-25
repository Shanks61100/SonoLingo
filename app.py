import gradio as gr
from elevenlabs import VoiceSettings, ElevenLabs
from pydub import AudioSegment, effects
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
# ⚙️ PRE-DEFINED VOICE LIBRARY (Easy Names)
# ==========================================
# Client can type these names in Column C of Excel
VOICE_LIBRARY = {
    "Male": "ErXwobaYiN019PkySvjV",        # Antoni (Standard Male)
    "Female": "21m00Tcm4TlvDq8ikWAM",      # Rachel (Standard Female)
    "Happy": "FGY2WhTYpPnrIDTdsKH5",       # Laura (Upbeat)
    "Deep": "TxGEqnHWrfWFTfGW9XjX",        # Josh (Deep/Serious)
    "Soft": "AZnzlk1XvdvUeBnXmlld"         # Domi (Soft/Relaxed)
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
# 🎙️ THE VOICE ENGINE (With Speed & Tone Control)
# ==========================================
def generate_audio_segment(text, voice_id, stability, speed=1.0):
    try:
        # Generate raw audio from ElevenLabs
        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=text,
            model_id="eleven_multilingual_v2",
            voice_settings=VoiceSettings(stability=stability, similarity_boost=0.75, style=0.5)
        )
        audio_data = io.BytesIO(b"".join(audio_gen))
        seg = AudioSegment.from_file(audio_data, format="mp3")
        
        # Apply Speed Change (Pydub trick: change frame rate)
        if speed != 1.0:
            new_rate = int(seg.frame_rate * speed)
            seg = seg._spawn(seg.raw_data, overrides={'frame_rate': new_rate})
            seg = seg.set_frame_rate(44100) # Reset to standard standard
            
        return seg
    except Exception as e:
        print(f"Voice Gen Error: {e}")
        return AudioSegment.silent(duration=500) 

# ==========================================
# 🏗️ THE DRILL BUILDER (Updated Logic)
# ==========================================
def create_sonolingo_drill(file_path, target_lang_name, default_voice_id, access_password):
    
    # --- 🔒 PASSWORD CHECK ---
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD.")
    
    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing!")

    if file_path is None:
        raise gr.Error("Please upload a file first.")
        
    # --- 📂 FILE PROCESSING (With Col C support) ---
    sentences = [] 
    
    if file_path.endswith(".xlsx"):
        try:
            df = pd.read_excel(file_path, header=None)
            # Normalize column count
            if len(df.columns) < 2:
                raise ValueError("Excel needs at least 2 columns (English | Target)")
            
            for index, row in df.iterrows():
                if pd.notna(row[0]) and pd.notna(row[1]):
                    en = str(row[0]).strip()
                    tg = str(row[1]).strip()
                    # Check for Column 3 (Voice Selector)
                    custom_voice = str(row[2]).strip() if len(df.columns) > 2 and pd.notna(row[2]) else None
                    sentences.append({"en": en, "tg": tg, "voice": custom_voice})
        except Exception as e:
            raise gr.Error(f"Error reading Excel file: {e}")

    else: # Text File fallback
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            lines = content.split('\n')
            for line in lines:
                if "|" in line:
                    parts = line.split("|")
                    sentences.append({"en": parts[0].strip(), "tg": parts[1].strip(), "voice": None})
        except Exception as e:
            raise gr.Error(f"Error reading Text file: {e}")

    # --- 🔊 AUDIO GENERATION LOOP ---
    final_audio = AudioSegment.empty()
    
    # Define Pauses (Tighter gaps as requested)
    pause_long = AudioSegment.silent(duration=1200) # Between phrases
    pause_short = AudioSegment.silent(duration=600)  # Between words
    pause_micro = AudioSegment.silent(duration=100)  # Before burst (Very fast)
    
    en_voice = "21m00Tcm4TlvDq8ikWAM" # Rachel (English Guide)

    for item in sentences:
        english_sent = item['en']
        target_sent = item['tg']
        
        # Resolve Voice ID (Use Excel Col C if exists, else Default)
        row_voice_name = item['voice']
        selected_voice_id = default_voice_id # Default
        
        if row_voice_name and row_voice_name in VOICE_LIBRARY:
            selected_voice_id = VOICE_LIBRARY[row_voice_name]
        elif row_voice_name:
            # If they typed a raw ID or unknown name, try to use it, else fallback
            if len(row_voice_name) > 10: selected_voice_id = row_voice_name
        
        # 1. Ask AI to segment
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        # 2. Generate Audio
        for seg in segments:
            en_text = seg['en']
            tg_text = seg['tg']
            
            # --- A. SLOW REPETITION (Clear, Slower Pace) ---
            # Speed 0.85 makes it significantly slower and clearer
            en_slow = generate_audio_segment(en_text, en_voice, 0.95, speed=0.90)
            tg_slow = generate_audio_segment(tg_text, selected_voice_id, 0.95, speed=0.85)
            
            # --- B. NORMAL/HAPPY (Relaxed Tone) ---
            # Stability 0.40 = More expressive/Happy
            en_norm = generate_audio_segment(en_text, en_voice, 0.50)
            tg_norm = generate_audio_segment(tg_text, selected_voice_id, 0.40)
            
            # --- C. EMOTIONAL (Expressive) ---
            # Stability 0.30 = High emotion
            en_emo = generate_audio_segment(en_text, en_voice, 0.30)
            tg_emo = generate_audio_segment(tg_text, selected_voice_id, 0.30)
            
            # --- D. THE BURST (Heavily Modulated) ---
            # We trick the AI with punctuation to force pitch changes
            burst_1 = generate_audio_segment(f"{tg_text}", selected_voice_id, 0.50)  # Neutral
            burst_2 = generate_audio_segment(f"{tg_text}?", selected_voice_id, 0.40) # Rising/Curious
            burst_3 = generate_audio_segment(f"{tg_text}!", selected_voice_id, 0.30) # Happy/Excited!
            
            # --- STITCHING IT ALL TOGETHER ---
            
            # Rep 1: Slow & Clear
            final_audio += en_slow + pause_short + tg_slow + pause_short
            
            # Rep 2: Relaxed/Normal
            final_audio += en_norm + pause_short + tg_norm + pause_short
            
            # Rep 3: Emotional
            final_audio += en_emo + pause_short + tg_emo
            
            # Burst: 3x Fast with Modulation (Gap reduced to micro)
            final_audio += pause_micro 
            final_audio += burst_1 + pause_micro + burst_2 + pause_micro + burst_3
            
            # End of phrase
            final_audio += pause_long

    out_name = f"SonoLingo_Final_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 USER INTERFACE
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Pro")
    
    with gr.Row():
        with gr.Column():
            password_input = gr.Textbox(label="🔑 Access Key", type="password")
            
            gr.Markdown("### 1. Upload File")
            gr.Markdown("Excel Columns: `English` | `Target` | `Voice Type (Optional)`")
            gr.Markdown("Voice Types: `Male`, `Female`, `Happy`, `Deep`, `Soft`")
            file_input = gr.File(label="Upload .xlsx", type="filepath")
            
            gr.Markdown("### 2. Settings")
            lang_drop = gr.Dropdown(["German", "French", "Spanish"], label="Language", value="German")
            voice_input = gr.Textbox(label="Default Voice ID", value="ErXwobaYiN019PkySvjV")
            
            btn = gr.Button("Generate Drill 🚀", variant="primary")
        with gr.Column():
            out = gr.Audio(label="Download", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_input, password_input], outputs=out)

app.launch()