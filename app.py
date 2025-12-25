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
# 🎙️ THE VOICE ENGINE
# ==========================================
def generate_audio_segment(text, voice_id, stability):
    try:
        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=text,
            model_id="eleven_multilingual_v2",
            voice_settings=VoiceSettings(stability=stability, similarity_boost=0.75)
        )
        audio_data = io.BytesIO(b"".join(audio_gen))
        return AudioSegment.from_file(audio_data, format="mp3")
    except Exception as e:
        print(f"Voice Gen Error: {e}")
        return AudioSegment.silent(duration=500) 

# ==========================================
# 🏗️ THE DRILL BUILDER (Excel & Text Support)
# ==========================================
def create_sonolingo_drill(file_path, target_lang_name, voice_id, access_password):
    
    # --- 🔒 PASSWORD CHECK ---
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD.")
    
    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing!")

    if file_path is None:
        raise gr.Error("Please upload a file first.")
        
    # --- 📂 FILE PROCESSING LOGIC ---
    sentences = [] # Will store tuples: (English, Target)

    # CHECK IF EXCEL (.xlsx)
    if file_path.endswith(".xlsx"):
        try:
            # Read Excel (No headers assumed, Col A=English, Col B=Target)
            df = pd.read_excel(file_path, header=None)
            for index, row in df.iterrows():
                # Make sure we have at least 2 columns and they aren't empty
                if pd.notna(row[0]) and pd.notna(row[1]):
                    sentences.append((str(row[0]).strip(), str(row[1]).strip()))
        except Exception as e:
            raise gr.Error(f"Error reading Excel file: {e}")

    # CHECK IF TEXT (.txt)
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

    # If no sentences found
    if not sentences:
        raise gr.Error("No valid sentences found! Check your file format.")

    # --- 🔊 AUDIO GENERATION LOOP ---
    final_audio = AudioSegment.empty()
    pause_long = AudioSegment.silent(duration=1500)
    pause_short = AudioSegment.silent(duration=800)
    pause_burst = AudioSegment.silent(duration=150)
    en_voice = "21m00Tcm4TlvDq8ikWAM" 

    for english_sent, target_sent in sentences:
        
        # 1. Ask AI to segment the sentence
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        # 2. Generate Audio for each segment
        for item in segments:
            en_text = item['en']
            tg_text = item['tg']
            
            # Rep 1 (Slow)
            final_audio += generate_audio_segment(en_text, en_voice, 0.95) + pause_short 
            final_audio += generate_audio_segment(tg_text, voice_id, 0.95) + pause_short
            
            # Rep 2 (Normal)
            final_audio += generate_audio_segment(en_text, en_voice, 0.50) + pause_short 
            final_audio += generate_audio_segment(tg_text, voice_id, 0.50) + pause_short
            
            # Rep 3 (Emotional)
            tg_emo = generate_audio_segment(tg_text, voice_id, 0.30)
            final_audio += generate_audio_segment(en_text, en_voice, 0.30) + pause_short 
            final_audio += tg_emo + pause_short
            
            # BURST
            final_audio += pause_short + tg_emo + pause_burst + tg_emo + pause_burst + tg_emo
            final_audio += pause_long

    out_name = f"SonoLingo_Drill_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 USER INTERFACE
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Beta")
    
    with gr.Row():
        with gr.Column():
            password_input = gr.Textbox(label="🔑 Access Key (Required)", type="password", placeholder="Enter password here...")
            
            # UPDATED: type="filepath" handles both Excel and Text correctly
            file_input = gr.File(label="Upload File (.xlsx or .txt)", type="filepath")
            
            lang_drop = gr.Dropdown(["German", "French", "Spanish"], label="Language", value="German")
            voice_input = gr.Textbox(label="Voice ID", value="ErXwobaYiN019PkySvjV")
            btn = gr.Button("Generate Drill 🚀", variant="primary")
        with gr.Column():
            out = gr.Audio(label="Download", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_input, password_input], outputs=out)

app.launch()