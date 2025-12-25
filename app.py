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
import random # Needed for random emotions

# ==========================================
# 🔐 SECURE KEY LOADING
# ==========================================
ELEVENLABS_KEY = os.getenv("ELEVEN_KEY")
OPENAI_KEY = os.getenv("OPENAI_KEY")

# ==========================================
# 🎭 VOICE TEAMS (The Cast)
# ==========================================
VOICE_PAIRS = {
    "Male (Friendly)": {
        "source": "IKne3meq5aSn9XLyUdCD",  # Charlie (Warm/Conversational)
        "target": "N2lVS1w4Ejp13jTc3m5t"   # Callum (Friendly Roleplay)
    },
    "Female (Happy)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (Clear Guide)
        "target": "zrHiDhphv9ZnVXBqCLjf"   # Mimi (Bright/Happy)
    },
    "Mixed Pair (Dynamic)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (Female Guide)
        "target": "IKne3meq5aSn9XLyUdCD"   # Charlie (Male Learner)
    },
    "Child (Playful)": {
        "source": "IKne3meq5aSn9XLyUdCD",  # Charlie (Teacher)
        "target": "SOYHLrjzK2X1ezoPC6cr"   # Harry (Child)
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
# 😊 THE "RANDOM EMOTION" LIBRARY
# ==========================================
# Instead of speeding up, we select one of these 'Vibes' randomly for each repetition.
# High Style = More "Acting". Low Stability = More "Natural Errors/Inflection".

EMOTION_PRESETS = {
    "Neutral":     {"stability": 0.75, "style": 0.0,  "text_prefix": ""},
    "Happy":       {"stability": 0.40, "style": 0.70, "text_prefix": ""},
    "Curious":     {"stability": 0.35, "style": 0.80, "text_prefix": ""}, 
    "Excited":     {"stability": 0.30, "style": 0.90, "text_prefix": ""},
    "Calm":        {"stability": 0.90, "style": 0.0,  "text_prefix": ""},
    "Friendly":    {"stability": 0.50, "style": 0.50, "text_prefix": ""},
    "Surprised":   {"stability": 0.30, "style": 0.85, "text_prefix": "Oh! "}, # Text trick to force tone
    "Doubtful":    {"stability": 0.40, "style": 0.60, "text_prefix": "Hmm, "},
    "Understanding": {"stability": 0.60, "style": 0.40, "text_prefix": "Ah, "}
}

# The English Guide is always clear and slow (High Stability)
GUIDE_SETTINGS = {"stability": 0.85, "style": 0.0} 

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
# 🎙️ AUDIO GENERATOR (No Speed Hacks)
# ==========================================
def generate_audio_segment(text, voice_id, emotion_name="Neutral"):
    if not text or len(text.strip()) == 0:
        return AudioSegment.silent(duration=100)

    try:
        # 1. Get Settings from the Emotion Library
        settings = EMOTION_PRESETS.get(emotion_name, EMOTION_PRESETS["Neutral"])
        stability = settings["stability"]
        style = settings["style"]
        prefix = settings.get("text_prefix", "")

        # 2. Add prefix if needed (tricks the AI into an emotion) but don't say it if possible
        # Actually, for language learning, we just want the tone. 
        # We will use the raw text but apply the 'style' settings.
        
        final_text = text
        
        # 3. Generate NATURAL Audio (No Speed/Frequency Distortion)
        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=final_text,
            model_id="eleven_multilingual_v2",
            voice_settings=VoiceSettings(
                stability=stability, 
                similarity_boost=0.5, 
                style=style,
                use_speaker_boost=True
            )
        )
        audio_data = io.BytesIO(b"".join(audio_gen))
        seg = AudioSegment.from_file(audio_data, format="mp3")
        
        return seg
    except Exception as e:
        print(f"Gen Error: {e}")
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
        bgm_seg = bgm_seg - 20 # Very quiet background
        
        voice_len = len(voice_audio)
        bgm_len = len(bgm_seg)
        loops = (voice_len // bgm_len) + 2
        bgm_looped = bgm_seg * loops
        bgm_final = bgm_looped[:voice_len + 1500] 
        bgm_final = bgm_final.fade_out(2500)
        
        mixed = voice_audio.overlay(bgm_final)
        return mixed
    except Exception as e:
        return voice_audio

# ==========================================
# 🏗️ DRILL BUILDER (The "Human" Loop)
# ==========================================
def create_sonolingo_drill(file_path, target_lang_name, voice_pair_name, bgm_type, access_password):
    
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

    # Settings
    pair = VOICE_PAIRS.get(voice_pair_name, VOICE_PAIRS["Male (Friendly)"])
    source_voice_id = pair["source"]
    target_voice_id = pair["target"]
    
    # Available Emotions to pick from randomly
    positive_emotions = ["Happy", "Friendly", "Excited", "Curious", "Surprised", "Understanding"]
    calm_emotions = ["Calm", "Neutral", "Friendly", "Understanding"]
    
    # Generate
    final_audio = AudioSegment.empty()
    
    pause_long = AudioSegment.silent(duration=1500) 
    pause_short = AudioSegment.silent(duration=800)
    pause_micro = AudioSegment.silent(duration=300) # Slightly wider gap for clarity

    for english_sent, target_sent in sentences:
        
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        for item in segments:
            en_text = item.get('en', '')
            tg_text = item.get('tg', '')
            
            # --- 1. ENGLISH GUIDE (Clear & Consistent) ---
            # We explicitly use "Neutral" settings which are high stability (clear/slow)
            en_audio = generate_audio_segment(en_text, source_voice_id, emotion_name="Neutral")
            
            # --- 2. TARGET (Random Human Variation) ---
            # We pick a random emotion for the first rep
            emotion_1 = random.choice(calm_emotions)
            tg_audio_1 = generate_audio_segment(tg_text, target_voice_id, emotion_name=emotion_1)
            
            # --- PATTERN ---
            
            # Rep 1: English + Target (Calm/Friendly)
            final_audio += en_audio + pause_short + tg_audio_1 + pause_long
            
            # Rep 2: English + Target (Different Emotion!)
            # Pick a DIFFERENT random emotion
            emotion_2 = random.choice(positive_emotions)
            tg_audio_2 = generate_audio_segment(tg_text, target_voice_id, emotion_name=emotion_2)
            
            final_audio += en_audio + pause_short + tg_audio_2 + pause_long
            
            # --- THE BURST (3x Target, 3 Distinct Emotions) ---
            # Instead of speeding up (which ruins pitch), we do 3 variations
            burst_emo_1 = "Neutral"   # Clear
            burst_emo_2 = "Curious"   # Rising intonation naturally
            burst_emo_3 = "Happy"     # Happy intonation
            
            # We add punctuation to help the AI enact these emotions naturally
            b1 = generate_audio_segment(tg_text, target_voice_id, burst_emo_1)
            b2 = generate_audio_segment(f"{tg_text}?", target_voice_id, burst_emo_2)
            b3 = generate_audio_segment(f"{tg_text}!", target_voice_id, burst_emo_3)

            final_audio += b1 + pause_micro + b2 + pause_micro + b3
            
            final_audio += pause_long

    # Mix BGM
    if bgm_type != "None":
        final_audio = add_background_music(final_audio, bgm_type)

    out_name = f"SonoLingo_Human_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 UI
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo Human", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Human Edition")
    
    with gr.Row():
        with gr.Column():
            password_input = gr.Textbox(label="🔑 Access Key", type="password")
            file_input = gr.File(label="Upload File", type="filepath")
            
            with gr.Row():
                lang_drop = gr.Dropdown(["German", "French", "Spanish", "Italian"], label="Target Language", value="German")
                voice_drop = gr.Dropdown(list(VOICE_PAIRS.keys()), label="👥 Voice Team", value="Male (Friendly)")
            
            bgm_drop = gr.Dropdown(list(BGM_LINKS.keys()), label="🎵 Background Music", value="Relaxing (Piano)")

            btn = gr.Button("Generate Drill 🚀", variant="primary")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_drop, bgm_drop, password_input], outputs=out)

app.launch()