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
# 🎭 VOICE TEAMS (The "Siri / Assistant" Cast)
# ==========================================
# We use the "High Fidelity" voices here. 
# These sound like professional voice actors (Calm, Warm, Clear).

VOICE_PAIRS = {
    "Female (Calm Assistant)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (The Standard "Siri" Voice)
        "target": "EXAVITQu4vr4xnSDxMaL"   # Sarah (Professional, Warm, Calm)
    },
    "Male (Deep & Warm)": {
        "source": "TxGEqnHWrfWFTfGW9XjX",  # Josh (Deep, Smooth, Calming)
        "target": "ErXwobaYiN019PkySvjV"   # Antoni (Polite, Clear, Balanced)
    },
    "Mixed (Professional)": {
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (Female Guide)
        "target": "nPczCjz8PgMEmE1xrlxC"   # Brian (Deep Male Narrator)
    }
}

# ==========================================
# 🎵 BACKGROUND MUSIC (Subtle & Ambient)
# ==========================================
BGM_LINKS = {
    "None": None,
    "Relaxing (Piano)": "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3",
    "Focus (Ambient)": "https://cdn.pixabay.com/download/audio/2022/03/15/audio_c8c8a73467.mp3",
    "Happy (Guitar)": "https://cdn.pixabay.com/download/audio/2022/01/18/audio_d0a13f69d2.mp3",
    "Upbeat (Pop)": "https://cdn.pixabay.com/download/audio/2022/03/10/audio_55b2909f2e.mp3"
}

# ==========================================
# 😊 THE "HUMAN ASSISTANT" SETTINGS
# ==========================================
# Stability: 0.70 (High enough to be clear, low enough to not be robotic)
# Style: 0.20 (Just a touch of personality, not "over-acting")

EMOTION_PRESETS = {
    "Calm":          {"stability": 0.75, "style": 0.10, "speed": 0.95},
    "Friendly":      {"stability": 0.60, "style": 0.30, "speed": 1.00},
    "Happy":         {"stability": 0.55, "style": 0.40, "speed": 1.00},
    "Professional":  {"stability": 0.85, "style": 0.05, "speed": 0.90},
    "Curious":       {"stability": 0.60, "style": 0.35, "speed": 1.00},
    "Encouraging":   {"stability": 0.50, "style": 0.45, "speed": 1.05}
}

# English Guide is always consistent (Siri style)
GUIDE_SETTINGS = {"stability": 0.80, "style": 0.10, "speed": 0.95}

# Dropdown Logic
MOOD_POOLS = {
    "Calm / Relaxed": ["Calm", "Professional", "Friendly"],
    "Happy / Warm":   ["Friendly", "Happy", "Encouraging"],
    "Mixed / Natural": ["Calm", "Friendly", "Curious", "Happy"]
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
        # Fallback if AI fails
        return [{"en": english, "tg": target}]

# ==========================================
# 🎙️ AUDIO GENERATOR (With Fallback)
# ==========================================
def generate_audio_segment(text, voice_id, emotion_name="Calm", is_guide=False):
    if not text or len(text.strip()) == 0:
        return AudioSegment.silent(duration=100)

    # 1. Select Settings
    if is_guide:
        settings = GUIDE_SETTINGS
    else:
        settings = EMOTION_PRESETS.get(emotion_name, EMOTION_PRESETS["Calm"])

    # 2. Try to Generate
    try:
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
        
        # Apply gentle speed correction (pydub method)
        target_speed = settings.get("speed", 1.0)
        if target_speed != 1.0:
            new_rate = int(seg.frame_rate * target_speed)
            seg = seg._spawn(seg.raw_data, overrides={'frame_rate': new_rate})
            seg = seg.set_frame_rate(44100)

        return seg

    except Exception as e:
        print(f"Gen Error ({text}): {e}")
        # SAFETY NET: If generation fails, return a short silence 
        # so the whole app doesn't crash, but log it.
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
        bgm_seg = bgm_seg - 22 # Very subtle background (-22dB)
        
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
    
    # 1. Security
    if not access_password:
        raise gr.Error("⚠️ Password missing!")
    if access_password != "lingo2025":
        raise gr.Error("⛔ WRONG PASSWORD.")
    if not ELEVENLABS_KEY or not OPENAI_KEY:
        raise gr.Error("API Keys are missing!")
    if file_path is None:
        raise gr.Error("Please upload a file.")
        
    # 2. Read File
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

    # 3. Setup Config
    pair = VOICE_PAIRS.get(voice_pair_name, VOICE_PAIRS["Female (Calm Assistant)"])
    source_voice_id = pair["source"]
    target_voice_id = pair["target"]
    
    available_emotions = MOOD_POOLS.get(mood_type, MOOD_POOLS["Calm / Relaxed"])
    
    # 4. Generate Audio
    final_audio = AudioSegment.empty()
    
    # Timings (Slightly longer for "Calm" feel)
    pause_long = AudioSegment.silent(duration=1400) 
    pause_short = AudioSegment.silent(duration=900)
    pause_micro = AudioSegment.silent(duration=400)

    for english_sent, target_sent in sentences:
        
        segments = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        
        for item in segments:
            en_text = item.get('en', '')
            tg_text = item.get('tg', '')
            
            # If text is missing, skip
            if not en_text or not tg_text: continue

            # --- A. GUIDE (English) ---
            # Using specific "Guide" settings (Stable/Clear)
            en_audio = generate_audio_segment(en_text, source_voice_id, is_guide=True)
            
            # --- B. TARGET (Rep 1 - Calm/Clear) ---
            # First rep is always "Calm" or "Professional" for clarity
            tg_audio_1 = generate_audio_segment(tg_text, target_voice_id, emotion_name="Professional")
            
            # --- C. TARGET (Rep 2 - Human Warmth) ---
            # Second rep picks a random "Warm" emotion from the pool
            emo_2 = random.choice(available_emotions)
            tg_audio_2 = generate_audio_segment(tg_text, target_voice_id, emotion_name=emo_2)
            
            # Stitch Reps
            final_audio += en_audio + pause_short + tg_audio_1 + pause_long
            final_audio += en_audio + pause_short + tg_audio_2 + pause_long
            
            # --- D. THE BURST (Focus & Memory) ---
            # 3x Repetition with slight intonation shifts (Statement -> Question -> Affirmation)
            # We explicitly pass emotions to match punctuation
            b1 = generate_audio_segment(tg_text, target_voice_id, "Calm") 
            b2 = generate_audio_segment(f"{tg_text}?", target_voice_id, "Curious") 
            b3 = generate_audio_segment(f"{tg_text}!", target_voice_id, "Encouraging") 

            final_audio += b1 + pause_micro + b2 + pause_micro + b3
            
            final_audio += pause_long

    # 5. Mix BGM
    if bgm_type != "None":
        final_audio = add_background_music(final_audio, bgm_type)

    out_name = f"SonoLingo_Siri_{uuid.uuid4().hex[:6]}.mp3"
    final_audio.export(out_name, format="mp3")
    return out_name

# ==========================================
# 🎨 UI
# ==========================================
theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
with gr.Blocks(title="SonoLingo Assistant", theme=theme) as app:
    gr.Markdown("# 🎧 SonoLingo Assistant Edition")
    
    with gr.Row():
        with gr.Column():
            # PASSWORD
            password_input = gr.Textbox(label="🔑 Access Key", type="password", placeholder="Enter Password...")
            
            file_input = gr.File(label="Upload File", type="filepath")
            
            with gr.Row():
                lang_drop = gr.Dropdown(["German", "French", "Spanish", "Italian"], label="Target Language", value="German")
                voice_drop = gr.Dropdown(list(VOICE_PAIRS.keys()), label="👥 Voice Style", value="Female (Calm Assistant)")
            
            with gr.Row():
                mood_drop = gr.Dropdown(list(MOOD_POOLS.keys()), label="😊 Vibe", value="Calm / Relaxed")
                bgm_drop = gr.Dropdown(list(BGM_LINKS.keys()), label="🎵 Background Music", value="Relaxing (Piano)")

            btn = gr.Button("Generate Drill 🚀", variant="primary")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    btn.click(create_sonolingo_drill, inputs=[file_input, lang_drop, voice_drop, mood_drop, bgm_drop, password_input], outputs=out)

app.launch()