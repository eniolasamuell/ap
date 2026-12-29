import json
import os
import random
import re
import subprocess
import textwrap
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote

import requests
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------- CONFIG ----------
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
POST_WEBHOOK_URL = os.environ["POST_WEBHOOK_URL"]
POST_MODE = os.environ.get("POST_MODE", "draft")

OUT_DIR = Path("output_live_promo")
OUT_DIR.mkdir(exist_ok=True)
SOUNDS_DIR = Path("assets/sounds")
DESKS_DIR = Path("assets/desks")  # Optional: drop real 9:16 desk photos here

WIDTH, HEIGHT = 1080, 1920
FPS = 30
TOTAL_DURATION = 39.0  # Exact 39-second video

# 4 segments: 3 overlaps of 0.25s = 0.75s -> raw sum = 39.75s -> final = 39.0s
TRANSITION_DUR = 0.25
SEG_DURATIONS = [
    4.5,   # 0.0 - 4.5s    : Strong instant opening hook
    11.5,  # 4.25 - 15.75s : Setup card
    12.0,  # 15.5 - 27.5s  : Clarity / value card
    11.75, # 27.25 - 39.0s : Arrow-only CTA pointing down-left (corner kept clear)
]

WAT = timezone(timedelta(hours=1))
NOW_WAT = datetime.now(WAT)

client = genai.Client(api_key=GEMINI_API_KEY)

# ---------- 100 DISTINCT LUXURY DESK ENVIRONMENTS (10 SURFACES × 10 LIGHTING MOODS) ----------
_DESK_SURFACES = [
    ("warm_oak",          "warm natural oak wood desk",            "minimalist keyboard and sleek ceramic mug near top edge"),
    ("dark_walnut",       "dark walnut wood studio desk",          "brushed aluminum laptop edge and matte desk mat"),
    ("obsidian_marble",   "dark matte obsidian marble desk",       "sleek wireless mouse and slim notebook"),
    ("smoked_glass",      "smoked glass creator desk",             "minimalist monitor stand and subtle plant shadow"),
    ("matte_graphite",    "matte graphite minimalist desk",        "over-ear headphones resting near the upper edge"),
    ("brushed_titanium",  "brushed titanium workstation desk",     "compact microphone arm softly blurred in background"),
    ("charcoal_slate",    "dark charcoal slate desk surface",      "minimalist desk clock and matte pen holder"),
    ("espresso_ash",      "deep espresso ash wood desk",           "clean leather desk pad and slim tablet edge"),
    ("carbon_weave",      "subtle dark carbon-fiber desk surface", "minimalist studio speaker edge blurred far back"),
    ("midnight_terrazzo", "dark midnight terrazzo stone desk",     "frosted glass coaster and minimalist lamp base"),
]

_LIGHTING_MOODS = [
    ("platinum_glow",   "#0B0C0E", "#16181D", "#E5E7EB", "#FFFFFF", "soft diffused platinum overhead studio light"),
    ("sapphire_rim",    "#060E1B", "#0F1D33", "#38BDF8", "#E0F2FE", "subtle cool sapphire ambient rim light behind desk"),
    ("cobalt_night",    "#080C17", "#131C30", "#60A5FA", "#DBEAFE", "calm midnight cobalt monitor glow"),
    ("emerald_lounge",  "#071310", "#10241F", "#34D399", "#ECFDF5", "gentle emerald ambient backlight"),
    ("teal_studio",     "#061318", "#0F242D", "#2DD4BF", "#F0FDFA", "clean teal indirect desk lamp light"),
    ("cyan_minimal",    "#071217", "#11222A", "#22D3EE", "#ECFEFF", "crisp low-key cyan edge glow"),
    ("amethyst_dusk",   "#100B1C", "#1B1330", "#A78BFA", "#F5F3FF", "soft amethyst dusk ambient lighting"),
    ("indigo_focus",    "#0B0D1D", "#151936", "#818CF8", "#EEF2FF", "deep indigo evening studio lighting"),
    ("silver_mist",     "#0F1114", "#1C2026", "#CBD5E1", "#F8FAFC", "gallery-grade silver frosted backlight"),
    ("periwinkle_calm", "#0D101E", "#181E34", "#93C5FD", "#EFF6FF", "quiet periwinkle twilight room glow"),
]

DESK_VARIANTS = []
for s_key, s_desc, s_props in _DESK_SURFACES:
    for l_key, bg, card, accent, accent2, l_desc in _LIGHTING_MOODS:
        DESK_VARIANTS.append(
            {
                "name": f"{s_key}__{l_key}",
                "bg": bg,
                "card": card,
                "accent": accent,
                "accent2": accent2,
                "prompt": (
                    f"Faceless POV vertical 9:16 photo of a {s_desc}, featuring {s_props}, "
                    f"illuminated by {l_desc}. Shallow depth of field, calm upscale editorial aesthetic. "
                    "Bottom-left corner is completely empty and uncluttered. "
                    "NO people, NO faces, NO hands, NO text, NO letters, NO numbers, NO logos, NO yellow/orange/pink neon."
                ),
            }
        )

# ---------- 50 UNIQUE COPY VARIANTS (STRICTLY "Ready to go LIVE?" & "Just your phone.", ZERO HASHTAGS) ----------
COPY_VARIANTS = [
    # --- 1–10 ---
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "No studio needed to start.",
        "card1_title": "SIMPLE SETUP",
        "card1_body": "No studio lights or big camera required. Just open your screen and begin.",
        "card2_title": "THIS SIMPLE",
        "card2_body": "Going LIVE starts with one tap and a calm, clear setup.",
        "caption": "Starting a LIVE session can be simple with a clean desk setup and just your phone.",
        "keywords": ["go live", "live setup", "creator desk", "mobile live", "minimal setup"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "That is all it takes.",
        "card1_title": "FAST START",
        "card1_body": "Set your phone down, check your angle, and you are ready.",
        "card2_title": "SMOOTH & EASY",
        "card2_body": "Going LIVE does not need a complex setup—keep it natural.",
        "caption": "Going LIVE stays effortless when you keep the setup clean and natural.",
        "keywords": ["phone live", "live setup", "creator desk", "clean setup", "start live"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Your desk is already enough.",
        "card1_title": "QUIET CORNER",
        "card1_body": "Find soft lighting, clear the surface, and keep your screen steady.",
        "card2_title": "NO CLUTTER",
        "card2_body": "Simple spaces help keep the entire session calm and focused.",
        "caption": "A quiet corner with soft light sets up a calm LIVE session from anywhere.",
        "keywords": ["evening live", "clean desk", "mobile studio", "minimal desk", "go live"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Zero heavy gear required.",
        "card1_title": "ONE SCREEN",
        "card1_body": "Clear a small spot on your desk and prop your device at eye level.",
        "card2_title": "CLEAN FRAME",
        "card2_body": "A tidy background does more for your video than expensive equipment.",
        "caption": "A tidy background and steady framing go a long way when going LIVE.",
        "keywords": ["simple live", "desk setup", "phone studio", "creator space", "live prep"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Keep the moment simple.",
        "card1_title": "CALM START",
        "card1_body": "No long speeches or complex checklists. Open up and stay present.",
        "card2_title": "ALL SET",
        "card2_body": "Everything you need to begin is already right in front of you.",
        "caption": "The best LIVE sessions often begin with the simplest possible setup.",
        "keywords": ["live session", "calm desk", "go live", "minimal creator", "easy start"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Built for quick sessions.",
        "card1_title": "LIGHT & READY",
        "card1_body": "Wipe your lens, steady your phone, and you are good to go.",
        "card2_title": "NO EXCUSES",
        "card2_body": "You do not need a studio desk to show up consistently.",
        "caption": "Wipe the lens, check the light, and let your phone handle the rest.",
        "keywords": ["mobile creator", "quick live", "phone setup", "desk vibe", "live tips"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "A clear space sets the mood.",
        "card1_title": "SOFT LIGHT",
        "card1_body": "Gentle evening light makes even a minimal desk look sharp.",
        "card2_title": "READY NOW",
        "card2_body": "Skip the overthinking and focus on keeping things steady.",
        "caption": "Gentle light and an uncluttered desk bring a polished look to any LIVE.",
        "keywords": ["soft lighting", "night desk", "live creator", "minimalist setup", "go live"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Steady frame, clean sound.",
        "card1_title": "ZERO CLUTTER",
        "card1_body": "Put away distractions so your session feels calm from second one.",
        "card2_title": "PURE FOCUS",
        "card2_body": "Less gear on the desk means fewer things to worry about.",
        "caption": "Fewer distractions on the desk make every LIVE session smoother to run.",
        "keywords": ["clean setup", "phone live", "desk minimal", "creator workflow", "live prep"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Start right where you are.",
        "card1_title": "EASY ANGLE",
        "card1_body": "Rest your phone securely and let the lighting do the work.",
        "card2_title": "ONE TAP",
        "card2_body": "Starting does not require waiting for the perfect setup day.",
        "caption": "You do not have to wait for a full studio upgrade to start going LIVE.",
        "keywords": ["go live", "start now", "creator desk", "minimal studio", "live setup"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "No ring light required.",
        "card1_title": "NATURAL LOOK",
        "card1_body": "Ambient room lighting keeps your frame clean and comfortable.",
        "card2_title": "STAY SIMPLE",
        "card2_body": "Consistency beats expensive equipment every single time.",
        "caption": "Natural ambient light and a steady phone create an easy, consistent look.",
        "keywords": ["ambient light", "phone creator", "live stream", "simple desk", "no gear"],
    },
    # --- 11–20 ---
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Keep your space calm.",
        "card1_title": "TIDY DESK",
        "card1_body": "A neat surface sets a clean tone before the session even starts.",
        "card2_title": "EFFORTLESS",
        "card2_body": "Simple preparation keeps everything relaxed and steady.",
        "caption": "A neat desk surface makes starting a LIVE session feel effortless.",
        "keywords": ["tidy desk", "live prep", "creator space", "go live", "calm setup"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Charge up and start.",
        "card1_title": "FULL BATTERY",
        "card1_body": "Top up your phone, clear your space, and keep your angle straight.",
        "card2_title": "READY TO GO",
        "card2_body": "No cables or tripods standing between you and your session.",
        "caption": "A charged phone and a quiet spot are enough to run a smooth session.",
        "keywords": ["phone live", "mobile studio", "quick setup", "creator desk", "live ready"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "No extra cables needed.",
        "card1_title": "CLEAN VIEW",
        "card1_body": "Clear the frame, check the brightness, and keep it minimal.",
        "card2_title": "SMOOTH FLOW",
        "card2_body": "A straightforward setup helps you stay relaxed the whole time.",
        "caption": "Keeping cables and clutter out of frame gives your LIVE a clean aesthetic.",
        "keywords": ["minimal view", "go live", "clean desk", "live session", "simple setup"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Anywhere can be a studio.",
        "card1_title": "POCKET STUDIO",
        "card1_body": "Turn any quiet corner into a clean space for your next session.",
        "card2_title": "LOW KEY",
        "card2_body": "Calm lighting and a steady screen look sharp in any room.",
        "caption": "Your phone turns any quiet corner into a clean, ready-to-use studio.",
        "keywords": ["pocket studio", "phone setup", "anywhere live", "minimalist desk", "creator"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Evening energy, clean setup.",
        "card1_title": "NIGHT MOOD",
        "card1_body": "Dim the overhead glare and let soft side light frame your desk.",
        "card2_title": "ALL IN PLACE",
        "card2_body": "A calm evening atmosphere makes starting feel easy.",
        "caption": "Soft side lighting sets the right tone for a calm evening LIVE session.",
        "keywords": ["evening desk", "night live", "soft light", "creator vibe", "go live"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Less setup, more presence.",
        "card1_title": "KEEP IT LIGHT",
        "card1_body": "Skip the bulky tripod when a steady desk prop works just fine.",
        "card2_title": "STAY CONSISTENT",
        "card2_body": "The easier the setup, the easier it is to keep showing up.",
        "caption": "Simple habits and minimal gear keep your LIVE routine easy to maintain.",
        "keywords": ["simple gear", "phone creator", "live routine", "desk setup", "minimal"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Set the frame and begin.",
        "card1_title": "STRAIGHT LINE",
        "card1_body": "Check your level, wipe the camera, and keep the background clean.",
        "card2_title": "CALM ENERGY",
        "card2_body": "No rush, no pressure—just a clean start from your desk.",
        "caption": "A straight angle and a clean background bring quiet confidence to your LIVE.",
        "keywords": ["clean frame", "go live", "desk aesthetic", "creator prep", "simple live"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Ready in under a minute.",
        "card1_title": "QUICK CHECK",
        "card1_body": "Clear notifications, check your light, and keep your screen steady.",
        "card2_title": "ZERO FRICTION",
        "card2_body": "When setup takes seconds, starting becomes second nature.",
        "caption": "Silence notifications and set your angle—going LIVE can take less than a minute.",
        "keywords": ["quick live", "phone tips", "live prep", "minimal desk", "creator setup"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Keep it neat and simple.",
        "card1_title": "NO EXTRAS",
        "card1_body": "You do not need ten accessories to create a clean visual tone.",
        "card2_title": "JUST START",
        "card2_body": "Open your screen and let the clean setup speak for itself.",
        "caption": "Clean visual tone comes from simplicity, not a desk full of accessories.",
        "keywords": ["no extras", "go live", "clean aesthetic", "creator desk", "minimalist"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Clean framing beats big gear.",
        "card1_title": "EYE LEVEL",
        "card1_body": "Raise your phone slightly for a balanced, natural desk view.",
        "card2_title": "REALISTIC",
        "card2_body": "Simple setups feel authentic and easy to repeat daily.",
        "caption": "Raising your phone to eye level instantly improves your LIVE framing.",
        "keywords": ["framing tips", "phone live", "eye level", "desk setup", "live creator"],
    },
    # --- 21–30 ---
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "A calm desk changes everything.",
        "card1_title": "CLEAR SPACE",
        "card1_body": "Move stray items out of sight for a crisp, distraction-free look.",
        "card2_title": "READY TO RUN",
        "card2_body": "A quiet room and steady surface are all you really need.",
        "caption": "Clearing stray items off your desk gives every LIVE a crisp, calm finish.",
        "keywords": ["clear desk", "go live", "minimal setup", "quiet room", "live prep"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "No complicated wiring.",
        "card1_title": "WIRELESS EASE",
        "card1_body": "Keep your desk open and uncluttered with zero extra cords.",
        "card2_title": "PURE SIMPLICITY",
        "card2_body": "Going LIVE works best when nothing slows you down.",
        "caption": "A wireless, cord-free phone setup keeps your desk open and stress-free.",
        "keywords": ["cord free", "phone studio", "minimalist desk", "easy live", "creator"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Simple lighting, sharp look.",
        "card1_title": "GLOW & BALANCE",
        "card1_body": "Soft backlighting separates your desk from the wall cleanly.",
        "card2_title": "STILLNESS",
        "card2_body": "Set your phone once and enjoy a steady, clean session.",
        "caption": "A touch of soft backlighting gives a minimal desk real depth on LIVE.",
        "keywords": ["backlighting", "desk glow", "go live", "evening setup", "creator space"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Good enough to begin today.",
        "card1_title": "NO WAITING",
        "card1_body": "Start with the screen you already have in your hand.",
        "card2_title": "LIGHTWEIGHT",
        "card2_body": "Upgrade gear later only if you ever actually need it.",
        "caption": "Start with the phone you already own and refine your space over time.",
        "keywords": ["start today", "phone creator", "live setup", "simple desk", "no pressure"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Quiet room, steady frame.",
        "card1_title": "SOUND CHECK",
        "card1_body": "Pick a calm spot away from noise so everything stays crisp.",
        "card2_title": "SMOOTH START",
        "card2_body": "A quiet room instantly makes a simple phone setup feel premium.",
        "caption": "A quiet room is the most underrated upgrade for any mobile LIVE setup.",
        "keywords": ["quiet spot", "sound check", "go live", "mobile studio", "desk vibe"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Minimal desk, maximum clarity.",
        "card1_title": "LESS NOISE",
        "card1_body": "Clean dark surfaces keep the entire frame looking sharp.",
        "card2_title": "EASY REPEAT",
        "card2_body": "Simple setups make it effortless to go LIVE again tomorrow.",
        "caption": "Dark, minimal desk surfaces keep every frame clean and easy on the eyes.",
        "keywords": ["dark desk", "minimal clarity", "phone live", "creator vibe", "live setup"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Focus on a clean start.",
        "card1_title": "OPEN SCREEN",
        "card1_body": "Check your framing once, relax, and let the session flow.",
        "card2_title": "NO OVERTHINKING",
        "card2_body": "The best routine is the one simple enough to do every evening.",
        "caption": "Check your frame once and skip the overthinking when you go LIVE.",
        "keywords": ["evening routine", "go live", "clean start", "desk aesthetic", "creator"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "No camera rig needed.",
        "card1_title": "ONE DEVICE",
        "card1_body": "Modern phone cameras already handle low light smoothly.",
        "card2_title": "STEADY BASE",
        "card2_body": "Lean it safely, keep it level, and you are good to go.",
        "caption": "Today's phones handle evening lighting well enough to skip a full camera rig.",
        "keywords": ["one device", "phone camera", "low light", "live prep", "minimal desk"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Make your setup effortless.",
        "card1_title": "SOFT FOCUS",
        "card1_body": "A softly lit background adds calm depth without extra props.",
        "card2_title": "ALL CLEAR",
        "card2_body": "Clean edges and balanced shadows make simple desks stand out.",
        "caption": "Balanced shadows and soft background light keep any LIVE desk looking refined.",
        "keywords": ["soft focus", "refined desk", "go live", "minimal creator", "night setup"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Simple tools work best.",
        "card1_title": "ZERO SETUP DRAMA",
        "card1_body": "No adapters, no extra lights, no tangled cords on your table.",
        "card2_title": "READY ANYTIME",
        "card2_body": "When the mood is right, you can be ready in moments.",
        "caption": "Simple tools keep your LIVE workflow fast, clean, and repeatable.",
        "keywords": ["simple tools", "phone live", "fast setup", "creator desk", "clean vibe"],
    },
    # --- 31–40 ---
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Set the tone quietly.",
        "card1_title": "SUBTLE GLOW",
        "card1_body": "A single desk lamp is enough to shape a clean evening frame.",
        "card2_title": "CALM PACE",
        "card2_body": "Slow down, clear the surface, and keep your setup intentional.",
        "caption": "One soft desk lamp can turn a simple table into a calm evening LIVE space.",
        "keywords": ["desk lamp", "subtle glow", "go live", "evening desk", "minimalist"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Built for clean moments.",
        "card1_title": "CLEAR LENS",
        "card1_body": "A quick wipe of the lens makes the biggest instant difference.",
        "card2_title": "CRISP FRAME",
        "card2_body": "Small habits elevate a phone setup with zero extra cost.",
        "caption": "A quick wipe of your phone lens instantly sharpens your entire LIVE frame.",
        "keywords": ["clear lens", "phone tips", "crisp frame", "live setup", "creator habits"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Clean space, clear mind.",
        "card1_title": "NO DISTRACTIONS",
        "card1_body": "Keep your phone focused and your desk clear before starting.",
        "card2_title": "SMOOTH EVENING",
        "card2_body": "Everything stays calm when your environment is organized.",
        "caption": "An organized desk keeps both your frame and your evening calm.",
        "keywords": ["organized desk", "go live", "calm evening", "minimal setup", "live prep"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "No studio lease required.",
        "card1_title": "HOME DESK",
        "card1_body": "Your everyday desk already has everything a clean LIVE needs.",
        "card2_title": "EASY START",
        "card2_body": "Place your phone, dim the glare, and keep it natural.",
        "caption": "Your everyday home desk is more than enough for a clean LIVE session.",
        "keywords": ["home desk", "phone live", "easy start", "minimal studio", "creator"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Minimal gear, calm style.",
        "card1_title": "CLEAN EDGES",
        "card1_body": "Keep the corners of your frame uncluttered for a polished look.",
        "card2_title": "EFFORTLESSLY SET",
        "card2_body": "A neat setup looks intentional without trying too hard.",
        "caption": "Keeping the edges of your frame uncluttered creates an effortless look.",
        "keywords": ["clean edges", "go live", "polished desk", "minimal vibe", "live creator"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Steady, quiet, ready.",
        "card1_title": "SOLID REST",
        "card1_body": "Make sure your phone sits firmly so the frame never wobbles.",
        "card2_title": "NO RUSH",
        "card2_body": "Take five seconds to line it up, then relax.",
        "caption": "A steady phone and five seconds of framing make every LIVE feel composed.",
        "keywords": ["steady frame", "phone setup", "calm live", "desk minimal", "creator tips"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Keep the background quiet.",
        "card1_title": "SOFT DEPTH",
        "card1_body": "Step a foot back from the wall for a cleaner, deeper look.",
        "card2_title": "SIMPLE POLISH",
        "card2_body": "Small spacing tweaks make even dark rooms feel refined.",
        "caption": "A little space behind your desk adds natural depth to your LIVE frame.",
        "keywords": ["desk depth", "go live", "clean background", "evening vibe", "minimal"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Keep your workflow light.",
        "card1_title": "LIGHTWEIGHT",
        "card1_body": "No heavy software or complicated gear to configure first.",
        "card2_title": "ALL IN ONE",
        "card2_body": "Camera, mic, and screen—all resting right on your desk.",
        "caption": "With camera, mic, and screen in one device, your setup stays completely light.",
        "keywords": ["all in one", "phone creator", "light workflow", "live setup", "desk"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Balanced light is enough.",
        "card1_title": "NO HARSH GLARE",
        "card1_body": "Angle away from bright overhead bulbs for softer contrast.",
        "card2_title": "QUIET LOOK",
        "card2_body": "Even, calm lighting makes your desk feel like a studio.",
        "caption": "Avoiding harsh overhead glare instantly gives your LIVE a calmer contrast.",
        "keywords": ["balanced light", "go live", "soft contrast", "night desk", "creator"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Ready from any corner.",
        "card1_title": "FLEXIBLE",
        "card1_body": "Move to whichever corner has the quietest background tonight.",
        "card2_title": "SIMPLE HABIT",
        "card2_body": "Portability makes staying consistent genuinely easy.",
        "caption": "A phone setup lets you pick the quietest corner of your room every time.",
        "keywords": ["portable setup", "phone live", "quiet corner", "flexible desk", "live"],
    },
    # --- 41–50 ---
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Start clean tonight.",
        "card1_title": "EVENING CALM",
        "card1_body": "Lower the room lights, clear your desk, and check your screen.",
        "card2_title": "SMOOTH EVENING",
        "card2_body": "A minimal space keeps the entire session steady and relaxed.",
        "caption": "Lowering the lights and clearing the desk sets up a smooth evening LIVE.",
        "keywords": ["evening calm", "go live", "night setup", "minimal desk", "creator vibe"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Nothing extra in the way.",
        "card1_title": "OPEN DESK",
        "card1_body": "Leave only the essentials on the surface for a clean frame.",
        "card2_title": "ZERO CLUTTER",
        "card2_body": "Less stuff around you means a calmer, sharper presentation.",
        "caption": "Keeping only essentials on the desk gives your phone frame a clean finish.",
        "keywords": ["open desk", "essentials only", "phone live", "minimalist", "live prep"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "A sharp start takes seconds.",
        "card1_title": "QUICK SETUP",
        "card1_body": "Check light, check angle, and you are completely set.",
        "card2_title": "READY TO GO",
        "card2_body": "Simple preparation keeps things smooth from start to finish.",
        "caption": "Checking your light and angle takes seconds and keeps your LIVE sharp.",
        "keywords": ["quick setup", "go live", "sharp frame", "desk prep", "creator"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Simple setups last longer.",
        "card1_title": "EASY TO REPEAT",
        "card1_body": "When nothing feels heavy, going LIVE becomes an easy habit.",
        "card2_title": "CONSISTENT",
        "card2_body": "Clean, repeatable setups beat one-off studio productions.",
        "caption": "Easy, repeatable phone setups are the secret to staying consistent.",
        "keywords": ["repeatable setup", "phone live", "consistency", "minimal desk", "live"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Quiet light, clean desk.",
        "card1_title": "MINIMAL TONE",
        "card1_body": "Muted colors and soft light give your desk a timeless look.",
        "card2_title": "ALL SET",
        "card2_body": "Calm surfaces keep your entire frame balanced and clear.",
        "caption": "Muted tones and soft lighting bring a timeless look to a simple LIVE desk.",
        "keywords": ["muted tones", "go live", "timeless desk", "soft light", "creator space"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "No heavy lights required.",
        "card1_title": "AMBIENT FIRST",
        "card1_body": "Use the light already in your room before buying anything new.",
        "card2_title": "CLEAN & EASY",
        "card2_body": "Subtle room light looks natural and feels completely calm.",
        "caption": "Using your room's existing ambient light keeps your LIVE setup natural.",
        "keywords": ["ambient first", "phone setup", "natural light", "minimal desk", "live"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Keep the frame uncluttered.",
        "card1_title": "CLEAN LINES",
        "card1_body": "Straight angles and clear space make every frame look crisp.",
        "card2_title": "CALM & READY",
        "card2_body": "No extra noise—just a clean, steady setup waiting to start.",
        "caption": "Straight angles and uncluttered space make any desk ready to go LIVE.",
        "keywords": ["clean lines", "go live", "crisp frame", "minimalist desk", "evening"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Clean, calm, uncomplicated.",
        "card1_title": "ONE TAP AWAY",
        "card1_body": "Prop your phone securely and let the clean space frame it.",
        "card2_title": "EFFORTLESS",
        "card2_body": "Going LIVE does not have to feel like a big production.",
        "caption": "Going LIVE does not need a big production—just a clean, steady phone.",
        "keywords": ["one tap", "phone live", "effortless", "clean space", "creator setup"],
    },
    {
        "hook": "Ready to go LIVE?",
        "hook_sub": "Let simplicity lead the frame.",
        "card1_title": "PURE MINIMAL",
        "card1_body": "Clear the table, soften the glow, and keep your screen steady.",
        "card2_title": "READY NOW",
        "card2_body": "Calm preparation makes every session smoother from the start.",
        "caption": "Letting simplicity lead your desk setup keeps every LIVE calm and steady.",
        "keywords": ["pure minimal", "go live", "desk glow", "steady screen", "live prep"],
    },
    {
        "hook": "Just your phone.",
        "hook_sub": "Everything else is optional.",
        "card1_title": "CORE ESSENTIALS",
        "card1_body": "A charged phone, a quiet corner, and soft light cover it all.",
        "card2_title": "SIMPLE FINISH",
        "card2_body": "Focus on showing up cleanly instead of chasing extra gear.",
        "caption": "A charged phone, a quiet corner, and soft light—everything else is optional.",
        "keywords": ["core essentials", "phone live", "quiet corner", "soft light", "minimal"],
    },
]

# Rotating arrow-only geometry styles (strictly NO words near the arrow)
ARROW_STYLES = ["solid_sleek", "double_chevron", "outlined_bold", "curved_minimal"]


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def strip_engagement_sentences(text: str) -> str:
    """Strictly removes any sentence containing engagement-bait words."""
    banned = re.compile(
        r"\b(follow|follows|following|like|likes|comment|comments|commenting|"
        r"share|shares|sharing|subscribe|repost|save|tag|drop your)\b",
        re.IGNORECASE,
    )
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = [s.strip() for s in sentences if s.strip() and not banned.search(s)]
    return " ".join(kept).strip()


def load_fonts():
    try:
        bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        reg = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        return {
            "hook": ImageFont.truetype(bold, 96),
            "sub": ImageFont.truetype(reg, 44),
            "card_title": ImageFont.truetype(bold, 58),
            "card_body": ImageFont.truetype(reg, 40),
        }
    except OSError:
        f = ImageFont.load_default()
        return {k: f for k in ("hook", "sub", "card_title", "card_body")}


def apply_gradient_scrim(bg: Image.Image, base_rgb: tuple[int, int, int], max_alpha: int = 155) -> Image.Image:
    """Darker behind text, lighter at edges so the desk surface stays clearly visible."""
    scrim = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    br, bg_c, bb = base_rgb
    for y in range(HEIGHT):
        t = y / HEIGHT
        alpha = int(max_alpha * (0.35 + 0.55 * (1.0 - abs(t - 0.42) * 1.4)))
        alpha = max(30, min(max_alpha, alpha))
        draw.line([(0, y), (WIDTH, y)], fill=(br, bg_c, bb, alpha))
    return Image.alpha_composite(bg, scrim)


def render_fallback_bg(base_rgb, accent_rgb) -> Image.Image:
    base = Image.new("RGB", (WIDTH, HEIGHT), base_rgb)
    draw = ImageDraw.Draw(base)
    br, bg, bb = base_rgb
    r, g, b = accent_rgb
    for y in range(HEIGHT):
        ratio = y / HEIGHT
        glow = max(0.0, 1.0 - abs(ratio - 0.38) * 1.5)
        draw.line(
            [(0, y), (WIDTH, y)],
            fill=(
                min(255, int(br + r * 0.28 * glow)),
                min(255, int(bg + g * 0.28 * glow)),
                min(255, int(bb + b * 0.32 * glow)),
            ),
        )
    orb = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb)
    od.ellipse([WIDTH // 2 - 420, 260, WIDTH // 2 + 420, 1100], fill=accent_rgb + (55,))
    orb = orb.filter(ImageFilter.GaussianBlur(120))
    return Image.alpha_composite(base.convert("RGBA"), orb)


def generate_desk_background(variant: dict, out_path: Path, rng: random.Random) -> Image.Image:
    # 0. Use local real desk photos first if present in assets/desks/
    if DESKS_DIR.exists():
        local_imgs = [p for p in DESKS_DIR.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
        if local_imgs:
            chosen = rng.choice(local_imgs)
            print(f"Using local desk photo: {chosen}")
            return Image.open(chosen).convert("RGBA").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)

    # 1. Primary: Gemini API (Nano Banana)
    try:
        resp = client.models.generate_content(
            model="gemini-nano-banana-3",
            contents=variant["prompt"],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
            ),
        )
        for part in resp.candidates[0].content.parts:
            if part.inline_data and part.inline_data.data:
                out_path.write_bytes(part.inline_data.data)
                print(f"Generated Gemini (Nano Banana) desk photo: {variant['name']}")
                return Image.open(out_path).convert("RGBA").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        raise ValueError("No image data returned by Gemini")
    except Exception as e:
        print(f"[WARNING] Gemini image generation failed ({type(e).__name__}: {e}). Trying Pollinations.ai...")

    # 2. Automatic backup: Free Pollinations.ai (no API key required)
    try:
        encoded = quote(variant["prompt"])
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=432&height=768&nologo=true"
        r = requests.get(url, timeout=90)
        r.raise_for_status()
        out_path.write_bytes(r.content)
        print(f"Generated Pollinations.ai desk photo: {variant['name']}")
        img = Image.open(out_path).convert("RGBA")
        # Crop bottom 10% to guarantee any Pollinations watermark/logo is completely removed
        img = img.crop((0, 0, img.width, int(img.height * 0.90)))
        return img.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    except Exception as e:
        print(f"[WARNING] Pollinations.ai failed ({type(e).__name__}: {e}). Using studio gradient fallback.")

    # 3. Last-resort studio gradient fallback
    base_rgb = hex_to_rgb(variant["bg"])
    accent_rgb = hex_to_rgb(variant["accent"])
    return render_fallback_bg(base_rgb, accent_rgb)


def draw_shadow_text(draw, xy, text, font, fill, anchor="ma", align="center", spacing=14):
    x, y = xy
    draw.multiline_text((x + 4, y + 6), text, fill=(0, 0, 0, 180), font=font, spacing=spacing, anchor=anchor, align=align)
    draw.multiline_text((x, y), text, fill=fill, font=font, spacing=spacing, anchor=anchor, align=align)


def draw_arrow_only(img: Image.Image, style: str, color: tuple[int, int, int, int]) -> Image.Image:
    """Draws a crisp, anti-aliased, softly glowing downward-left arrow with NO words."""
    scale = 4  # 4x supersampling for silky-smooth edges
    w, h = 520 * scale, 520 * scale
    offset_x, offset_y = 60, 1080

    def render_shape(layer_color, extra_width=0):
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        if style == "solid_sleek":
            p0, p1, p2 = (340, 80), (260, 210), (135, 340)
            pts = []
            for i in range(41):
                t = i / 40.0
                x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
                y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
                pts.append((x * scale, y * scale))
            lw = (18 + extra_width) * scale
            d.line(pts, fill=layer_color, width=lw, joint="curve")
            r = lw // 2
            sx, sy = pts[0]
            d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=layer_color)
            ex, ey = pts[-1]
            d.polygon([
                (ex - 16 * scale, ey + 16 * scale),
                (ex + 54 * scale, ey + 2 * scale),
                (ex + 18 * scale, ey - 10 * scale),
                (ex + 2 * scale, ey - 54 * scale),
            ], fill=layer_color)

        elif style == "double_chevron":
            lw = (18 + extra_width) * scale
            for i, dy in enumerate((0, 72)):
                alpha_scale = 0.55 if i == 0 else 1.0
                c = (layer_color[0], layer_color[1], layer_color[2], int(layer_color[3] * alpha_scale))
                cx, cy = 225 * scale, (215 + dy) * scale
                pts = [
                    (cx - 64 * scale, cy - 38 * scale),
                    (cx, cy + 28 * scale),
                    (cx + 64 * scale, cy - 38 * scale),
                ]
                d.line(pts, fill=c, width=lw, joint="curve")
                r = lw // 2
                for px, py in pts:
                    d.ellipse([px - r, py - r, px + r, py + r], fill=c)

        elif style == "outlined_bold":
            p0, p1 = (325, 100), (140, 330)
            lw = (20 + extra_width) * scale
            d.line([(p0[0] * scale, p0[1] * scale), (p1[0] * scale, p1[1] * scale)], fill=layer_color, width=lw)
            ex, ey = p1[0] * scale, p1[1] * scale
            d.polygon([
                (ex - 14 * scale, ey + 18 * scale),
                (ex + 58 * scale, ey + 4 * scale),
                (ex + 14 * scale, ey - 58 * scale),
            ], fill=layer_color)

        else:  # curved_minimal
            p0, p1, p2 = (365, 90), (305, 240), (140, 335)
            pts = []
            for i in range(41):
                t = i / 40.0
                x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
                y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
                pts.append((x * scale, y * scale))
            lw = (16 + extra_width) * scale
            d.line(pts, fill=layer_color, width=lw, joint="curve")
            ex, ey = pts[-1]
            d.polygon([
                (ex - 16 * scale, ey + 12 * scale),
                (ex + 58 * scale, ey + 12 * scale),
                (ex + 16 * scale, ey - 10 * scale),
                (ex + 8 * scale, ey - 56 * scale),
            ], fill=layer_color)

        return layer

    glow = render_shape((color[0], color[1], color[2], 120), extra_width=10)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=18 * scale))
    glow = glow.resize((520, 520), Image.Resampling.LANCZOS)

    core_color = (
        min(255, color[0] + 35),
        min(255, color[1] + 35),
        min(255, color[2] + 35),
        255,
    )
    core = render_shape(core_color, extra_width=0)
    core = core.resize((520, 520), Image.Resampling.LANCZOS)

    img.alpha_composite(glow, dest=(offset_x, offset_y))
    img.alpha_composite(core, dest=(offset_x, offset_y))
    return img


def build_segment_image(
    bg_img: Image.Image,
    variant: dict,
    copy: dict,
    seg_idx: int,
    arrow_style: str,
) -> Path:
    base_rgb = hex_to_rgb(variant["bg"])
    card_rgb = hex_to_rgb(variant["card"])
    accent_rgb = hex_to_rgb(variant["accent"])
    accent2_rgb = hex_to_rgb(variant["accent2"])

    img = apply_gradient_scrim(bg_img.copy(), base_rgb, max_alpha=155)
    draw = ImageDraw.Draw(img)
    fonts = load_fonts()

    # Subtle top progress bar
    progress_w = int(WIDTH * ((seg_idx + 1) / len(SEG_DURATIONS)))
    draw.rectangle([0, 0, WIDTH, 10], fill=(255, 255, 255, 35))
    draw.rectangle([0, 0, progress_w, 10], fill=accent_rgb + (255,))

    if seg_idx == 0:
        # Clean, bold shadowed hook headline (no top pill badge)
        hook_wrapped = "\n".join(textwrap.wrap(copy["hook"], width=12))
        draw_shadow_text(draw, (WIDTH // 2, 390), hook_wrapped, fonts["hook"], (255, 255, 255))
        hb = draw.multiline_textbbox((WIDTH // 2, 390), hook_wrapped, font=fonts["hook"], spacing=14, anchor="ma", align="center")
        draw.rounded_rectangle([WIDTH // 2 - 100, hb[3] + 38, WIDTH // 2 + 100, hb[3] + 48], radius=5, fill=accent_rgb + (255,))
        draw_shadow_text(draw, (WIDTH // 2, hb[3] + 95), copy["hook_sub"], fonts["sub"], accent2_rgb)

    elif seg_idx in (1, 2):
        title = copy["card1_title"] if seg_idx == 1 else copy["card2_title"]
        body = copy["card1_body"] if seg_idx == 1 else copy["card2_body"]
        card_box = [95, 650, WIDTH - 95, 1130]
        draw.rounded_rectangle(card_box, radius=32, fill=card_rgb + (205,), outline=accent_rgb + (200,), width=3)
        draw.rounded_rectangle([card_box[0] + 28, card_box[1] + 54, card_box[0] + 38, card_box[3] - 54], radius=5, fill=accent_rgb + (255,))
        draw.text((WIDTH // 2 + 10, 755), title, fill=accent_rgb, font=fonts["card_title"], anchor="mm")
        body_wrapped = "\n".join(textwrap.wrap(body, width=25))
        draw_shadow_text(draw, (WIDTH // 2 + 10, 860), body_wrapped, fonts["card_body"], (255, 255, 255))

    else:
        # Segment 4: Crisp glowing arrow ONLY pointing toward bottom-left corner
        img = draw_arrow_only(img, arrow_style, accent_rgb + (255,))

    out_path = OUT_DIR / f"seg_{seg_idx:02d}.png"
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def pick_audio_track() -> Path | None:
    if not SOUNDS_DIR.exists():
        return None
    tracks = list(SOUNDS_DIR.glob("*.mp3"))
    return random.choice(tracks) if tracks else None


def compile_39s_video(segments: list[Path], out_mp4: Path) -> Path:
    xfade_styles = ["fade", "slideleft", "smoothleft"]
    inputs = []
    filter_parts = []

    for i, (seg_path, dur) in enumerate(zip(segments, SEG_DURATIONS)):
        frames = int(round(dur * FPS))
        zoom_step = round(0.08 / max(1, frames), 6)
        inputs += ["-loop", "1", "-t", str(dur), "-i", str(seg_path.resolve())]
        filter_parts.append(
            f"[{i}:v]scale=1200:-1,"
            f"zoompan=z='min(zoom+{zoom_step},1.08)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"setsar=1,format=yuv420p[v{i}]"
        )

    prev = "v0"
    running_offset = SEG_DURATIONS[0]
    for i in range(1, len(segments)):
        offset = round(running_offset - TRANSITION_DUR, 2)
        trans = xfade_styles[(i - 1) % len(xfade_styles)]
        out_label = f"xf{i}"
        filter_parts.append(
            f"[{prev}][v{i}]xfade=transition={trans}:duration={TRANSITION_DUR}:offset={offset}[{out_label}]"
        )
        prev = out_label
        running_offset = offset + SEG_DURATIONS[i]

    audio = pick_audio_track()
    audio_idx = len(segments)
    cmd = ["ffmpeg", "-y", *inputs]
    if audio:
        cmd += ["-stream_loop", "-1", "-i", str(audio)]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]

    cmd += [
        "-filter_complex", ";".join(filter_parts),
        "-map", f"[{prev}]",
        "-map", f"{audio_idx}:a",
        "-t", str(TOTAL_DURATION),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return out_mp4


def upload_release_asset(file_path: Path) -> str:
    subprocess.run(
        ["gh", "release", "create", "live-drafts", "--title", "Evening LIVE Drafts", "--notes", "Auto-generated 39s drafts"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["gh", "release", "upload", "live-drafts", str(file_path), "--clobber"],
        check=True,
    )
    repo = os.environ["GITHUB_REPOSITORY"]
    return f"https://github.com/{repo}/releases/download/live-drafts/{file_path.name}"


def send_draft_webhook(video_path: Path, copy: dict, variant_name: str):
    clean_caption = strip_engagement_sentences(copy["caption"]).replace("#", "").strip()
    clean_keywords = [kw.replace("#", "").strip() for kw in copy["keywords"] if kw.strip()]
    keywords_str = ", ".join(clean_keywords)
    full_caption = f"{clean_caption}\n\n{keywords_str}" if keywords_str else clean_caption

    video_url = upload_release_asset(video_path)
    print(f"Uploaded 39s draft URL: {video_url}")

    resp = requests.post(
        POST_WEBHOOK_URL,
        json={
            "topic": f"LIVE Promo ({variant_name})",
            "caption": full_caption,
            "keywords": clean_keywords,
            "is_aigc": "false",
            "post_mode": POST_MODE,  # Routes strictly to draft
            "video_url": video_url,
        },
        timeout=60,
    )
    resp.raise_for_status()
    print(f"Sent to webhook ({resp.status_code}) [mode={POST_MODE}]: {variant_name}")


if __name__ == "__main__":
    # Deterministic per-slot seed so 9:30 PM, 10:00 PM, 10:30 PM, 11:00 PM, and 11:30 PM WAT always differ
    slot_seed = int(NOW_WAT.strftime("%Y%m%d%H%M"))
    rng = random.Random(slot_seed)
    variant = rng.choice(DESK_VARIANTS)
    copy = rng.choice(COPY_VARIANTS)
    arrow_style = rng.choice(ARROW_STYLES)

    print(f"[{NOW_WAT.isoformat()}] Building 39s LIVE promo draft: {variant['name']} | arrow={arrow_style}")
    bg_path = OUT_DIR / "bg_raw.png"
    bg_img = generate_desk_background(variant, bg_path, rng)

    seg_paths = [
        build_segment_image(bg_img, variant, copy, i, arrow_style)
        for i in range(len(SEG_DURATIONS))
    ]

    output_mp4 = OUT_DIR / f"live_promo_{NOW_WAT.strftime('%Y%m%d_%H%M')}.mp4"
    compile_39s_video(seg_paths, output_mp4)
    send_draft_webhook(output_mp4, copy, variant["name"])
