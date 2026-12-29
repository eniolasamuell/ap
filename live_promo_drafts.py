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
BACKGROUNDS_DIR = Path("assets/desks")       # Optional: drop real 9:16 phone/studio photos here
REF_IMAGE_PATH = Path("assets/ref_phone.jpeg")  # Upload your reference photo here to lock composition
HISTORY_FILE = Path("used_designs.json")

WIDTH, HEIGHT = 1080, 1920
FPS = 30
TOTAL_DURATION = 15.0  # Exact 15-second video

# 4 segments: 3 overlaps of 0.25s = 0.75s -> raw sum = 15.75s -> final = 15.0s
TRANSITION_DUR = 0.25
SEG_DURATIONS = [
    3.5,   # 0.0 - 3.5s   : Bright photo + LIVE badge + bold outlined hook
    4.0,   # 3.25 - 7.25s : White rounded pill on lower screen
    4.25,  # 7.0 - 11.25s : Second white rounded pill
    4.0,   # 11.0 - 15.0s : Glowing curved arrow + "Tap here to start!"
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
    ("amber_teal",     "#070D14", "#FFC400", "#FFE58F", "#FF2D55", "warm amber and cool teal rim lighting"),
    ("purple_cyan",    "#0A0817", "#00EBFF", "#CFFAFE", "#B446FF", "deep violet and electric cyan neon glow"),
    ("crimson_ice",    "#0D090B", "#FFDC46", "#FEF3C7", "#FF324B", "subtle crimson backlight with crisp ice-white key light"),
    ("emerald_gold",   "#071310", "#FFD75A", "#ECFDF5", "#00DC8C", "rich emerald ambient strips with warm gold bokeh"),
    ("sunset_indigo",  "#0E0B1A", "#FFB43C", "#FEF08A", "#FF5F82", "warm sunset orange and deep indigo shadows"),
    ("silver_cobalt",  "#0A0E17", "#6ED2FF", "#E0F2FE", "#4678FF", "cool silver studio light with cobalt blue accent LEDs"),
    ("platinum_glow",  "#0B0C0E", "#E5E7EB", "#FFFFFF", "#FF3B5C", "soft diffused platinum overhead studio light"),
    ("teal_studio",    "#061318", "#2DD4BF", "#F0FDFA", "#FF2D55", "clean teal indirect desk lamp glow"),
]

LAYOUT_STYLES = [
    {"name": "top_center_sleek",   "badge_pos": "top_center", "hook_y": 290, "arrow_style": "solid_sleek"},
    {"name": "top_left_chevron",   "badge_pos": "top_left",   "hook_y": 270, "arrow_style": "double_chevron"},
    {"name": "top_center_bold",    "badge_pos": "top_center", "hook_y": 310, "arrow_style": "outlined_bold"},
    {"name": "top_left_curved",    "badge_pos": "top_left",   "hook_y": 280, "arrow_style": "curved_minimal"},
]

# ---------- BENEFIT-FOCUSED COPY VARIANTS (NO "Ready to go LIVE?", ZERO HASHTAGS) ----------
COPY_VARIANTS = [
    {
        "hook": "Go LIVE Easily",
        "sub_prefix": "All it takes is your ",
        "sub_highlight": "phone!",
        "pill1": "Going LIVE is\nthis simple!",
        "pill2": "One tap &\nyou're LIVE",
        "cta": "Tap here\nto start!",
        "caption": "Going LIVE easily starts with a clean streaming desk and just your phone.",
        "keywords": ["go live", "mobile live", "streaming setup", "creator desk", "easy live"],
    },
    {
        "hook": "Stream in Seconds",
        "sub_prefix": "No gear — just your ",
        "sub_highlight": "phone!",
        "pill1": "Set it down &\nstart streaming",
        "pill2": "Clean, simple &\nready to go",
        "cta": "Tap here\nto start!",
        "caption": "Stream in seconds with a clean phone setup and soft studio lighting.",
        "keywords": ["stream easily", "phone live", "creator setup", "go live", "live desk"],
    },
    {
        "hook": "Your Phone Is Enough",
        "sub_prefix": "Open up and hit ",
        "sub_highlight": "LIVE!",
        "pill1": "No big camera\nneeded here",
        "pill2": "Simple mobile\nstreaming",
        "cta": "Start LIVE\nright here!",
        "caption": "Your phone is more than enough to run a clean, steady LIVE session.",
        "keywords": ["phone studio", "mobile creator", "go live", "simple streaming", "desk vibe"],
    },
    {
        "hook": "One Tap to Go LIVE",
        "sub_prefix": "Built for creators on ",
        "sub_highlight": "mobile!",
        "pill1": "Just open &\ngo on air",
        "pill2": "Zero clutter,\npure focus",
        "cta": "Tap here\nto begin!",
        "caption": "A clean angle and soft light put your next LIVE just one tap away.",
        "keywords": ["one tap live", "go live", "clean setup", "streaming desk", "mobile live"],
    },
    {
        "hook": "Streaming Made Simple",
        "sub_prefix": "Start right on your ",
        "sub_highlight": "phone!",
        "pill1": "Soft light &\nsteady frame",
        "pill2": "Ready whenever\nyou are",
        "cta": "Tap here\nto start!",
        "caption": "Streaming stays simple when you let soft lighting and your phone do the work.",
        "keywords": ["streaming made simple", "creator desk", "go live", "phone setup", "evening live"],
    },
    {
        "hook": "Start Your First LIVE",
        "sub_prefix": "All you need is a ",
        "sub_highlight": "phone!",
        "pill1": "Your desk.\nYour phone. LIVE.",
        "pill2": "Going LIVE is\nthis easy",
        "cta": "Try it\nright now!",
        "caption": "Starting your first LIVE feels easy with a neat desk and steady phone.",
        "keywords": ["first live", "start live", "mobile streaming", "minimal desk", "creator"],
    },
    {
        "hook": "Go LIVE Right Now",
        "sub_prefix": "Ready in seconds on ",
        "sub_highlight": "mobile!",
        "pill1": "No tripods,\nno heavy gear",
        "pill2": "One tap &\nyou're streaming",
        "cta": "Tap here\nto start!",
        "caption": "You do not need a full studio upgrade to go LIVE with confidence.",
        "keywords": ["go live now", "pocket studio", "phone live", "creator space", "simple live"],
    },
    {
        "hook": "Simple Mobile Streaming",
        "sub_prefix": "Frame it and go ",
        "sub_highlight": "LIVE!",
        "pill1": "Clean frame,\nzero stress",
        "pill2": "Built to start\nfast tonight",
        "cta": "Tap here\nto start!",
        "caption": "Simple mobile streaming looks sharp when you keep the frame uncluttered.",
        "keywords": ["mobile streaming", "clean frame", "desk glow", "go live", "phone creator"],
    },
]


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def strip_engagement_sentences(text: str) -> str:
    banned = re.compile(
        r"\b(follow|follows|following|like|likes|comment|comments|commenting|"
        r"share|shares|sharing|subscribe|repost|save|tag|drop your)\b",
        re.IGNORECASE,
    )
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = [s.strip() for s in sentences if s.strip() and not banned.search(s)]
    return " ".join(kept).strip()


def pick_unique_design() -> dict:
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

    rng = random.Random(int(NOW_WAT.strftime("%Y%m%d%H%M%S")))
    e, p, l, s, c = rng.choice(available)
    combo_id = f"{e}-{p}-{l}-{s}-{c}"
    used.add(combo_id)
    HISTORY_FILE.write_text(json.dumps(sorted(used), indent=2))

    env_key, env_desc = STUDIO_ENVIRONMENTS[e]
    phone_key, phone_desc = PHONE_ANGLES[p]
    l_key, bg, accent, accent2, badge, l_desc = LIGHTING_THEMES[l]
    layout = LAYOUT_STYLES[s]
    copy = COPY_VARIANTS[c]

    prompt = (
        f"Vertical 9:16 photorealistic photography, {phone_desc}, "
        f"set in a softly blurred {env_desc}, illuminated by {l_desc}. "
        f"Ultra sharp focus on the smartphone, shallow depth of field, high-end creator studio aesthetic. "
        f"Leave the top third and bottom-left corner clean for text overlays. "
        f"NO hands, NO people, NO faces, NO text, NO letters, NO numbers, NO watermarks, NO logos."
    )

    return {
        "combo_id": combo_id,
        "name": f"{env_key}__{phone_key}__{l_key}",
        "bg": bg,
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
            "hook": ImageFont.truetype(bold, 88),
            "sub": ImageFont.truetype(bold, 46),
            "badge": ImageFont.truetype(bold, 36),
            "pill": ImageFont.truetype(bold, 44),
            "cta": ImageFont.truetype(bold, 44),
        }
    except OSError:
        f = ImageFont.load_default()
        return {k: f for k in ("hook", "sub", "badge", "pill", "cta")}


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

    # 1. Primary: Gemini API (Nano Banana) locked to assets/ref_phone.jpeg if present
    try:
        contents = [design["prompt"]]
        if REF_IMAGE_PATH.exists():
            ref_prompt = (
                "Match the exact smartphone framing, size, and tilted center placement of this reference image, "
                "but show ONLY the smartphone (NO hands, NO keyboard). " + design["prompt"]
            )
            contents = [ref_prompt, Image.open(REF_IMAGE_PATH)]

        resp = client.models.generate_content(
            model="gemini-nano-banana-3",
            contents=contents,
            config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
        )
        for part in resp.candidates[0].content.parts:
            if part.inline_data and part.inline_data.data:
                out_path.write_bytes(part.inline_data.data)
                print(f"Generated Gemini background: {design['name']}")
                return Image.open(out_path).convert("RGBA").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        raise ValueError("No image data returned by Gemini")
    except Exception as e:
        print(f"[WARNING] Gemini image generation failed ({type(e).__name__}: {e}). Trying Pollinations.ai...")

    # 2. Automatic backup: Free Pollinations.ai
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
    badge_w, badge_h = 190, 68
    x, y = (70, 90) if pos == "top_left" else ((WIDTH - badge_w) // 2, 165)

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle([x - 6, y - 6, x + badge_w + 6, y + badge_h + 6], radius=40, fill=badge_rgb + (130,))
    glow = glow.filter(ImageFilter.GaussianBlur(14))
    img.alpha_composite(glow)

    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle([x, y, x + badge_w, y + badge_h], radius=34, fill=badge_rgb + (255,))
    dot_r = 11
    od.ellipse([x + 36 - dot_r, y + badge_h // 2 - dot_r, x + 36 + dot_r, y + badge_h // 2 + dot_r], fill=(255, 255, 255, 255))
    od.text((x + 64, y + badge_h // 2), "LIVE", font=font, fill=(255, 255, 255, 255), anchor="lm")
    img.alpha_composite(overlay)
    return img


def draw_outlined_text(draw, xy, text, font, fill, stroke_fill=(0, 0, 0), stroke_width=7, anchor="ma", align="center", spacing=10):
    draw.multiline_text(
        xy, text, font=font, fill=fill,
        stroke_width=stroke_width, stroke_fill=stroke_fill,
        spacing=spacing, anchor=anchor, align=align,
    )


def draw_two_color_sub(draw, y, prefix, highlight, font, highlight_rgb):
    """Centers 'prefix' (white) + 'highlight' (accent color) on one line with crisp dark outline."""
    bbox_p = draw.textbbox((0, 0), prefix, font=font)
    bbox_h = draw.textbbox((0, 0), highlight, font=font)
    pw = bbox_p[2] - bbox_p[0]
    hw = bbox_h[2] - bbox_h[0]
    start_x = (WIDTH - (pw + hw)) // 2
    draw.text((start_x, y), prefix, font=font, fill=(255, 255, 255), stroke_width=5, stroke_fill=(0, 0, 0), anchor="la")
    draw.text((start_x + pw, y), highlight, font=font, fill=highlight_rgb, stroke_width=5, stroke_fill=(0, 0, 0), anchor="la")


def draw_arrow_only(img: Image.Image, style: str, color: tuple[int, int, int, int]) -> Image.Image:
    scale = 4
    w, h = 520 * scale, 520 * scale
    offset_x, offset_y = 60, 1180

    def render_shape(layer_color, extra_width=0):
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        if style == "double_chevron":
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
            p0, p1 = (240, 80), (140, 320)
            lw = (20 + extra_width) * scale
            d.line([(p0[0] * scale, p0[1] * scale), (p1[0] * scale, p1[1] * scale)], fill=layer_color, width=lw)
            ex, ey = p1[0] * scale, p1[1] * scale
            d.polygon([(ex - 14 * scale, ey + 18 * scale), (ex + 58 * scale, ey + 4 * scale), (ex + 14 * scale, ey - 58 * scale)], fill=layer_color)
        else:  # solid_sleek / curved_minimal
            p0, p1, p2 = (110, 90), (175, 220), (210, 340)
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
                (ex + 10 * scale, ey + 30 * scale),
                (ex - 54 * scale, ey - 20 * scale),
                (ex - 8 * scale, ey - 10 * scale),
                (ex + 32 * scale, ey - 54 * scale),
            ], fill=layer_color)
        return layer

    glow = render_shape((color[0], color[1], color[2], 130), extra_width=10)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=18 * scale)).resize((520, 520), Image.Resampling.LANCZOS)
    core_color = (min(255, color[0] + 35), min(255, color[1] + 35), min(255, color[2] + 35), 255)
    core = render_shape(core_color, extra_width=0).resize((520, 520), Image.Resampling.LANCZOS)

    img.alpha_composite(glow, dest=(offset_x, offset_y))
    img.alpha_composite(core, dest=(offset_x, offset_y))
    return img


def build_segment_image(bg_img: Image.Image, design: dict, seg_idx: int) -> Path:
    img = bg_img.copy()
    fonts = load_fonts()
    accent_rgb = hex_to_rgb(design["accent"])
    badge_rgb = hex_to_rgb(design["badge"])
    layout = design["layout"]
    copy = design["copy"]

    # Keep the studio photo bright — only a soft top fade behind the headline
    top_fade = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    td = ImageDraw.Draw(top_fade)
    for y in range(560):
        alpha = int(115 * (1.0 - y / 560))
        td.line([(0, y), (WIDTH, y)], fill=(0, 0, 0, alpha))
    img = Image.alpha_composite(img, top_fade)

    # Crisp [ ● LIVE ] badge
    img = draw_live_badge(img, fonts["badge"], layout["badge_pos"], badge_rgb)

    draw = ImageDraw.Draw(img)

    # Subtle top progress bar
    progress_w = int(WIDTH * ((seg_idx + 1) / len(SEG_DURATIONS)))
    draw.rectangle([0, 0, WIDTH, 10], fill=(255, 255, 255, 45))
    draw.rectangle([0, 0, progress_w, 10], fill=badge_rgb + (255,))

    # Persistent bold outlined headline + highlighted subheadline (like the reference photo)
    hook_y = layout["hook_y"]
    hook_wrapped = "\n".join(textwrap.wrap(copy["hook"], width=14))
    draw_outlined_text(draw, (WIDTH // 2, hook_y), hook_wrapped, fonts["hook"], (255, 255, 255), stroke_width=8)
    hb = draw.multiline_textbbox((WIDTH // 2, hook_y), hook_wrapped, font=fonts["hook"], spacing=10, anchor="ma", align="center")
    draw_two_color_sub(draw, hb[3] + 24, copy["sub_prefix"], copy["sub_highlight"], fonts["sub"], accent_rgb)

    # Small white rounded pill on the lower phone area (never covers the whole phone)
    if seg_idx in (1, 2):
        pill_text = copy["pill1"] if seg_idx == 1 else copy["pill2"]
        pill_box = [WIDTH // 2 - 225, 1060, WIDTH // 2 + 225, 1215]
        # Subtle shadow behind pill
        shadow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            [pill_box[0], pill_box[1] + 8, pill_box[2], pill_box[3] + 8], radius=28, fill=(0, 0, 0, 90)
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(10))
        img.alpha_composite(shadow)
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle(pill_box, radius=28, fill=(255, 255, 255, 245))
        draw.multiline_text(
            (WIDTH // 2, 1137), pill_text, font=fonts["pill"], fill=(15, 15, 15, 255),
            anchor="mm", align="center", spacing=6,
        )

    # Final segment: glowing curved arrow + "Tap here to start!" at bottom-left
    if seg_idx == 3:
        img = draw_arrow_only(img, layout["arrow_style"], badge_rgb + (255,))
        draw = ImageDraw.Draw(img)
        draw_outlined_text(draw, (315, 1410), copy["cta"], fonts["cta"], (255, 255, 255), stroke_width=6, anchor="lm", align="left")

    out_path = OUT_DIR / f"seg_{seg_idx:02d}.png"
    img.convert("RGB").save(out_path, format="PNG")
    return out_path


def pick_audio_track() -> Path | None:
    if not SOUNDS_DIR.exists():
        return None
    tracks = list(SOUNDS_DIR.glob("*.mp3"))
    return random.choice(tracks) if tracks else None


def compile_15s_video(segments: list[Path], out_mp4: Path) -> Path:
    xfade_styles = ["fade", "fade", "fade"]
    inputs = []
    filter_parts = []

    for i, (seg_path, dur) in enumerate(zip(segments, SEG_DURATIONS)):
        frames = int(round(dur * FPS))
        zoom_step = round(0.06 / max(1, frames), 6)
        inputs += ["-loop", "1", "-t", str(dur), "-i", str(seg_path.resolve())]
        filter_parts.append(
            f"[{i}:v]scale=1200:-1,"
            f"zoompan=z='min(zoom+{zoom_step},1.06)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={WIDTH}x{HEIGHT}:fps={FPS},"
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
