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
BACKGROUNDS_DIR = Path("assets/desks")  # Optional: drop real 9:16 phone/studio photos here
HISTORY_FILE = Path("used_designs.json")

WIDTH, HEIGHT = 1080, 1920
FPS = 30
TOTAL_DURATION = 15.0  # Exact 15-second video

# 4 segments: 3 overlaps of 0.25s = 0.75s -> raw sum = 15.75s -> final = 15.0s
TRANSITION_DUR = 0.25
SEG_DURATIONS = [
    3.5,   # 0.0 - 3.5s   : Instant hook + LIVE badge
    4.0,   # 3.25 - 7.25s : Simple setup card
    4.25,  # 7.0 - 11.25s : Value / ease card
    4.0,   # 11.0 - 15.0s : Clean arrow CTA pointing down-left
]

WAT = timezone(timedelta(hours=1))
NOW_WAT = datetime.now(WAT)

client = genai.Client(api_key=GEMINI_API_KEY)

# ---------- STREAMING STUDIO ENVIRONMENTS (PHONE ONLY) ----------
STUDIO_ENVIRONMENTS = [
    ("acoustic_studio",   "modern acoustic-panel streaming studio with dual monitors softly blurred behind"),
    ("city_window",       "minimalist dark-wood creator desk next to a window with city lights bokeh at night"),
    ("cozy_corner",       "cozy bedroom streaming corner with warm shelf LEDs softly out of focus"),
    ("industrial_loft",   "sleek industrial loft studio with brick wall and soft overhead track lighting"),
    ("podcast_nook",      "compact home streaming nook with boom-arm mic and glowing ring light in the distance"),
    ("scandi_desk",       "clean minimalist oak desk setup with potted plants and soft ambient evening light"),
    ("neon_panels",       "moody modern creator room with geometric wall LED panels softly blurred"),
    ("rooftop_studio",    "late-night balcony desk overlooking soft glowing skyline lights"),
]

PHONE_ANGLES = [
    ("angled_left",   "sleek black smartphone angled slightly left in the center foreground showing a clean live camera view"),
    ("tilted_right",  "modern frameless black smartphone tilted right resting on a minimalist dark stand"),
    ("floating_mid",  "sleek matte-black smartphone floating cleanly upright in the center of the frame"),
    ("low_angle",     "modern black smartphone viewed from a crisp low-angle close-up on a dark matte desk"),
    ("centered_flat", "minimalist black smartphone positioned cleanly at eye level in the center foreground"),
    ("angled_stand",  "sleek black smartphone mounted on a slim dark desk stand slightly off-center"),
]

LIGHTING_THEMES = [
    ("amber_teal",     "#070D14", "#101B26", "#FFC400", "#FFE58F", "#FF2D55", "warm amber and cool teal rim lighting"),
    ("purple_cyan",    "#0A0817", "#15122B", "#00EBFF", "#CFFAFE", "#B446FF", "deep violet and electric cyan neon glow"),
    ("crimson_ice",    "#0D090B", "#1A1216", "#FFDC46", "#FEF3C7", "#FF324B", "subtle crimson backlight with crisp ice-white key light"),
    ("emerald_gold",   "#071310", "#10241F", "#FFD75A", "#ECFDF5", "#00DC8C", "rich emerald ambient strips with warm gold bokeh"),
    ("sunset_indigo",  "#0E0B1A", "#19132E", "#FFB43C", "#FEF08A", "#FF5F82", "warm sunset orange and deep indigo shadows"),
    ("silver_cobalt",  "#0A0E17", "#141C2B", "#6ED2FF", "#E0F2FE", "#4678FF", "cool silver studio light with cobalt blue accent LEDs"),
    ("platinum_glow",  "#0B0C0E", "#16181D", "#E5E7EB", "#FFFFFF", "#FF3B5C", "soft diffused platinum overhead studio light"),
    ("teal_studio",    "#061318", "#0F242D", "#2DD4BF", "#F0FDFA", "#FF2D55", "clean teal indirect desk lamp glow"),
]

LAYOUT_STYLES = [
    {"name": "top_center_rounded", "badge_pos": "top_center", "hook_y": 390, "card_y": 650, "arrow_style": "solid_sleek"},
    {"name": "top_left_sleek",     "badge_pos": "top_left",   "hook_y": 360, "card_y": 690, "arrow_style": "double_chevron"},
    {"name": "top_center_high",    "badge_pos": "top_center", "hook_y": 330, "card_y": 620, "arrow_style": "outlined_bold"},
    {"name": "top_left_low",       "badge_pos": "top_left",   "hook_y": 420, "card_y": 670, "arrow_style": "curved_minimal"},
]

# ---------- NEW BENEFIT-FOCUSED COPY VARIANTS (NO "Ready to go LIVE?", ZERO HASHTAGS) ----------
COPY_VARIANTS = [
    {
        "hook": "Go LIVE Easily",
        "hook_sub": "No studio gear needed to start.",
        "card1_title": "SIMPLE SETUP",
        "card1_body": "Open your screen, prop your phone, and you are ready to stream.",
        "card2_title": "THIS SIMPLE",
        "card2_body": "Going LIVE starts with one tap and a clean, steady frame.",
        "caption": "Going LIVE easily starts with a clean streaming desk and just your phone.",
        "keywords": ["go live", "mobile live", "streaming setup", "creator desk", "easy live"],
    },
    {
        "hook": "Stream in Seconds",
        "hook_sub": "Just your phone and a clean spot.",
        "card1_title": "FAST START",
        "card1_body": "Set your phone down, check your light, and hit LIVE.",
        "card2_title": "NO CLUTTER",
        "card2_body": "Skip the complex gear and keep your session smooth.",
        "caption": "Stream in seconds with a clean phone setup and soft studio lighting.",
        "keywords": ["stream easily", "phone live", "creator setup", "go live", "live desk"],
    },
    {
        "hook": "Your Phone Is Enough",
        "hook_sub": "Everything else is optional.",
        "card1_title": "ONE DEVICE",
        "card1_body": "Camera, mic, and screen all rest neatly on your desk.",
        "card2_title": "PURE FOCUS",
        "card2_body": "Less gear means a calmer, faster start every evening.",
        "caption": "Your phone is more than enough to run a clean, steady LIVE session.",
        "keywords": ["phone studio", "mobile creator", "go live", "simple streaming", "desk vibe"],
    },
    {
        "hook": "One Tap to Go LIVE",
        "hook_sub": "Built for quick, clean sessions.",
        "card1_title": "ZERO FRICTION",
        "card1_body": "Wipe your lens, check your angle, and you are on air.",
        "card2_title": "EFFORTLESS",
        "card2_body": "Simple setups make it easy to show up consistently.",
        "caption": "A clean angle and soft light put your next LIVE just one tap away.",
        "keywords": ["one tap live", "go live", "clean setup", "streaming desk", "mobile live"],
    },
    {
        "hook": "Streaming Made Simple",
        "hook_sub": "Start right where you are.",
        "card1_title": "CLEAN FRAME",
        "card1_body": "Soft background lighting gives any phone setup a crisp look.",
        "card2_title": "ALL SET",
        "card2_body": "No heavy rigs required—just keep it calm and steady.",
        "caption": "Streaming stays simple when you let soft lighting and your phone do the work.",
        "keywords": ["streaming made simple", "creator desk", "go live", "phone setup", "evening live"],
    },
    {
        "hook": "Start Your First LIVE",
        "hook_sub": "Quiet desk, clear view, ready.",
        "card1_title": "EASY ANGLE",
        "card1_body": "Raise your phone slightly for a balanced, natural frame.",
        "card2_title": "SMOOTH FLOW",
        "card2_body": "Calm preparation makes every session feel natural.",
        "caption": "Starting your first LIVE feels easy with a neat desk and steady phone.",
        "keywords": ["first live", "start live", "mobile streaming", "minimal desk", "creator"],
    },
    {
        "hook": "Go LIVE Right Now",
        "hook_sub": "No waiting for perfect gear.",
        "card1_title": "READY ANYTIME",
        "card1_body": "Turn any quiet corner into a clean streaming space.",
        "card2_title": "CONSISTENT",
        "card2_body": "Light, repeatable setups beat big productions every time.",
        "caption": "You do not need a full studio upgrade to go LIVE with confidence.",
        "keywords": ["go live now", "pocket studio", "phone live", "creator space", "simple live"],
    },
    {
        "hook": "Simple Mobile Streaming",
        "hook_sub": "Charge up, frame it, begin.",
        "card1_title": "WIRELESS EASE",
        "card1_body": "No tangled cables or tripods crowding your workspace.",
        "card2_title": "CRISP LOOK",
        "card2_body": "Subtle backlighting gives a clean phone frame real depth.",
        "caption": "Simple mobile streaming looks sharp when you keep the frame uncluttered.",
        "keywords": ["mobile streaming", "clean frame", "desk glow", "go live", "phone creator"],
    },
]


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


def pick_unique_design() -> dict:
    """Picks an unused combination of environment, phone angle, lighting, layout, and copy."""
    used = set()
    if HISTORY_FILE.exists():
        try:
            used = set(json.loads(HISTORY_FILE.read_text()))
        except Exception:
            used = set()

    all_combos = [
        (e, p, l, s, c)
        for e in range(len(STUDIO_ENVIRONMENTS))
        for p in range(len(PHONE_ANGLES))
        for l in range(len(LIGHTING_THEMES))
        for s in range(len(LAYOUT_STYLES))
        for c in range(len(COPY_VARIANTS))
    ]

    available = [combo for combo in all_combos if "-".join(map(str, combo)) not in used]
    if not available:
        used.clear()
        available = all_combos

    # Seed with current timestamp + system randomness
    rng = random.Random(int(NOW_WAT.strftime("%Y%m%d%H%M%S")))
    e, p, l, s, c = rng.choice(available)
    combo_id = f"{e}-{p}-{l}-{s}-{c}"
    used.add(combo_id)
    HISTORY_FILE.write_text(json.dumps(sorted(used), indent=2))

    env_key, env_desc = STUDIO_ENVIRONMENTS[e]
    phone_key, phone_desc = PHONE_ANGLES[p]
    l_key, bg, card, accent, accent2, badge, l_desc = LIGHTING_THEMES[l]
    layout = LAYOUT_STYLES[s]
    copy = COPY_VARIANTS[c]

    prompt = (
        f"Vertical 9:16 photorealistic photography, {phone_desc}, "
        f"set in a softly blurred {env_desc}, illuminated by {l_desc}. "
        f"Ultra sharp focus on the smartphone, shallow depth of field, high-end creator studio aesthetic. "
        f"Bottom-left corner is clean and uncluttered. "
        f"NO hands, NO people, NO faces, NO text, NO letters, NO numbers, NO watermarks, NO logos."
    )

    return {
        "combo_id": combo_id,
        "name": f"{env_key}__{phone_key}__{l_key}",
        "bg": bg,
        "card": card,
        "accent": accent,
        "accent2": accent2,
        "badge": badge,
        "prompt": prompt,
        "layout": layout,
        "copy": copy,
    }


def load_fonts():
    try:
        bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        reg = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        return {
            "hook": ImageFont.truetype(bold, 92),
            "sub": ImageFont.truetype(reg, 42),
            "badge": ImageFont.truetype(bold, 38),
            "card_title": ImageFont.truetype(bold, 56),
            "card_body": ImageFont.truetype(reg, 40),
        }
    except OSError:
        f = ImageFont.load_default()
        return {k: f for k in ("hook", "sub", "badge", "card_title", "card_body")}


def apply_gradient_scrim(bg: Image.Image, base_rgb: tuple[int, int, int], max_alpha: int = 145) -> Image.Image:
    scrim = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    br, bg_c, bb = base_rgb
    for y in range(HEIGHT):
        t = y / HEIGHT
        alpha = int(max_alpha * (0.30 + 0.55 * (1.0 - abs(t - 0.42) * 1.4)))
        alpha = max(25, min(max_alpha, alpha))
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
    od.ellipse([WIDTH // 2 - 420, 260, WIDTH // 2 + 420, 1100], fill=accent_rgb + (60,))
    orb = orb.filter(ImageFilter.GaussianBlur(120))
    return Image.alpha_composite(base.convert("RGBA"), orb)


def generate_background(design: dict, out_path: Path) -> Image.Image:
    # 0. Use local phone/studio photos first if present in assets/desks/
    if BACKGROUNDS_DIR.exists():
        local_imgs = [p for p in BACKGROUNDS_DIR.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
        if local_imgs:
            chosen = random.choice(local_imgs)
            print(f"Using local background photo: {chosen}")
            return Image.open(chosen).convert("RGBA").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)

    # 1. Primary: Gemini API (Nano Banana)
    try:
        resp = client.models.generate_content(
            model="gemini-nano-banana-3",
            contents=design["prompt"],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
            ),
        )
        for part in resp.candidates[0].content.parts:
            if part.inline_data and part.inline_data.data:
                out_path.write_bytes(part.inline_data.data)
                print(f"Generated Gemini background: {design['name']}")
                return Image.open(out_path).convert("RGBA").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        raise ValueError("No image data returned by Gemini")
    except Exception as e:
        print(f"[WARNING] Gemini image generation failed ({type(e).__name__}: {e}). Trying Pollinations.ai...")

    # 2. Automatic backup: Free Pollinations.ai (no API key required)
    try:
        encoded = quote(design["prompt"])
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=576&height=1024&nologo=true&seed={random.randint(1, 999999)}"
        r = requests.get(url, timeout=90)
        r.raise_for_status()
        out_path.write_bytes(r.content)
        print(f"Generated Pollinations.ai background: {design['name']}")
        img = Image.open(out_path).convert("RGBA")
        img = img.crop((0, 0, img.width, int(img.height * 0.92)))
        return img.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    except Exception as e:
        print(f"[WARNING] Pollinations.ai failed ({type(e).__name__}: {e}). Using studio gradient fallback.")

    return render_fallback_bg(hex_to_rgb(design["bg"]), hex_to_rgb(design["accent"]))


def draw_live_badge(img: Image.Image, font: ImageFont.ImageFont, pos: str, badge_rgb: tuple[int, int, int]) -> Image.Image:
    """Draws a crisp, glowing [ ● LIVE ] icon/badge."""
    badge_w, badge_h = 200, 72
    if pos == "top_left":
        x, y = 70, 90
    else:  # top_center
        x, y = (WIDTH - badge_w) // 2, 190

    # Soft outer glow
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle([x - 6, y - 6, x + badge_w + 6, y + badge_h + 6], radius=42, fill=badge_rgb + (120,))
    glow = glow.filter(ImageFilter.GaussianBlur(14))
    img.alpha_composite(glow)

    # Crisp pill foreground
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle([x, y, x + badge_w, y + badge_h], radius=36, fill=badge_rgb + (255,))
    # White live indicator dot
    dot_r = 12
    dot_cx, dot_cy = x + 38, y + badge_h // 2
    od.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=(255, 255, 255, 255))
    od.text((x + 68, y + badge_h // 2), "LIVE", font=font, fill=(255, 255, 255, 255), anchor="lm")
    img.alpha_composite(overlay)
    return img


def draw_shadow_text(draw, xy, text, font, fill, anchor="ma", align="center", spacing=14):
    x, y = xy
    draw.multiline_text((x + 4, y + 6), text, fill=(0, 0, 0, 190), font=font, spacing=spacing, anchor=anchor, align=align)
    draw.multiline_text((x, y), text, fill=fill, font=font, spacing=spacing, anchor=anchor, align=align)


def draw_arrow_only(img: Image.Image, style: str, color: tuple[int, int, int, int]) -> Image.Image:
    """Draws a crisp, anti-aliased, softly glowing downward-left arrow with NO words."""
    scale = 4
    w, h = 520 * scale, 520 * scale
    offset_x, offset_y = 60, 1080

    def render_shape(layer_color, extra_width=0):
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        if style == "solid_sleek":
            p0, p1, p2 = (340, 80), (260, 210), (135, 340)
            pts = [
                (((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]) * scale,
                 ((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]) * scale)
                for t in [i / 40.0 for i in range(41)]
            ]
            lw = (18 + extra_width) * scale
            d.line(pts, fill=layer_color, width=lw, joint="curve")
            r = lw // 2
            d.ellipse([pts[0][0] - r, pts[0][1] - r, pts[0][0] + r, pts[0][1] + r], fill=layer_color)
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
                pts = [(cx - 64 * scale, cy - 38 * scale), (cx, cy + 28 * scale), (cx + 64 * scale, cy - 38 * scale)]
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
            pts = [
                (((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]) * scale,
                 ((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]) * scale)
                for t in [i / 40.0 for i in range(41)]
            ]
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
    glow = glow.filter(ImageFilter.GaussianBlur(radius=18 * scale)).resize((520, 520), Image.Resampling.LANCZOS)

    core_color = (min(255, color[0] + 35), min(255, color[1] + 35), min(255, color[2] + 35), 255)
    core = render_shape(core_color, extra_width=0).resize((520, 520), Image.Resampling.LANCZOS)

    img.alpha_composite(glow, dest=(offset_x, offset_y))
    img.alpha_composite(core, dest=(offset_x, offset_y))
    return img


def build_segment_image(bg_img: Image.Image, design: dict, seg_idx: int) -> Path:
    base_rgb = hex_to_rgb(design["bg"])
    card_rgb = hex_to_rgb(design["card"])
    accent_rgb = hex_to_rgb(design["accent"])
    accent2_rgb = hex_to_rgb(design["accent2"])
    badge_rgb = hex_to_rgb(design["badge"])
    layout = design["layout"]
    copy = design["copy"]

    img = apply_gradient_scrim(bg_img.copy(), base_rgb, max_alpha=145)
    fonts = load_fonts()

    # Crisp [ ● LIVE ] icon/badge on every segment
    img = draw_live_badge(img, fonts["badge"], layout["badge_pos"], badge_rgb)

    draw = ImageDraw.Draw(img)

    # Subtle top progress bar
    progress_w = int(WIDTH * ((seg_idx + 1) / len(SEG_DURATIONS)))
    draw.rectangle([0, 0, WIDTH, 10], fill=(255, 255, 255, 35))
    draw.rectangle([0, 0, progress_w, 10], fill=accent_rgb + (255,))

    if seg_idx == 0:
        hook_wrapped = "\n".join(textwrap.wrap(copy["hook"], width=12))
        hook_y = layout["hook_y"]
        draw_shadow_text(draw, (WIDTH // 2, hook_y), hook_wrapped, fonts["hook"], (255, 255, 255))
        hb = draw.multiline_textbbox((WIDTH // 2, hook_y), hook_wrapped, font=fonts["hook"], spacing=14, anchor="ma", align="center")
        draw.rounded_rectangle([WIDTH // 2 - 100, hb[3] + 34, WIDTH // 2 + 100, hb[3] + 44], radius=5, fill=accent_rgb + (255,))
        draw_shadow_text(draw, (WIDTH // 2, hb[3] + 88), copy["hook_sub"], fonts["sub"], accent2_rgb)

    elif seg_idx in (1, 2):
        title = copy["card1_title"] if seg_idx == 1 else copy["card2_title"]
        body = copy["card1_body"] if seg_idx == 1 else copy["card2_body"]
        cy = layout["card_y"]
        card_box = [95, cy, WIDTH - 95, cy + 460]
        draw.rounded_rectangle(card_box, radius=32, fill=card_rgb + (205,), outline=accent_rgb + (210,), width=3)
        draw.rounded_rectangle([card_box[0] + 28, card_box[1] + 54, card_box[0] + 38, card_box[3] - 54], radius=5, fill=accent_rgb + (255,))
        draw.text((WIDTH // 2 + 10, cy + 105), title, fill=accent_rgb, font=fonts["card_title"], anchor="mm")
        body_wrapped = "\n".join(textwrap.wrap(body, width=25))
        draw_shadow_text(draw, (WIDTH // 2 + 10, cy + 205), body_wrapped, fonts["card_body"], (255, 255, 255))

    else:
        img = draw_arrow_only(img, layout["arrow_style"], badge_rgb + (255,))

    out_path = OUT_DIR / f"seg_{seg_idx:02d}.png"
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def pick_audio_track() -> Path | None:
    if not SOUNDS_DIR.exists():
        return None
    tracks = list(SOUNDS_DIR.glob("*.mp3"))
    return random.choice(tracks) if tracks else None


def compile_15s_video(segments: list[Path], out_mp4: Path) -> Path:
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
        ["gh", "release", "create", "live-drafts", "--title", "Evening LIVE Drafts", "--notes", "Auto-generated 15s drafts"],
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


def send_draft_webhook(video_path: Path, design: dict):
    copy = design["copy"]
    clean_caption = strip_engagement_sentences(copy["caption"]).replace("#", "").strip()
    clean_keywords = [kw.replace("#", "").strip() for kw in copy["keywords"] if kw.strip()]
    keywords_str = ", ".join(clean_keywords)
    full_caption = f"{clean_caption}\n\n{keywords_str}" if keywords_str else clean_caption

    video_url = upload_release_asset(video_path)
    print(f"Uploaded 15s draft URL: {video_url}")

    resp = requests.post(
        POST_WEBHOOK_URL,
        json={
            "topic": f"LIVE Promo ({design['name']})",
            "caption": full_caption,
            "keywords": clean_keywords,
            "is_aigc": "false",
            "post_mode": POST_MODE,
            "video_url": video_url,
        },
        timeout=60,
    )
    resp.raise_for_status()
    print(f"Sent to webhook ({resp.status_code}) [mode={POST_MODE}]: {design['name']} (combo={design['combo_id']})")


if __name__ == "__main__":
    design = pick_unique_design()
    print(f"[{NOW_WAT.isoformat()}] Building 15s LIVE promo draft: {design['name']} | combo={design['combo_id']}")

    bg_path = OUT_DIR / "bg_raw.png"
    bg_img = generate_background(design, bg_path)

    seg_paths = [
        build_segment_image(bg_img, design, i)
        for i in range(len(SEG_DURATIONS))
    ]

    output_mp4 = OUT_DIR / f"live_promo_{NOW_WAT.strftime('%Y%m%d_%H%M')}.mp4"
    compile_15s_video(seg_paths, output_mp4)
    send_draft_webhook(output_mp4, design)
