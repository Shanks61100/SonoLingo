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
import difflib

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
        "source": "21m00Tcm4TlvDq8ikWAM",  # Rachel (English)
        "target": "EXAVITQu4vr4xnSDxMaL"   # Sarah (German)
    },
    "Male": { 
        "source": "TxGEqnHWrfWFTfGW9XjX",  # Josh (English)
        "target": "onwK4e9ZLuTAKqWW03F9"   # Daniel (Deep/Stable)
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
# 🎵 BACKGROUND MUSIC (UPDATED TO MATCH SONIC PI VIBES)
# ==========================================
# I have replaced generic links with audio that matches your specific descriptions:
# 1. Sunrise: Bright, Rhodes-like, Major Scale
# 2. Cozy Coffee: Lo-fi, Jazzy, Warm chords
# 3. Evening Chill: Ambient, Dreamy, Slow
BGM_LINKS = {
    "None": None,
    "Sunrise (Happy/Warm)": "https://cdn.pixabay.com/download/audio/2022/01/18/audio_d0a13f69d2.mp3", # Acoustic/Warm
    "Cozy Coffee (Focus/Jazz)": "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3", # Soft Piano/Lo-fi
    "Evening Chill (Dreamy)": "https://cdn.pixabay.com/download/audio/2022/03/15/audio_c8c8a73467.mp3",  # Ambient/Pad
    "Warm Static (Texture)": "https://cdn.pixabay.com/download/audio/2021/08/09/audio_8ed59c63fb.mp3"     # Soft rain/noise texture
}

# ==========================================
# 😊 SETTINGS (FLAT & STABLE)
# ==========================================
GUIDE_SETTINGS = {"stability": 0.95, "style": 0.0, "similarity": 0.8}

EMOTION_PRESETS = {
    "Calm":          {"stability": 0.65, "style": 0.0}, 
    "Friendly":      {"stability": 0.60, "style": 0.0},
    "Happy":         {"stability": 0.60, "style": 0.0}, 
    "Curious":       {"stability": 0.60, "style": 0.0},
    "Encouraging":   {"stability": 0.60, "style": 0.0},
    "Understanding": {"stability": 0.65, "style": 0.0},
    "Professional":  {"stability": 0.85, "style": 0.0} 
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
# 🧠 THE BRAIN (STRICT SLICING)
# ==========================================
def smart_segment_sentence(english, target, target_lang_name):
    if not english or not target: return {"words": [], "phrases": []}
    
    prompt = f"""
    I have a sentence in English: "{english}" 
    and its translation in {target_lang_name}: "{target}".

    TASK 1: Extract key individual words (Subject, Verb, Object).
    TASK 2: Split the sentence into grammatical phrases (chunks).

    CRITICAL: The 'tg' field MUST be in {target_lang_name}.
    
    Return JSON format:
    {{
        "words": [
            {{"en": "word1", "tg": "translated_word1"}},
            {{"en": "word2", "tg": "translated_word2"}}
        ],
        "phrases": [
            {{"en": "phrase1", "tg": "translated_phrase1"}},
            {{"en": "phrase2", "tg": "translated_phrase2"}}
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
        
        # Guards
        for list_name in ['words', 'phrases']:
            clean_list = []
            for item in data.get(list_name, []):
                en_txt = item['en'].lower().strip()
                tg_txt = item['tg'].lower().strip()
                similarity = difflib.SequenceMatcher(None, en_txt, tg_txt).ratio()
                if similarity < 0.60: 
                    clean_list.append(item)
            data[list_name] = clean_list
            
        return data

    except Exception as e:
        return {"words": [], "phrases": [{"en": english, "tg": target}]}

# ==========================================
# 🎙️ AUDIO GENERATOR
# ==========================================
def generate_audio_segment(text, voice_id, emotion_name="Calm", is_guide=False):
    if not text or len(text.strip()) == 0:
        return AudioSegment.silent(duration=100)

    if is_guide:
        s_val = GUIDE_SETTINGS["stability"]
        st_val = 0.0 
        sim_val = GUIDE_SETTINGS["similarity"]
    else:
        # Target Settings
        settings = EMOTION_PRESETS.get(emotion_name, EMOTION_PRESETS["Calm"])
        s_val = settings["stability"]
        st_val = 0.0 
        sim_val = 0.75

    try:
        audio_gen = client_el.text_to_speech.convert(
            voice_id=voice_id,
            text=text,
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
        
        # Lower volume slightly more for better voice clarity
        bgm_seg = bgm_seg - 24 
        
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
    pause_medium = AudioSegment.silent(duration=1200)
    pause_short = AudioSegment.silent(duration=800)
    pause_micro = AudioSegment.silent(duration=400) # For burst

    for english_sent, target_sent in sentences:
        
        # 1. GET DATA
        segments_data = smart_segment_sentence(english_sent, target_sent, target_lang_name)
        word_list = segments_data.get('words', [])
        phrase_list = segments_data.get('phrases', [])

        # --- STEP 1: FULL SENTENCE READ ---
        full_en_audio = generate_audio_segment(english_sent, source_voice_id, is_guide=True)
        final_audio += full_en_audio + pause_long

        # --- STEP 2: WORD DRILL ---
        for item in word_list:
            en_text = item['en']
            tg_text = item['tg']
            
            # Generate Once to maintain rhythm
            en_clip = generate_audio_segment(en_text, source_voice_id, is_guide=True)
            emo = random.choice(available_emotions)
            tg_clip = generate_audio_segment(tg_text, target_voice_id, emotion_name=emo)
            
            # SEQUENCE: (En + Tg) x 3
            for _ in range(3):
                final_audio += en_clip + pause_short + tg_clip + pause_medium
            
            # BURST: Tg x 3
            final_audio += tg_clip + pause_micro + tg_clip + pause_micro + tg_clip + pause_long

        # --- STEP 3: PHRASE DRILL ---
        for item in phrase_list:
            en_text = item['en']
            tg_text = item['tg']
            
            # Generate Once
            en_clip = generate_audio_segment(en_text, source_voice_id, is_guide=True)
            emo = random.choice(available_emotions)
            tg_clip = generate_audio_segment(tg_text, target_voice_id, emotion_name=emo)
            
            # SEQUENCE: (En + Tg) x 3
            for _ in range(3):
                final_audio += en_clip + pause_short + tg_clip + pause_medium
                
            # BURST: Tg x 3
            final_audio += tg_clip + pause_micro + tg_clip + pause_micro + tg_clip + pause_long
            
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
                voice_drop = gr.Dropdown(["Female", "Male", "Child", "Teacher", "Professional"], label="👥 Voice Team", value="Female")
            
            with gr.Row():
                mood_drop = gr.Dropdown(list(MOOD_POOLS.keys()), label="😊 Voice Vibe", value="Mixed / Natural")
                # UPDATED: Dropdown now reflects the Sonic Pi categories
                bgm_drop = gr.Dropdown(list(BGM_LINKS.keys()), label="🎵 Background Atmosphere", value="Cozy Coffee (Focus/Jazz)")

            with gr.Row():
                start_btn = gr.Button("Generate Drill 🚀", variant="primary")
                clear_btn = gr.Button("🗑️ Clear Audio", variant="secondary")
        
        with gr.Column():
            out = gr.Audio(label="Download Result", type="filepath")
            
    # START
    start_btn.click(
        create_sonolingo_drill, 
        inputs=[file_input, lang_drop, voice_drop, mood_drop, bgm_drop, password_input], 
        outputs=out
    )
    
    # CLEAR
    clear_btn.click(lambda: None, None, out)

app.launch()