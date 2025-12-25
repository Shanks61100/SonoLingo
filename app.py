import gradio as gr
from elevenlabs import VoiceSettings, ElevenLabs
from pydub import AudioSegment
from openai import OpenAI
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
# 🏗️ THE DRILL BUILDER (With Password Check)
# ==========================================
def create_sonolingo_drill(file_obj, target_lang_name, voice_id, access_password):
    
    # --- 🔒 PASSWORD CHECK ---
    # Change "lingo2025" to whatever password you want
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD. Please enter the correct Access Key.")
    # -------------------------

    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing! Check Settings.")

    if file_obj is None:
        raise gr.Error("Please upload a .txt file first.")
        
    content = file_obj.decode("utf-8")
    lines = content.split('\n')
    
    final_audio = AudioSegment.empty()
    pause_long = AudioSegment.silent(duration=1500)
    pause_short = AudioSegment.silent(duration=800)
    pause_burst = AudioSegment.silent(duration=150)
    en_voice = "21m00Tcm4TlvDq8ikWAM" 

    for line in lines:
        if "|" not in line: continue
        parts = line.split("|")
        english_sent = parts[0].strip()
        target_sent = parts[1].strip()
        
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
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
            # NEW PASSWORD BOX
            password_input = gr.Textbox(label="🔑 Access Key (Required)", type="password", placeholder="Enter password here...")
            
            file_input = gr.File(label="Upload Text File", type="binary")
            lang_drop = gr.Dropdown(["German", "French", "Spanish"], label="Language", value="German")
            voice_input = gr.Textbox(label="Voice ID", value="ErXwobaYiN019PkySvjV")
            btn = gr.Button("Generate Drill 🚀", variant="primary")
        with gr.Column():
            out = gr.Audio(label="Download", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_input, password_input], outputs=out)

app.launch()