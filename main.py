import hashlib
import json
import math
import os
import random
import re
import subprocess
import textwrap
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote

import requests
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------- CONFIG ----------
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
POST_WEBHOOK_URL = os.environ["POST_WEBHOOK_URL"]

OUT_DIR = Path("output")
OUT_DIR.mkdir(exist_ok=True)
SOUNDS_DIR = Path("assets/sounds")
HISTORY_FILE = Path("post_history.json")

SLIDE_COUNT = 14
TITLE_SLIDE_DURATION = 2.0     # Slide 1 (Title): 2.0 seconds
SLIDE_DURATION = 5.0           # Slides 2-13 (Content): 5.0 seconds each
CLOSING_SLIDE_DURATION = 2.25  # Slide 14 (Closing): 2.25 seconds
TRANSITION_DUR = 0.25          # 13 transitions x 0.25s = 3.25s overlap -> 61.0s total (1:01)
FPS = 30
WIDTH, HEIGHT = 1080, 1920

# Safe zone so TikTok UI never clips text
SAFE_X = 120
SAFE_TOP = 250
SAFE_BOTTOM = 400
CONTENT_W = WIDTH - (SAFE_X * 2)

WAT = timezone(timedelta(hours=1))
NOW_WAT = datetime.now(WAT)

client = genai.Client(api_key=GEMINI_API_KEY)

FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# ---------- 100-ENTRY POOLS (LIVING, MAINSTREAM/GLOBAL ICONS ONLY) ----------
GLOBAL_MUSIC_ARTISTS = [
    "Bad Bunny", "Drake", "Taylor Swift", "The Weeknd", "BTS",
    "Justin Bieber", "Bruno Mars", "Ariana Grande", "Ed Sheeran", "Olivia Rodrigo",
    "Rihanna", "Beyonce", "Kendrick Lamar", "Billie Eilish", "Dua Lipa",
    "SZA", "Travis Scott", "Post Malone", "Doja Cat", "Eminem",
    "Coldplay", "Katy Perry", "Sabrina Carpenter", "Chappell Roan", "Tame Impala",
    "Lady Gaga", "Shakira", "Karol G", "J Balvin", "Peso Pluma",
    "Olivia Dean", "Don Toliver", "Future", "Metro Boomin", "21 Savage",
    "Playboi Carti", "J. Cole", "Frank Ocean", "Tyler, The Creator", "Nicki Minaj",
    "Cardi B", "Chris Brown", "Usher", "Alicia Keys", "Sia",
    "Calvin Harris", "David Guetta", "The Chainsmokers", "Maroon 5", "Imagine Dragons",
    "Harry Styles", "Zayn", "Miley Cyrus", "Selena Gomez", "Shawn Mendes",
    "Charlie Puth", "Sam Smith", "Adele", "Hozier", "Noah Kahan",
    "Morgan Wallen", "Luke Combs", "Kehlani", "Summer Walker", "Daniel Caesar",
    "H.E.R.", "Khalid", "Anderson .Paak", "Pharrell Williams", "Jay-Z",
    "Nas", "A$AP Rocky", "Kid Cudi", "Childish Gambino", "Lil Wayne",
    "Lil Baby", "Gunna", "Young Thug", "Central Cee", "Dave",
    "Stormzy", "Skepta", "Raye", "PinkPantheress", "Zara Larsson",
    "Tate McRae", "Lana Del Rey", "Lorde", "Gracie Abrams", "Charli XCX",
    "Rauw Alejandro", "Feid", "Anuel AA", "Daddy Yankee", "Maluma",
    "KATSEYE", "BLACKPINK", "Fred again..", "Kaytranada", "Disclosure",
]

AFROBEATS_ARTISTS = [
    "Burna Boy", "Wizkid", "Davido", "Rema", "Tems",
    "Asake", "Ayra Starr", "Omah Lay", "Kizz Daniel", "Fireboy DML",
    "Adekunle Gold", "Tiwa Savage", "Ckay", "BNXN", "Victony",
    "Ruger", "Joeboy", "Seyi Vibez", "Olamide", "Tyla",
    "Shallipopi", "Odumodublvck", "Young Jonn", "Pheelz", "Mayorkun",
    "Zlatan", "Naira Marley", "Flavour", "Phyno", "Tekno",
    "Patoranking", "Mr Eazi", "Simi", "Yemi Alade", "Lojay",
    "Maleek Berry", "Sarz", "Wande Coal", "D'banj", "2Baba",
    "P-Square", "Timaya", "Banky W", "M.I Abaga", "Ice Prince",
    "Chike", "Johnny Drille", "Ladipoe", "Magixx", "Boy Spyce",
    "Crayon", "Mavins", "Zinoleesky", "Bella Shmurda", "Peruzzi",
    "Guchi", "Qing Madi", "Fave", "Libianca", "Amaarae",
    "Black Sherif", "Stonebwoy", "Sarkodie", "King Promise", "Gyakie",
    "Camidoh", "KiDi", "Kuami Eugene", "Shatta Wale", "R2Bees",
    "Diamond Platnumz", "Harmonize", "Zuchu", "Rayvanny", "Ali Kiba",
    "Sauti Sol", "Bien", "Fally Ipupa", "Innoss'B", "Tayc",
    "Dadju", "Aya Nakamura", "Kabza De Small", "DJ Maphorisa", "Focalistic",
    "Uncle Waffles", "Makhadzi", "Master KG", "Kamo Mphela", "Nasty C",
    "Khaid", "BhadBoi OML", "TitoM", "Yuppe", "Tyler ICU",
    "Oxlade", "Reekado Banks", "Korede Bello", "Skiibii", "Chinko Ekun",
]

# 100 Living Footballers — Messi & Ronaldo Era (mid-2000s to present)
FOOTBALL_PLAYERS = [
    "Lionel Messi", "Cristiano Ronaldo", "Kylian Mbappe", "Erling Haaland", "Lamine Yamal",
    "Harry Kane", "Jude Bellingham", "Vinicius Junior", "Mohamed Salah", "Michael Olise",
    "Rodri", "Bukayo Saka", "Cole Palmer", "Phil Foden", "Kevin De Bruyne",
    "Pedri", "Robert Lewandowski", "Neymar Jr", "Luka Modric", "Toni Kroos",
    "Sergio Ramos", "Raphinha", "Vitinha", "Lautaro Martinez", "Ousmane Dembele",
    "Jamal Musiala", "Florian Wirtz", "Virgil van Dijk", "Thibaut Courtois", "Alisson Becker",
    "Gavi", "Frenkie de Jong", "Ter Stegen", "Ronald Araujo", "Jules Kounde",
    "Federico Valverde", "Aurelien Tchouameni", "Eduardo Camavinga", "Antonio Rudiger", "Eder Militao",
    "Trent Alexander-Arnold", "Declan Rice", "Martin Odegaard", "William Saliba", "Gabriel Magalhaes",
    "Bruno Fernandes", "Marcus Rashford", "Ruben Dias", "Bernardo Silva", "Josko Gvardiol",
    "Son Heung-min", "Alexander Isak", "Bruno Guimaraes", "Julian Alvarez", "Antoine Griezmann",
    "Jan Oblak", "Achraf Hakimi", "Bradley Barcola", "Khvicha Kvaratskhelia", "Rafael Leao",
    "Theo Hernandez", "Mike Maignan", "Nicolo Barella", "Alessandro Bastoni", "Hakan Calhanoglu",
    "Victor Osimhen", "Ademola Lookman", "Christian Pulisic", "Nico Williams", "Dani Olmo",
    "Joshua Kimmich", "Alphonso Davies", "Manuel Neuer", "Emiliano Martinez", "Alexis Mac Allister",
    "Enzo Fernandez", "Moises Caicedo", "Luis Diaz", "Darwin Nunez", "Cody Gakpo",
    "Dominik Szoboszlai", "Gianluigi Donnarumma", "Marquinhos", "Nuno Mendes", "Joao Neves",
    "Desire Doue", "Pau Cubarsi", "Andres Iniesta", "Xavi Hernandez", "Sergio Busquets",
    "Gareth Bale", "Eden Hazard", "Karim Benzema", "Luis Suarez", "Angel Di Maria",
    "Marcelo", "Dani Carvajal", "Casemiro", "Ilkay Gundogan", "Thomas Muller",
]

# 100 Living Legendary Goalscorers — Mid-2000s Debutants (2003–2009)
LEGENDARY_GOALSCORERS = [
    "Cristiano Ronaldo", "Lionel Messi", "Robert Lewandowski", "Karim Benzema", "Luis Suarez",
    "Sergio Aguero", "Edinson Cavani", "Radamel Falcao", "Gonzalo Higuain", "Neymar Jr",
    "Antoine Griezmann", "Olivier Giroud", "Pierre-Emerick Aubameyang", "Alexis Sanchez", "Gareth Bale",
    "Angel Di Maria", "Thomas Muller", "Marco Reus", "Jamie Vardy", "Sadio Mane",
    "Romelu Lukaku", "Edin Dzeko", "Diego Costa", "Mario Mandzukic", "Ciro Immobile",
    "Alexandre Lacazette", "Wissam Ben Yedder", "Bafetimbi Gomis", "Mario Balotelli", "Pedro Rodriguez",
    "Mesut Ozil", "Cesc Fabregas", "Arjen Robben", "Franck Ribery", "Luka Modric",
    "Ivan Rakitic", "Marek Hamsik", "Dries Mertens", "Jose Callejon", "Lorenzo Insigne",
    "Carlos Bacca", "Luis Muriel", "Duvan Zapata", "Roberto Firmino", "Lucas Moura",
    "Willian", "Juan Mata", "David Silva", "Santi Cazorla", "Nani",
    "Ricardo Quaresma", "Joao Moutinho", "Hulk", "Oscar", "Douglas Costa",
    "Ivan Perisic", "Mario Gotze", "Toni Kroos", "Ilkay Gundogan", "Julian Draxler",
    "Javier Hernandez", "Carlos Vela", "Giovani dos Santos", "Raul Jimenez", "Salomon Rondon",
    "Youssef El-Arabi", "Islam Slimani", "Riyad Mahrez", "Andre Ayew", "Asamoah Gyan",
    "Emmanuel Adebayor", "Papiss Cisse", "Demba Ba", "Moussa Sow", "Burak Yilmaz",
    "Cenk Tosun", "Artem Dzyuba", "Andriy Yarmolenko", "Stevan Jovetic", "Mirko Vucinic",
    "Goran Pandev", "Nikola Kalinic", "Andrej Kramaric", "Arkadiusz Milik", "Krzysztof Piatek",
    "Giuseppe Rossi", "Fabio Quagliarella", "Domenico Berardi", "Andrea Belotti", "Stephan El Shaarawy",
    "Gervinho", "Salomon Kalou", "Wilfried Bony", "Christian Benteke", "Divock Origi",
    "Danny Welbeck", "Theo Walcott", "Daniel Sturridge", "Jermain Defoe", "Peter Crouch",
]

# ---------- EXACT 100% WEIGHTED TOPIC DISTRIBUTION ----------
TOPIC_WEIGHTS = [
    ("this_or_that_football", 20),
    ("top_artists_and_songs", 15),
    ("unbeaten_european_kings", 5),
    ("ucl_unbeaten_runs", 5),
    ("music_trivia", 25),
    ("unbeaten_european_giants", 5),
    ("perfect_european_runs", 10),
    ("ucl_perfection", 5),
    ("legendary_goalscorers", 10),
]

TOPIC_MAP = {
    "this_or_that_football":    ("european_football", "THIS OR THAT"),
    "top_artists_and_songs":    (None, "TOP ARTISTS"),  # randomly selects global_music or afrobeats
    "unbeaten_european_kings":  ("european_football", "UNBEATEN EUROPEAN KINGS"),
    "ucl_unbeaten_runs":        ("european_football", "UCL UNBEATEN RUNS"),
    "music_trivia":             (None, "MUSIC TRIVIA"),  # randomly selects global_music or afrobeats
    "unbeaten_european_giants": ("european_football", "UNBEATEN EUROPEAN GIANTS"),
    "perfect_european_runs":    ("european_football", "PERFECT EUROPEAN RUNS"),
    "ucl_perfection":           ("european_football", "UCL PERFECTION"),
    "legendary_goalscorers":    ("european_football", "LEGENDARY GOALSCORERS"),
}

# Shared cross-topic layout pool (diagonal_vs_split removed so VS slides only appear in THIS OR THAT)
SHARED_LAYOUTS = [
    "weekend_scoreboard",
    "editorial_spotlight_list",
    "glass_release_chart",
    "editorial_timeline",
]

CATEGORY_CONFIG = {
    "european_football": {
        "niche": "European Football (Premier League, La Liga, Serie A, Bundesliga, Ligue 1, Champions League) positive records, tactics, head-to-head comparisons, unbeaten runs, perfect runs, legendary goalscorers, and verified match facts",
        "label": "EUROPEAN FOOTBALL",
        "bg_style": (
            "artistic luxury editorial texture, dark marble veining, architectural stadium glass, "
            "brushed gunmetal and velvet shadow aesthetic, ultra-premium European football atmosphere"
        ),
        "layouts": [
            "scoreboard_bars",
            "tactical_split",
            "record_spotlight",
            "fixture_list",
            *SHARED_LAYOUTS,
        ],
    },
    "global_music": {
        "niche": "Global Music (Pop, Hip-Hop, R&B, Dance, Electronic) top artist and some of their top songs, and artist stage-name letter trivia",
        "label": "GLOBAL MUSIC",
        "bg_style": (
            "fine art acoustic luxury texture, dark brushed aluminum, frosted smoked glass, "
            "subtle velvet wave ripples, gallery-grade minimalist recording studio aesthetic"
        ),
        "layouts": [
            "chart_countdown",
            "vinyl_spotlight",
            "equalizer_bars",
            "dual_chart_split",
            *SHARED_LAYOUTS,
        ],
    },
    "afrobeats": {
        "niche": "Afrobeats top artist and some of their top songs, and artist stage-name letter trivia",
        "label": "AFROBEATS",
        "bg_style": (
            "luxury contemporary art texture, dark emerald marble, woven silk shadow relief, "
            "refined rhythmic acoustic lines, upscale midnight lounge aesthetic"
        ),
        "layouts": [
            "pulse_bars",
            "crossover_split",
            "stage_spotlight",
            "rhythm_list",
            *SHARED_LAYOUTS,
        ],
    },
}

# 104 luxury dark/neutral palettes — ZERO yellow, orange, or pink
THEMES = [
    {"name": "obsidian_platinum",      "bg": "#0A0A0C", "card": "#151519", "accent": "#E5E7EB", "accent2": "#FFFFFF"},
    {"name": "onyx_silver",            "bg": "#0E0E10", "card": "#1B1B1F", "accent": "#CBD5E1", "accent2": "#FFFFFF"},
    {"name": "carbon_pearl",           "bg": "#0C0C0E", "card": "#18181C", "accent": "#D4D4D8", "accent2": "#FAFAFA"},
    {"name": "graphite_frost",         "bg": "#111214", "card": "#1D1F23", "accent": "#E2E8F0", "accent2": "#F8FAFC"},
    {"name": "charcoal_steel",         "bg": "#141517", "card": "#212327", "accent": "#9CA3AF", "accent2": "#F3F4F6"},
    {"name": "jet_chrome",             "bg": "#08080A", "card": "#131317", "accent": "#A1A1AA", "accent2": "#FFFFFF"},
    {"name": "matte_iron",             "bg": "#161719", "card": "#24262A", "accent": "#B4BBC5", "accent2": "#F1F5F9"},
    {"name": "shadow_quartz",          "bg": "#0F1013", "card": "#1C1E24", "accent": "#CBD5E1", "accent2": "#E2E8F0"},
    {"name": "brushed_titanium",       "bg": "#121417", "card": "#1E2227", "accent": "#94A3B8", "accent2": "#F8FAFC"},
    {"name": "basalt_mist",            "bg": "#15171A", "card": "#23262B", "accent": "#A8B2C1", "accent2": "#F4F6F8"},
    {"name": "void_ash",               "bg": "#070709", "card": "#121216", "accent": "#D1D5DB", "accent2": "#FFFFFF"},
    {"name": "gunmetal_ice",           "bg": "#101318", "card": "#1B2028", "accent": "#BFDBFE", "accent2": "#F8FAFC"},
    {"name": "slate_mercury",          "bg": "#13161B", "card": "#20252D", "accent": "#C7D2FE", "accent2": "#F8FAFC"},
    {"name": "midnight_sapphire",      "bg": "#060F1E", "card": "#0D1B33", "accent": "#38BDF8", "accent2": "#E0F2FE"},
    {"name": "carbon_cobalt",          "bg": "#090D16", "card": "#121B2E", "accent": "#60A5FA", "accent2": "#DBEAFE"},
    {"name": "deep_navy_sky",          "bg": "#050C18", "card": "#0C182D", "accent": "#0EA5E9", "accent2": "#E0F2FE"},
    {"name": "abyss_electric",         "bg": "#040B16", "card": "#0B172B", "accent": "#00A3FF", "accent2": "#E0F7FF"},
    {"name": "royal_blue_noir",        "bg": "#070D1D", "card": "#101B38", "accent": "#3B82F6", "accent2": "#EFF6FF"},
    {"name": "twilight_azure",         "bg": "#081221", "card": "#11223B", "accent": "#29B6F6", "accent2": "#E1F5FE"},
    {"name": "storm_blue_steel",       "bg": "#0B1420", "card": "#152336", "accent": "#7DD3FC", "accent2": "#F0F9FF"},
    {"name": "slate_ice",              "bg": "#0E1520", "card": "#192436", "accent": "#93C5FD", "accent2": "#F0F9FF"},
    {"name": "polar_midnight",         "bg": "#06101B", "card": "#0E1F33", "accent": "#56CCF2", "accent2": "#EDF9FE"},
    {"name": "oceanic_chrome",         "bg": "#07131F", "card": "#0F2235", "accent": "#4FC3F7", "accent2": "#E1F5FE"},
    {"name": "cobalt_phantom",         "bg": "#060B17", "card": "#0E182E", "accent": "#2563EB", "accent2": "#DBEAFE"},
    {"name": "marine_velvet",          "bg": "#081322", "card": "#11233B", "accent": "#64B5F6", "accent2": "#E3F2FD"},
    {"name": "denim_obsidian",         "bg": "#0A111C", "card": "#142033", "accent": "#90CAF9", "accent2": "#E3F2FD"},
    {"name": "nordic_blue",            "bg": "#0B141E", "card": "#152333", "accent": "#81D4FA", "accent2": "#E1F5FE"},
    {"name": "sapphire_glass",         "bg": "#071120", "card": "#10213A", "accent": "#1E90FF", "accent2": "#E6F2FF"},
    {"name": "glacier_slate",          "bg": "#0D1622", "card": "#18263A", "accent": "#A5D8FF", "accent2": "#F1F8FF"},
    {"name": "arctic_onyx",            "bg": "#091018", "card": "#131F2E", "accent": "#4DABF7", "accent2": "#E7F5FF"},
    {"name": "steel_cerulean",         "bg": "#0A1522", "card": "#14263B", "accent": "#339AF0", "accent2": "#E7F5FF"},
    {"name": "ink_blue_frost",         "bg": "#050A14", "card": "#0C1529", "accent": "#74C0FC", "accent2": "#EDF2FF"},
    {"name": "horizon_carbon",         "bg": "#0C131D", "card": "#172334", "accent": "#38BDF8", "accent2": "#F8FAFC"},
    {"name": "emerald_noir",           "bg": "#061411", "card": "#0D241F", "accent": "#34D399", "accent2": "#ECFDF5"},
    {"name": "deep_jade",              "bg": "#081715", "card": "#112B27", "accent": "#10B981", "accent2": "#D1FAE5"},
    {"name": "forest_mint",            "bg": "#071510", "card": "#0F261E", "accent": "#4ADE80", "accent2": "#F0FDF4"},
    {"name": "charcoal_neon_green",    "bg": "#0E1412", "card": "#18221F", "accent": "#00E676", "accent2": "#E8FFF3"},
    {"name": "pine_obsidian",          "bg": "#06120D", "card": "#0E2119", "accent": "#22C55E", "accent2": "#DCFCE7"},
    {"name": "malachite_dark",         "bg": "#05140E", "card": "#0C241B", "accent": "#16A34A", "accent2": "#ECFDF5"},
    {"name": "cypress_shadow",         "bg": "#0A1613", "card": "#132923", "accent": "#6EE7B7", "accent2": "#ECFDF5"},
    {"name": "evergreen_chrome",       "bg": "#081512", "card": "#112621", "accent": "#52B788", "accent2": "#D8F3DC"},
    {"name": "moss_graphite",          "bg": "#0C1411", "card": "#16241F", "accent": "#74C69D", "accent2": "#ECFDF5"},
    {"name": "spruce_velvet",          "bg": "#071613", "card": "#102B25", "accent": "#2EC4B6", "accent2": "#E6FFFA"},
    {"name": "bamboo_onyx",            "bg": "#0A1510", "card": "#14261E", "accent": "#86EFAC", "accent2": "#F0FDF4"},
    {"name": "verdant_slate",          "bg": "#091714", "card": "#132A25", "accent": "#059669", "accent2": "#D1FAE5"},
    {"name": "alpine_emerald",         "bg": "#061612", "card": "#0E2922", "accent": "#10E59D", "accent2": "#E6FFF6"},
    {"name": "kelp_carbon",            "bg": "#0A1412", "card": "#152521", "accent": "#69DB7C", "accent2": "#EBFBEE"},
    {"name": "jadeite_night",          "bg": "#071716", "card": "#102B29", "accent": "#38D9A9", "accent2": "#E6FCF5"},
    {"name": "matrix_obsidian",        "bg": "#050E0B", "card": "#0C1D17", "accent": "#00F593", "accent2": "#E6FFF4"},
    {"name": "sage_steel",             "bg": "#0F1614", "card": "#1A2623", "accent": "#95D5B2", "accent2": "#F1FBF5"},
    {"name": "fern_charcoal",          "bg": "#0B1511", "card": "#15241E", "accent": "#40C057", "accent2": "#EBFBEE"},
    {"name": "viridian_void",          "bg": "#04120F", "card": "#0B211C", "accent": "#20C997", "accent2": "#E6FCF5"},
    {"name": "turf_midnight",          "bg": "#07130E", "card": "#10231B", "accent": "#51CF66", "accent2": "#F4FCE3"},
    {"name": "abyss_teal",             "bg": "#05141A", "card": "#0B242E", "accent": "#2DD4BF", "accent2": "#F0FDFA"},
    {"name": "charcoal_cyan",          "bg": "#0F1418", "card": "#1A2229", "accent": "#22D3EE", "accent2": "#ECFEFF"},
    {"name": "deep_lagoon",            "bg": "#051317", "card": "#0C232A", "accent": "#06B6D4", "accent2": "#CFFAFE"},
    {"name": "aqua_obsidian",          "bg": "#061519", "card": "#0D272E", "accent": "#14B8A6", "accent2": "#CCFBF1"},
    {"name": "aegean_night",           "bg": "#07151C", "card": "#102733", "accent": "#67E8F9", "accent2": "#ECFEFF"},
    {"name": "seafoam_slate",          "bg": "#0A1719", "card": "#14292C", "accent": "#5EEAD4", "accent2": "#F0FDFA"},
    {"name": "pacific_carbon",         "bg": "#061218", "card": "#0E222C", "accent": "#00D4FF", "accent2": "#E6FAFF"},
    {"name": "fjord_titanium",         "bg": "#0B161A", "card": "#15262C", "accent": "#3BC9DB", "accent2": "#E3FAFC"},
    {"name": "tundra_teal",            "bg": "#081417", "card": "#12252A", "accent": "#15AABF", "accent2": "#E3FAFC"},
    {"name": "reef_onyx",              "bg": "#051314", "card": "#0C2426", "accent": "#00E5CC", "accent2": "#E6FFF9"},
    {"name": "glacial_aqua",           "bg": "#09171C", "card": "#132931", "accent": "#66D9E8", "accent2": "#E3FAFC"},
    {"name": "baltic_graphite",        "bg": "#0D161A", "card": "#18262C", "accent": "#99E9F2", "accent2": "#F0FDFA"},
    {"name": "cerulean_teal",          "bg": "#06131B", "card": "#0F2430", "accent": "#12B886", "accent2": "#E6FCF5"},
    {"name": "vapor_cyan",             "bg": "#08131A", "card": "#11222E", "accent": "#00F0FF", "accent2": "#E5FDFF"},
    {"name": "harbor_mint",            "bg": "#081516", "card": "#112628", "accent": "#26C6DA", "accent2": "#E0F7FA"},
    {"name": "caspian_dark",           "bg": "#061116", "card": "#0E2028", "accent": "#4DD0E1", "accent2": "#E0F7FA"},
    {"name": "marine_teal",            "bg": "#071419", "card": "#10242C", "accent": "#00BFA5", "accent2": "#E0F2F1"},
    {"name": "ice_lagoon",             "bg": "#0A151A", "card": "#14252D", "accent": "#80DEEA", "accent2": "#E0F7FA"},
    {"name": "deep_petrol",            "bg": "#061317", "card": "#0E2329", "accent": "#4DB6AC", "accent2": "#E0F2F1"},
    {"name": "cyan_phantom",           "bg": "#050F14", "card": "#0C1E27", "accent": "#18FFFF", "accent2": "#E0FFFF"},
    {"name": "royal_amethyst",         "bg": "#110B1F", "card": "#1C1333", "accent": "#A78BFA", "accent2": "#F5F3FF"},
    {"name": "velvet_indigo",          "bg": "#0B0D1F", "card": "#141836", "accent": "#818CF8", "accent2": "#EEF2FF"},
    {"name": "obsidian_violet",        "bg": "#0E0A1A", "card": "#1A132E", "accent": "#8B5CF6", "accent2": "#F5F3FF"},
    {"name": "midnight_iris",          "bg": "#0C0E20", "card": "#161A38", "accent": "#6366F1", "accent2": "#EEF2FF"},
    {"name": "twilight_lavender",      "bg": "#100E1E", "card": "#1C1833", "accent": "#C4B5FD", "accent2": "#F5F3FF"},
    {"name": "plum_slate",             "bg": "#130F1D", "card": "#211A30", "accent": "#9775FA", "accent2": "#F3F0FF"},
    {"name": "dusk_periwinkle",        "bg": "#0D1021", "card": "#171C36", "accent": "#748FFC", "accent2": "#EDF2FF"},
    {"name": "carbon_indigo",          "bg": "#0B0D17", "card": "#15192B", "accent": "#A5B4FC", "accent2": "#EEF2FF"},
    {"name": "astral_purple",          "bg": "#0F0A1D", "card": "#1A1230", "accent": "#7C3AED", "accent2": "#EDE9FE"},
    {"name": "cosmic_silver_indigo",   "bg": "#0C0F1D", "card": "#161B31", "accent": "#91A7FF", "accent2": "#EDF2FF"},
    {"name": "shadow_lilac",           "bg": "#120F1C", "card": "#1F1A2E", "accent": "#B197FC", "accent2": "#F3F0FF"},
    {"name": "deep_ultraviolet",       "bg": "#090818", "card": "#13112B", "accent": "#7048E8", "accent2": "#F3F0FF"},
    {"name": "eclipse_iris",           "bg": "#0B0C18", "card": "#15172B", "accent": "#845EF7", "accent2": "#F3F0FF"},
    {"name": "mystic_slate",           "bg": "#10121F", "card": "#1B1E33", "accent": "#BAC8FF", "accent2": "#EDF2FF"},
    {"name": "indigo_quartz",          "bg": "#0A0D1C", "card": "#141931", "accent": "#5C7CFA", "accent2": "#EDF2FF"},
    {"name": "nightshade_chrome",      "bg": "#0E0C1A", "card": "#19162C", "accent": "#9999FF", "accent2": "#F2F2FF"},
    {"name": "pewter_blue",            "bg": "#0F131A", "card": "#1B222D", "accent": "#748CAB", "accent2": "#F0F4F8"},
    {"name": "slate_emerald",          "bg": "#0C1514", "card": "#162422", "accent": "#38B2AC", "accent2": "#E6FFFA"},
    {"name": "cobalt_mint",            "bg": "#07111B", "card": "#0F2031", "accent": "#00D8A4", "accent2": "#E6FFF8"},
    {"name": "navy_jade",              "bg": "#07131A", "card": "#10232E", "accent": "#28C76F", "accent2": "#EAFAF1"},
    {"name": "indigo_cyan",            "bg": "#090F1E", "card": "#121D36", "accent": "#00D2FF", "accent2": "#E5F9FF"},
    {"name": "steel_sapphire",         "bg": "#0D131C", "card": "#182231", "accent": "#5C9CE6", "accent2": "#EEF5FC"},
    {"name": "graphite_teal",          "bg": "#101517", "card": "#1C2427", "accent": "#2EC4B6", "accent2": "#E8FAF8"},
    {"name": "obsidian_ice_blue",      "bg": "#080B10", "card": "#131922", "accent": "#7EC8E3", "accent2": "#F0F9FC"},
    {"name": "charcoal_spruce",        "bg": "#0F1514", "card": "#1A2422", "accent": "#48BB78", "accent2": "#F0FFF4"},
    {"name": "titanium_cobalt",        "bg": "#11141B", "card": "#1D222D", "accent": "#4C8BF5", "accent2": "#EDF4FF"},
    {"name": "deep_steel_aqua",        "bg": "#091318", "card": "#12222A", "accent": "#00BCD4", "accent2": "#E0F7FA"},
    {"name": "midnight_pine_blue",     "bg": "#071216", "card": "#0F2128", "accent": "#34D399", "accent2": "#E0F2FE"},
    {"name": "onyx_periwinkle",        "bg": "#0D0E14", "card": "#181A24", "accent": "#8FAADC", "accent2": "#F2F5FC"},
    {"name": "carbon_sea_glass",       "bg": "#0A1214", "card": "#142225", "accent": "#64DFDF", "accent2": "#EBFDFD"},
    {"name": "slate_amethyst",         "bg": "#11121A", "card": "#1D1F2B", "accent": "#9F7AEA", "accent2": "#FAF5FF"},
    {"name": "velvet_steel_cyan",      "bg": "#0B1117", "card": "#151F29", "accent": "#48CAE4", "accent2": "#EAF8FC"},
]

# 100 distinct luxury surface textures (10 families x 10 variations)
TEXTURES = [
    "brushed_metal_fine", "brushed_metal_wide", "brushed_vertical_steel", "satin_aluminum",
    "gunmetal_streaks", "anodized_slate", "titanium_hairline", "chrome_ribbon",
    "etched_iron", "forged_alloy",
    "carbon_fiber_tight", "carbon_fiber_wide", "twill_diagonal", "crosshatch_fine",
    "crosshatch_bold", "woven_kevlar", "mesh_grid_micro", "herringbone_dark",
    "basketweave_subtle", "linen_cross",
    "dark_marble_fine", "obsidian_vein", "granite_speckle", "basalt_pore",
    "slate_grain", "travertine_line", "quartz_dust", "soapstone_matte",
    "volcanic_ash", "terrazzo_micro",
    "geometric_grid_60", "geometric_grid_90", "blueprint_grid", "isometric_lines",
    "panel_seams", "vertical_fluted", "horizontal_louvers", "double_grid",
    "window_pane_dark", "architect_tick_grid",
    "acoustic_wave_soft", "vinyl_grooves_tight", "vinyl_grooves_wide", "ripple_concentric",
    "sonar_rings", "equalizer_ghost", "sound_bars_fade", "contour_lines",
    "freq_scanlines", "ribbon_wave_diagonal",
    "dot_matrix_micro", "dot_matrix_bold", "halftone_fade", "perforated_speaker",
    "starfield_sparse", "constellation_dots", "hex_dots", "staggered_pinholes",
    "braille_ambient", "radial_dots",
    "diagonal_sheen_left", "diagonal_sheen_right", "chevron_subtle", "diamond_lattice",
    "parallel_rays", "perspective_floor", "triangle_mesh_hint", "angular_shards",
    "minimal_stripes", "offset_dashes",
    "matte_grain_soft", "matte_grain_coarse", "film_noise_35mm", "velvet_matte",
    "charcoal_paper", "suede_micro", "frosted_noise", "stippled_ink",
    "powder_coat", "dust_veil",
    "radial_spotlight", "dual_corner_glow", "top_beam_sheen", "bottom_horizon_glow",
    "frosted_glass_bars", "prism_streak_cool", "vignette_studio", "soft_bokeh_dark",
    "smoked_mirror", "lens_ring_ghost",
    "silk_fold_shadow", "pleated_dark", "leather_grain_hint", "canvas_weave",
    "embossed_border_echo", "pinstripe_suit", "corduroy_ribs", "moire_subtle",
    "micro_circuit", "horizon_banded",
]


# ---------- HISTORY HELPERS (PREVENTS REPEATED CONTENT, ENTITIES & DESIGNS) ----------
def load_history() -> dict:
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            return {
                "artists": data.get("artists", []),
                "trivia_artists": data.get("trivia_artists", []),
                "vs_pairs": data.get("vs_pairs", []),
                "goalscorers": data.get("goalscorers", []),
                "used_topics": data.get("used_topics", []),
                "last_design_combo": data.get("last_design_combo"),
                "last_layout": data.get("last_layout"),
            }
        except Exception:
            pass
    return {
        "artists": [],
        "trivia_artists": [],
        "vs_pairs": [],
        "goalscorers": [],
        "used_topics": [],
        "last_design_combo": None,
        "last_layout": None,
    }


def save_history(history: dict):
    history["artists"] = history.get("artists", [])[-60:]
    history["trivia_artists"] = history.get("trivia_artists", [])[-40:]
    history["vs_pairs"] = history.get("vs_pairs", [])[-80:]
    history["goalscorers"] = history.get("goalscorers", [])[-50:]
    history["used_topics"] = history.get("used_topics", [])[-80:]
    HISTORY_FILE.write_text(json.dumps(history, indent=2), encoding="utf-8")


def pick_fresh_items(pool: list[str], count: int, used: list[str]) -> list[str]:
    used_set = {u.lower() for u in used}
    available = [item for item in pool if item.lower() not in used_set]
    if len(available) < count:
        available = pool.copy()
    return random.sample(available, count)


def pick_fresh_vs_pairs(pool: list[str], count: int, used_pairs: list[str]) -> list[tuple[str, str]]:
    used_set = set(used_pairs)
    all_players = pool.copy()
    random.shuffle(all_players)
    chosen_pairs = []
    chosen_names = set()

    attempts = 0
    while len(chosen_pairs) < count and attempts < 500:
        attempts += 1
        a, b = random.sample(all_players, 2)
        if a in chosen_names or b in chosen_names:
            continue
        pair_key = "||".join(sorted([a.lower(), b.lower()]))
        if pair_key in used_set:
            continue
        chosen_pairs.append((a, b))
        chosen_names.add(a)
        chosen_names.add(b)
        used_set.add(pair_key)

    while len(chosen_pairs) < count:
        a, b = random.sample(all_players, 2)
        if a not in chosen_names and b not in chosen_names:
            chosen_pairs.append((a, b))
            chosen_names.add(a)
            chosen_names.add(b)
    return chosen_pairs


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def pick_topic_and_category() -> tuple[str, str, bool, str | None]:
    """Returns (topic_id, category, is_this_or_that, music_mode)."""
    topic_ids = [t[0] for t in TOPIC_WEIGHTS]
    weights = [t[1] for t in TOPIC_WEIGHTS]
    topic_id = random.choices(topic_ids, weights=weights, k=1)[0]

    base_cat, _ = TOPIC_MAP[topic_id]
    if base_cat is None:
        category = random.choice(["global_music", "afrobeats"])
    else:
        category = base_cat

    is_this_or_that = (topic_id == "this_or_that_football")
    if topic_id == "top_artists_and_songs":
        music_mode = "artists_to_listen"
    elif topic_id == "music_trivia":
        music_mode = "music_trivia"
    else:
        music_mode = None

    return topic_id, category, is_this_or_that, music_mode


def _call_openai_compat(url: str, api_key: str, model: str, prompt: str) -> str:
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.4,
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def strip_engagement_sentences(text: str) -> str:
    """Removes any sentence containing engagement words (follow, like, comment, share, subscribe, etc.)."""
    banned = re.compile(
        r"\b(follow|follows|following|like|likes|comment|comments|commenting|"
        r"share|shares|sharing|subscribe|repost|save this|tag a friend|drop your)\b",
        re.IGNORECASE,
    )
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    kept = [s.strip() for s in sentences if s.strip() and not banned.search(s)]
    return " ".join(kept).strip()


def generate_verified_plan(
    topic_id: str,
    category: str,
    history: dict,
    is_this_or_that: bool = False,
    music_mode: str | None = None,
) -> tuple[dict, dict]:
    cfg = CATEGORY_CONFIG[category]
    _, topic_label = TOPIC_MAP[topic_id]
    today_str = NOW_WAT.strftime("%A, %B %d, %Y at %I:%M %p WAT")
    recent_topics_str = ", ".join(history.get("used_topics", [])[-25:]) or "None"

    content_count = SLIDE_COUNT - 2          # 12 content slides when SLIDE_COUNT = 14
    last_content_slide = SLIDE_COUNT - 1     # Slide 13 when SLIDE_COUNT = 14

    picked_artists: list[str] = []
    picked_vs: list[tuple[str, str]] = []
    picked_trivia: list[str] = []
    picked_goalscorers: list[str] = []

    if is_this_or_that:
        picked_vs = pick_fresh_vs_pairs(FOOTBALL_PLAYERS, content_count, history["vs_pairs"])
        matchup_lines = "\n".join(
            [f"- Slide {i + 2}: {a} VS {b}" for i, (a, b) in enumerate(picked_vs)]
        )
        special_instruction = (
            "SPECIAL FOOTBALL 'THIS OR THAT' EDITION — FOOTBALLER VS FOOTBALLER ONLY:\n"
            f"- Use THESE EXACT {content_count} FRESH MATCHUPS (do NOT repeat or substitute other players):\n"
            f"{matchup_lines}\n"
            "- Slide 1 (TITLE SLIDE) MUST have headline='THIS OR THAT' and a short engaging subtitle.\n"
            "- SPELLING CHECK: Double-check every single footballer's full name spelling.\n"
            "- Keep both players respected and strictly factual.\n"
            f"- For each content slide (slides 2-{last_content_slide}), put the two opposing footballers as the first two items in `bars`: "
            "item 0 = Player A (label = exact spelled footballer name; value = short verified stat), "
            "item 1 = Player B (label = exact spelled footballer name; value = short verified stat)."
        )
    elif music_mode == "artists_to_listen":
        pool = AFROBEATS_ARTISTS if category == "afrobeats" else GLOBAL_MUSIC_ARTISTS
        picked_artists = pick_fresh_items(pool, content_count, history["artists"])
        artist_lines = "\n".join([f"- Slide {i + 2}: {artist}" for i, artist in enumerate(picked_artists)])
        special_instruction = (
            "MUSIC EDITION — TOP ARTIST AND SOME OF THEIR TOP SONGS:\n"
            "- Slide 1 (TITLE SLIDE): headline='TOP ARTISTS & SONGS' with a short subtitle.\n"
            f"- Slides 2 to {last_content_slide}: Feature THESE EXACT {content_count} DIFFERENT ARTISTS (one per slide, DO NOT swap them out):\n"
            f"{artist_lines}\n"
            f"- On each content slide (slides 2 to {last_content_slide}), `headline` MUST be the exact spelled artist stage name.\n"
            f"- Set `subtext` to an EMPTY STRING '' on slides 2 to {last_content_slide}.\n"
            "- In `bars`, list EXACTLY 5 real, verified top songs by that EXACT artist (UNORDERED — no numbers, years, or chart positions; set label = exact song title, value = '')."
        )
    elif music_mode == "music_trivia":
        pool = AFROBEATS_ARTISTS if category == "afrobeats" else GLOBAL_MUSIC_ARTISTS
        rounds = content_count // 2
        picked_trivia = pick_fresh_items(pool, rounds, history["trivia_artists"])
        round_lines = []
        for r_i, artist in enumerate(picked_trivia):
            letter = artist[0].upper()
            q_slide = 2 + (r_i * 2)
            a_slide = q_slide + 1
            round_lines.append(
                f"- Slide {q_slide} (Round {r_i + 1} Question): headline='STARTS WITH {letter}', hero_stat='{letter}', subtext='Name an artist whose stage name starts with {letter}.'\n"
                f"- Slide {a_slide} (Round {r_i + 1} Answer): headline='ANSWER: {artist.upper()}', hero_stat='{artist.upper()}', subtext='One short verified fact about {artist}.'"
            )
        special_instruction = (
            "MUSIC TRIVIA EDITION — ARTIST STAGE NAME LETTER CHALLENGE:\n"
            "- Slide 1 (TITLE SLIDE): headline='MUSIC TRIVIA' and subtext='Name an artist starting with the letter shown.'.\n"
            + "\n".join(round_lines)
            + "\n- Every answer MUST be spelled 100% accurately."
        )
    elif topic_id == "legendary_goalscorers":
        picked_goalscorers = pick_fresh_items(LEGENDARY_GOALSCORERS, content_count, history["goalscorers"])
        scorer_lines = "\n".join([f"- Slide {i + 2}: {player}" for i, player in enumerate(picked_goalscorers)])
        special_instruction = (
            "LEGENDARY GOALSCORERS EDITION — LIST THEIR NAMES SLIDE BY SLIDE:\n"
            "- Slide 1 (TITLE SLIDE): headline='LEGENDARY GOALSCORERS' and a short subtitle.\n"
            f"- Slides 2 to {last_content_slide}: Feature THESE EXACT {content_count} LEGENDARY GOALSCORERS (one per slide, DO NOT swap them out):\n"
            f"{scorer_lines}\n"
            f"- On each content slide (slides 2 to {last_content_slide}), `headline` MUST be the exact goalscorer's name, "
            "`hero_stat` MUST be a verified career goal stat or trophy milestone, "
            "and `subtext` must be one short verified fact about their club/country legacy."
        )
    elif topic_id == "unbeaten_european_kings":
        special_instruction = (
            f"TOPIC: UNBEATEN EUROPEAN KINGS — Highlight {content_count} verified historic unbeaten domestic league seasons or runs "
            "by European clubs across different countries and eras (do not focus only on one club or league). "
            "Slide 1 headline='UNBEATEN KINGS'."
        )
    elif topic_id == "ucl_unbeaten_runs":
        special_instruction = (
            f"TOPIC: CHAMPIONS LEAGUE UNBEATEN RUNS — Highlight {content_count} verified historic unbeaten streaks in the UEFA Champions League "
            "across different clubs and eras (verify exact match counts and seasons from UEFA records). "
            "Slide 1 headline='UCL UNBEATEN RUNS'."
        )
    elif topic_id == "unbeaten_european_giants":
        special_instruction = (
            f"TOPIC: UNBEATEN EUROPEAN GIANTS — Highlight {content_count} verified unbeaten runs across all competitions or major European "
            "campaigns by giant European clubs from multiple leagues (Premier League, La Liga, Serie A, Bundesliga, Ligue 1, Eredivisie, Primeira Liga). "
            "Slide 1 headline='UNBEATEN GIANTS'."
        )
    elif topic_id == "perfect_european_runs":
        special_instruction = (
            f"TOPIC: PERFECT EUROPEAN RUNS — Highlight {content_count} verified perfect winning streaks or spotless group/qualifying campaigns "
            "in European club football across diverse leagues and eras. Slide 1 headline='PERFECT RUNS'."
        )
    elif topic_id == "ucl_perfection":
        special_instruction = (
            f"TOPIC: CHAMPIONS LEAGUE PERFECTION — Highlight {content_count} verified clubs or campaigns with 100% win records in a "
            "UEFA Champions League group stage or flawless knockout run (verify exact stats from UEFA). "
            "Slide 1 headline='UCL PERFECTION'."
        )
    else:
        special_instruction = (
            f"Pick one fresh, uplifting, authentic, and thoroughly researched football or music topic with {content_count} content items."
        )

    prompt = f"""
You are a senior sports and music editor creating a {SLIDE_COUNT}-slide vertical TikTok video (1:01 total length).
Current date/time: {today_str}
Category: {cfg["label"]}
Selected Niche: {topic_label}
DO NOT REPEAT any of these previously covered topics: [{recent_topics_str}]

{special_instruction}

RESEARCH, REPUTABLE SOURCES & ACCURACY STANDARD:
- Use information ONLY from POPULAR, REPUTABLE, verified official sources (e.g., UEFA, FIFA, Opta, RSSSF, Guinness World Records, Billboard, Official Charts).
- LIVING PEOPLE ONLY: Every footballer, goalscorer, and music artist featured MUST be currently alive. Never include anyone who has passed away.
- MESSI & RONALDO ERA ONLY: Every footballer featured MUST be from the Messi and Ronaldo era (mid-2000s to present).
- MID-2000s DEBUTANTS ONLY (FOR LEGENDS): Every footballer featured in Legendary Goalscorers MUST be currently alive and have started their senior professional career in the mid-2000s (2003–2009). Do NOT include pre-2003 veterans or post-2010 newcomers.
- MAINSTREAM GLOBAL ICONS ONLY: Feature only globally famous, household-name footballers, goalscorers, and music artists.
- Every single stat, name, score, date, unbeaten count, goal count, song title, and claim MUST be 100% factual and verified.
- DO NOT focus on a single artist, footballer, or club across topics — explore widely across leagues, countries, and genres.
- Verify every proper name and spelling twice before outputting.

SLIDE STRUCTURE (EXACTLY {SLIDE_COUNT} SLIDES):
- Slide 1 (TITLE SLIDE): Punchy cover headline matching the niche and a short 1-sentence subtitle.
- Slides 2 to {last_content_slide} (CONTENT SLIDES): Follow the exact instructions above.
- Slide {SLIDE_COUNT} (CLOSING SLIDE): headline="FOLLOW FOR MORE", subtext="".

STRICT CAPTION RULES:
- `caption` MUST be 1 to 2 purely informative, factual sentences about the topic.
- DO NOT include "follow for more", "follow", "like", "comment", "comments", "share", "subscribe", "save this", "tag a friend", or ANY engagement/call-to-action word or sentence in `caption`.
- DO NOT include any keywords or hashtags inside `caption`.

STRICT CONTENT, TONE & SAFETY RULES:
- Family-friendly and suitable for ALL age groups.
- FACTS ONLY, NEUTRAL, NO bad news, NO source attribution on slides, NO hashtags.
- NO people's faces or realistic human figures in any image_prompt.
- NO yellow, orange, or pink colors in any image_prompt.
- NO logos or watermarks anywhere.
- Exactly {SLIDE_COUNT} slides in the `slides` array.
- For each slide, include:
  - headline: 2 to 5 bold words
  - subtext: 7 to 12 words forming one clear, complete, accurate sentence (except slide {SLIDE_COUNT}: "" and artists_to_listen slides 2-{last_content_slide}: "").
  - hero_stat: A short key number, letter, or highlight (e.g., "B", "49 GAMES", "767 GOALS", "2026").
  - bars: List of 3 to 5 short label/value/percent items (label max 24 chars, value max 12 chars, percent 30-100).
  - image_prompt: Unique premium luxury dark textured background matching the slide fact.

Return ONLY valid JSON matching this exact schema (no markdown fences, no extra text):
{{
  "topic": "Exact verified positive topic title",
  "caption": "1-2 purely factual, family-friendly sentences with NO engagement words and NO keywords.",
  "keywords": ["keyword one", "keyword two", "keyword three", "keyword four", "keyword five", "keyword six"],
  "slides": [
    {{
      "headline": "SHORT BOLD HOOK",
      "subtext": "One clear, complete, accurate, positive sentence.",
      "hero_stat": "2026",
      "bars": [
        {{"label": "ITEM ONE", "value": "", "percent": 95}},
        {{"label": "ITEM TWO", "value": "", "percent": 82}},
        {{"label": "ITEM THREE", "value": "", "percent": 74}},
        {{"label": "ITEM FOUR", "value": "", "percent": 68}},
        {{"label": "ITEM FIVE", "value": "", "percent": 61}}
      ],
      "image_prompt": "Artistic luxury dark textured background, NO people, NO text, NO logos, NO yellow/orange/pink"
    }}
  ]
}}
"""
    raw = None
    last_err = None

    # 1. Try Gemini first
    for model_name in ("gemini-3.5-flash-lite", "gemini-3.5-flash"):
        for attempt, delay in enumerate((5, 10), start=1):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.4),
                )
                raw = resp.text.strip()
                print(f"Succeeded via Gemini ({model_name})")
                break
            except Exception as e:
                last_err = e
                print(f"[gemini/{model_name}] attempt {attempt} failed: {e}")
                if "404" in str(e) or "NOT_FOUND" in str(e):
                    break
                time.sleep(delay)
        if raw:
            break

    # 2. Automatic fallback to Groq (if GROQ_API_KEY is set)
    if not raw and GROQ_API_KEY:
        for model_name in ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"):
            try:
                raw = _call_openai_compat(
                    "https://api.groq.com/openai/v1/chat/completions",
                    GROQ_API_KEY,
                    model_name,
                    prompt,
                )
                print(f"Succeeded via Groq ({model_name})")
                break
            except Exception as e:
                last_err = e
                print(f"[groq/{model_name}] failed: {e}")

    if not raw:
        raise last_err

    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    plan = json.loads(raw)
    if len(plan.get("slides", [])) != SLIDE_COUNT:
        raise ValueError(f"Expected {SLIDE_COUNT} slides, got {len(plan.get('slides', []))}")

    # Enforce strict slide 1 & closing slide titles in code
    if is_this_or_that:
        plan["slides"][0]["headline"] = "THIS OR THAT"
    elif music_mode == "music_trivia":
        plan["slides"][0]["headline"] = "MUSIC TRIVIA"
    elif music_mode == "artists_to_listen":
        for s_i in range(1, SLIDE_COUNT - 1):
            plan["slides"][s_i]["subtext"] = ""
    elif topic_id == "legendary_goalscorers":
        plan["slides"][0]["headline"] = "LEGENDARY GOALSCORERS"

    plan["slides"][-1]["headline"] = "FOLLOW FOR MORE"
    plan["slides"][-1]["subtext"] = ""

    # Update rolling history so next runs never repeat
    if picked_artists:
        history["artists"].extend(picked_artists)
    if picked_trivia:
        history["trivia_artists"].extend(picked_trivia)
    if picked_vs:
        history["vs_pairs"].extend(["||".join(sorted([a.lower(), b.lower()])) for a, b in picked_vs])
    if picked_goalscorers:
        history["goalscorers"].extend(picked_goalscorers)
    history["used_topics"].append(plan["topic"])

    return plan, history


def apply_gradient_scrim(bg: Image.Image, base_rgb: tuple[int, int, int], max_alpha: int = 148) -> Image.Image:
    scrim = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    br, bg_c, bb = base_rgb
    for y in range(HEIGHT):
        t = y / HEIGHT
        alpha = int(max_alpha * (0.35 + 0.55 * (1.0 - abs(t - 0.42) * 1.4)))
        alpha = max(30, min(max_alpha, alpha))
        draw.line([(0, y), (WIDTH, y)], fill=(br, bg_c, bb, alpha))
    return Image.alpha_composite(bg, scrim)


def apply_luxury_texture(img: Image.Image, seed: int, texture_style: str, accent_rgb: tuple[int, int, int]) -> Image.Image:
    digest = int(hashlib.md5(f"{texture_style}_{seed}".encode()).hexdigest()[:8], 16)
    rng = random.Random(digest)
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    family = TEXTURES.index(texture_style) // 10 if texture_style in TEXTURES else 0
    step = 24 + (digest % 70)
    alpha_base = 5 + (digest % 11)

    if family == 0:
        horiz = (digest % 2 == 0)
        if horiz:
            for y in range(0, HEIGHT, 6 + (digest % 14)):
                od.line([(0, y), (WIDTH, y)], fill=(255, 255, 255, rng.randint(2, alpha_base)), width=1 + (digest % 3))
        else:
            for x in range(0, WIDTH, 6 + (digest % 16)):
                od.line([(x, 0), (x, HEIGHT)], fill=(255, 255, 255, rng.randint(2, alpha_base)), width=1 + (digest % 3))
    elif family == 1:
        w_line = 2 + (digest % 10)
        for off in range(-HEIGHT, WIDTH, step):
            od.line([(off, 0), (off + HEIGHT // 2, HEIGHT)], fill=(255, 255, 255, alpha_base), width=w_line)
            if digest % 2 == 0:
                od.line([(off, HEIGHT), (off + HEIGHT // 2, 0)], fill=(255, 255, 255, max(3, alpha_base - 3)), width=w_line)
    elif family == 2:
        gw, gh = 220, 390
        grain = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
        px = grain.load()
        for y in range(gh):
            for x in range(gw):
                v = rng.randint(100, 165)
                a = rng.randint(6, 20)
                px[x, y] = (v, v, v, a)
        img = Image.alpha_composite(img, grain.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR))
        for _ in range(3 + (digest % 4)):
            pts = [(rng.randint(0, WIDTH), y) for y in range(0, HEIGHT + 1, 240)]
            od.line(pts, fill=accent_rgb + (18,), width=2)
    elif family == 3:
        for x in range(0, WIDTH, step):
            od.line([(x, 0), (x, HEIGHT)], fill=(255, 255, 255, alpha_base), width=1)
        if digest % 3 != 0:
            for y in range(0, HEIGHT, step):
                od.line([(0, y), (WIDTH, y)], fill=(255, 255, 255, alpha_base), width=1)
    elif family == 4:
        cx, cy = WIDTH // 2, HEIGHT // 2 + (digest % 300 - 150)
        for rad in range(80, 980, step):
            od.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=accent_rgb + (12 + (digest % 16),), width=2)
    elif family == 5:
        r_dot = 2 + (digest % 4)
        for y in range(20, HEIGHT, step):
            for x in range(20, WIDTH, step):
                ox = x + (step // 2 if (y // step) % 2 else 0)
                od.ellipse([ox - r_dot, y - r_dot, ox + r_dot, y + r_dot], fill=(255, 255, 255, alpha_base + 4))
    elif family == 6:
        for off in range(-HEIGHT, WIDTH + HEIGHT, step):
            if digest % 2 == 0:
                od.line([(off, 0), (off - HEIGHT // 2, HEIGHT)], fill=accent_rgb + (10 + (digest % 12),), width=2)
            else:
                od.line([(0, off), (WIDTH, off - 220)], fill=(255, 255, 255, alpha_base), width=2)
    elif family == 7:
        gw, gh = 270, 480
        grain = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
        px = grain.load()
        spread = 15 + (digest % 35)
        for y in range(gh):
            for x in range(gw):
                v = rng.randint(128 - spread, 128 + spread)
                a = rng.randint(6, 18)
                px[x, y] = (v, v, v, a)
        img = Image.alpha_composite(img, grain.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR))
    elif family == 8:
        gx = rng.randint(180, WIDTH - 180)
        gy = rng.randint(320, HEIGHT - 320)
        for rad in range(460, 60, -35):
            a = int(16 * (1 - rad / 460))
            od.ellipse([gx - rad, gy - rad, gx + rad, gy + rad], fill=accent_rgb + (a,))
    else:
        for x in range(0, WIDTH, 14 + (digest % 30)):
            od.line([(x, 0), (x, HEIGHT)], fill=(255, 255, 255, rng.randint(3, 10)), width=2)
        for y in range(0, HEIGHT, 40 + (digest % 80)):
            od.line([(0, y), (WIDTH, y)], fill=accent_rgb + (7,), width=1)

    return Image.alpha_composite(img, overlay)


def apply_radial_glow(img: Image.Image, accent_rgb: tuple[int, int, int]) -> Image.Image:
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = WIDTH // 2, int(HEIGHT * 0.48)
    for r in range(520, 40, -30):
        alpha = int(18 * (1 - r / 520))
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=accent_rgb + (alpha,))
    return Image.alpha_composite(img, glow)


def apply_dual_corner_glow(
    img: Image.Image,
    accent1_rgb: tuple[int, int, int],
    accent2_rgb: tuple[int, int, int],
) -> Image.Image:
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for r in range(520, 40, -40):
        a = int(22 * (1 - r / 520))
        gd.ellipse([0 - r, int(HEIGHT * 0.22) - r, 0 + r, int(HEIGHT * 0.22) + r], fill=accent1_rgb + (a,))
        gd.ellipse([WIDTH - r, int(HEIGHT * 0.78) - r, WIDTH + r, int(HEIGHT * 0.78) + r], fill=accent2_rgb + (a,))
    return Image.alpha_composite(img, glow)


def render_gradient_bg(base_rgb, accent_rgb, seed) -> Image.Image:
    base = Image.new("RGB", (WIDTH, HEIGHT), base_rgb)
    draw = ImageDraw.Draw(base)
    br, bg, bb = base_rgb
    r, g, b = accent_rgb
    center = 0.30 + (seed % 5) * 0.10
    for y in range(HEIGHT):
        ratio = y / HEIGHT
        glow = max(0.0, 1.0 - abs(ratio - center) * 1.5)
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


def generate_lively_background(safe_prompt: str, out_path: Path, base_rgb, accent_rgb, seed: int) -> Image.Image:
    """Generates premium 9:16 backgrounds: Gemini (Nano Banana) -> Pollinations.ai (cropped & no logo) -> Studio Orb."""
    # 1. Primary: Gemini API (Nano Banana)
    try:
        resp = client.models.generate_content(
            model="gemini-nano-banana-3",
            contents=safe_prompt,
            config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
        )
        for part in resp.candidates[0].content.parts:
            if part.inline_data and part.inline_data.data:
                out_path.write_bytes(part.inline_data.data)
                print(f"Generated Gemini (Nano Banana) background for slide {seed}")
                return Image.open(out_path).convert("RGBA").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        raise ValueError("No image data returned by Gemini")
    except Exception as e:
        print(f"[WARNING] Gemini image failed ({type(e).__name__}: {e}). Trying Pollinations.ai...")

    # 2. Automatic backup: Free Pollinations.ai (with &nologo=true and bottom 10% crop)
    try:
        encoded = quote(safe_prompt)
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=432&height=768&nologo=true"
        r = requests.get(url, timeout=90)
        r.raise_for_status()
        out_path.write_bytes(r.content)
        print(f"Generated Pollinations.ai background for slide {seed}")
        img = Image.open(out_path).convert("RGBA")
        img = img.crop((0, 0, img.width, int(img.height * 0.90)))
        return img.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    except Exception as e:
        print(f"[WARNING] Pollinations.ai failed ({type(e).__name__}: {e}). Using studio orb fallback.")

    # 3. Last-resort studio orb gradient fallback
    return render_gradient_bg(base_rgb, accent_rgb, seed)


def load_fonts():
    try:
        return {
            "badge": ImageFont.truetype(FONT_BOLD_PATH, 24),
            "cta": ImageFont.truetype(FONT_BOLD_PATH, 42),
            "head": ImageFont.truetype(FONT_BOLD_PATH, 72),
            "hero_xl": ImageFont.truetype(FONT_BOLD_PATH, 96),
            "hero": ImageFont.truetype(FONT_BOLD_PATH, 118),
            "sub": ImageFont.truetype(FONT_REG_PATH, 38),
            "label": ImageFont.truetype(FONT_BOLD_PATH, 28),
            "song": ImageFont.truetype(FONT_BOLD_PATH, 32),
            "vs_name": ImageFont.truetype(FONT_BOLD_PATH, 42),
            "vs_stat": ImageFont.truetype(FONT_BOLD_PATH, 30),
            "num": ImageFont.truetype(FONT_BOLD_PATH, 50),
            "vs": ImageFont.truetype(FONT_BOLD_PATH, 56),
            "timeline_val": ImageFont.truetype(FONT_BOLD_PATH, 30),
            "timeline_lbl": ImageFont.truetype(FONT_REG_PATH, 26),
        }
    except OSError:
        f = ImageFont.load_default()
        return {
            k: f
            for k in (
                "badge", "cta", "head", "hero_xl", "hero", "sub",
                "label", "song", "vs_name", "vs_stat", "num", "vs",
                "timeline_val", "timeline_lbl",
            )
        }


# ---------- AUTO-FIT TEXT HELPERS (NO MID-WORD BREAKS / NO ORPHAN CHARS / NO OVERFLOW) ----------
def _load_font_size(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, max(14, size))
    except OSError:
        return ImageFont.load_default()


def wrap_text_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    """Wraps text strictly on word boundaries so words never split mid-word."""
    words = text.strip().split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def fit_single_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: str,
    start_size: int,
    min_size: int,
    max_width: int,
) -> ImageFont.FreeTypeFont:
    """Shrinks font size until a single line fits cleanly inside max_width."""
    text = text.strip()
    if not text:
        return _load_font_size(font_path, min_size)
    for size in range(start_size, min_size - 1, -2):
        font = _load_font_size(font_path, size)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            return font
    return _load_font_size(font_path, min_size)


def fit_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: str,
    start_size: int,
    min_size: int,
    max_width: int,
    max_height: int | None = None,
    max_lines: int = 3,
    line_spacing: int = 10,
) -> tuple[ImageFont.FreeTypeFont, str]:
    """
    Shrinks font size until the text fits cleanly within max_width / max_height / max_lines
    with zero mid-word breaks or single-character wraps.
    """
    text = text.strip()
    if not text:
        return _load_font_size(font_path, min_size), ""

    for size in range(start_size, min_size - 1, -2):
        font = _load_font_size(font_path, size)
        lines = wrap_text_to_width(draw, text, font, max_width)
        if len(lines) > max_lines:
            continue
        if any(
            (draw.textbbox((0, 0), line, font=font)[2] - draw.textbbox((0, 0), line, font=font)[0]) > max_width
            for line in lines
        ):
            continue
        joined = "\n".join(lines)
        if max_height is not None:
            bbox = draw.multiline_textbbox((0, 0), joined, font=font, spacing=line_spacing)
            if (bbox[3] - bbox[1]) > max_height:
                continue
        return font, joined

    font = _load_font_size(font_path, min_size)
    lines = wrap_text_to_width(draw, text, font, max_width)
    return font, "\n".join(lines[:max_lines])


def build_slide_image(
    slide_data: dict,
    idx: int,
    topic_id: str,
    category: str,
    theme: dict,
    theme2: dict,
    texture_style: str,
    layout: str,
    is_this_or_that: bool = False,
    music_mode: str | None = None,
) -> Path:
    cfg = CATEGORY_CONFIG[category]
    _, topic_label = TOPIC_MAP[topic_id]
    base_rgb = hex_to_rgb(theme["bg"])
    card_rgb = hex_to_rgb(theme["card"])
    accent_rgb = hex_to_rgb(theme["accent"])
    accent2_rgb = hex_to_rgb(theme["accent2"])
    alt_accent_rgb = hex_to_rgb(theme2["accent"])

    headline = slide_data["headline"].strip()
    subtext = slide_data["subtext"].strip()
    hero_stat = str(slide_data.get("hero_stat", "")).strip()
    bars = slide_data.get("bars") or []

    img_path = OUT_DIR / f"slide_{idx:02d}.png"
    bg_raw_path = OUT_DIR / f"bg_{idx:02d}.png"

    safe_prompt = (
        f"{slide_data['image_prompt']}. {cfg['bg_style']}. "
        "Vertical 9:16 ultra clean artistic luxury editorial background, shallow depth of field, "
        "lively cinematic ambient lighting, NO yellow, NO orange, NO pink, NO people, NO human faces, "
        "NO silhouettes, NO text, NO letters, NO numbers, NO logos, NO watermarks."
    )

    img = generate_lively_background(safe_prompt, bg_raw_path, base_rgb, accent_rgb, idx)

    img = apply_gradient_scrim(img, base_rgb, max_alpha=148)
    if layout == "diagonal_vs_split" or is_this_or_that:
        img = apply_dual_corner_glow(img, accent_rgb, alt_accent_rgb)
    else:
        img = apply_radial_glow(img, accent_rgb)
    img = apply_luxury_texture(img, idx, texture_style, accent_rgb)

    draw = ImageDraw.Draw(img)
    fonts = load_fonts()

    # --- DEDICATED CLOSING SLIDE ("FOLLOW FOR MORE" ONLY, NO LOGOS/PILLS) ---
    if layout == "closing_cta":
        btn_w, btn_h = 680, 128
        bx1, bx2 = (WIDTH - btn_w) // 2, (WIDTH + btn_w) // 2
        by1, by2 = (HEIGHT - btn_h) // 2, (HEIGHT + btn_h) // 2
        draw.rounded_rectangle(
            [bx1, by1, bx2, by2],
            radius=64,
            fill=accent_rgb + (255,),
        )
        cta_text = "FOLLOW FOR MORE"
        cta_font = fit_single_line(draw, cta_text, FONT_BOLD_PATH, 42, 24, btn_w - 80)
        draw.text(
            (WIDTH // 2, HEIGHT // 2),
            cta_text,
            fill=base_rgb + (255,),
            font=cta_font,
            anchor="mm",
        )
        img.convert("RGB").save(img_path, format="PNG")
        return img_path

    # --- TOP & BOTTOM BROADCAST PROGRESS BARS ---
    top_fill = WIDTH if music_mode == "artists_to_listen" else int(WIDTH * (idx / SLIDE_COUNT))
    draw.rectangle([0, 0, WIDTH, 10], fill=(255, 255, 255, 30))
    draw.rectangle([0, 0, top_fill, 10], fill=accent_rgb + (255,))
    draw.rectangle([SAFE_X, HEIGHT - SAFE_BOTTOM + 40, WIDTH - SAFE_X, HEIGHT - SAFE_BOTTOM + 44], fill=accent_rgb + (90,))

    # --- TOP-LEFT CATEGORY PILL BADGE (AUTO-FIT, NO LOGOS OR SLIDE NUMBERS) ---
    pill_y = SAFE_TOP
    pill_label = topic_label
    pill_font = fit_single_line(draw, pill_label, FONT_BOLD_PATH, 24, 16, CONTENT_W - 64)
    pb = draw.textbbox((0, 0), pill_label, font=pill_font)
    pill_w = min(CONTENT_W, max(360, (pb[2] - pb[0]) + 64))
    draw.rounded_rectangle(
        [SAFE_X, pill_y, SAFE_X + pill_w, pill_y + 54],
        radius=27,
        fill=card_rgb + (235,),
        outline=accent_rgb + (240,),
        width=2,
    )
    draw.text(
        (SAFE_X + pill_w // 2, pill_y + 27),
        pill_label,
        fill=accent_rgb + (255,),
        font=pill_font,
        anchor="mm",
    )

    # --- DEDICATED SLIDE 1: TITLE COVER ---
    if layout == "title_cover":
        if is_this_or_that:
            title_display = "THIS OR THAT"
        elif music_mode == "music_trivia":
            title_display = "MUSIC TRIVIA"
        elif topic_id == "legendary_goalscorers":
            title_display = "LEGENDARY GOALSCORERS"
        else:
            title_display = headline.upper()

        title_font, title_text = fit_text_block(
            draw, title_display, FONT_BOLD_PATH, 96, 48, CONTENT_W, max_height=340, max_lines=3, line_spacing=16
        )
        title_y = int(HEIGHT * 0.34)
        draw.line([(SAFE_X + 60, title_y - 44), (WIDTH - SAFE_X - 60, title_y - 44)], fill=accent_rgb + (120,), width=2)
        draw.multiline_text(
            (WIDTH // 2, title_y),
            title_text,
            fill=(255, 255, 255),
            font=title_font,
            spacing=16,
            anchor="ma",
            align="center",
        )
        tb = draw.multiline_textbbox((WIDTH // 2, title_y), title_text, font=title_font, spacing=16, anchor="ma", align="center")
        div_y = tb[3] + 44
        if is_this_or_that:
            draw.rounded_rectangle([WIDTH // 2 - 140, div_y, WIDTH // 2 - 6, div_y + 10], radius=5, fill=accent_rgb + (255,))
            draw.rounded_rectangle([WIDTH // 2 + 6, div_y, WIDTH // 2 + 140, div_y + 10], radius=5, fill=alt_accent_rgb + (255,))
        else:
            draw.rounded_rectangle([WIDTH // 2 - 110, div_y, WIDTH // 2 + 110, div_y + 10], radius=5, fill=accent_rgb + (255,))

        sub_font, wrapped_sub = fit_text_block(
            draw, subtext, FONT_REG_PATH, 38, 22, CONTENT_W - 40, max_height=180, max_lines=3, line_spacing=12
        )
        draw.multiline_text(
            (WIDTH // 2, div_y + 52),
            wrapped_sub,
            fill=accent2_rgb,
            font=sub_font,
            spacing=12,
            anchor="ma",
            align="center",
        )
        img.convert("RGB").save(img_path, format="PNG")
        return img_path

    # --- CONTENT SLIDES (2 to SLIDE_COUNT-1) ---
    head_y = pill_y + 96
    head_start = 96 if layout == "editorial_spotlight_list" else 72
    head_font, wrapped_head = fit_text_block(
        draw, headline.upper(), FONT_BOLD_PATH, head_start, 36, CONTENT_W, max_height=220, max_lines=2, line_spacing=10
    )
    draw.multiline_text((SAFE_X, head_y), wrapped_head, fill=(255, 255, 255), font=head_font, spacing=10)

    bbox = draw.multiline_textbbox((SAFE_X, head_y), wrapped_head, font=head_font, spacing=10)
    bar_y = bbox[3] + 18
    draw.rounded_rectangle([SAFE_X, bar_y, SAFE_X + 140, bar_y + 8], radius=4, fill=accent_rgb + (255,))

    card_top = bar_y + 40

    if layout == "artist_songs_list":
        songs = bars[:5] if bars else [{"label": headline}]
        row_h = 98
        card_bottom = min(card_top + 48 + len(songs) * row_h, HEIGHT - SAFE_BOTTOM - 80)
        draw.rounded_rectangle(
            [SAFE_X, card_top, WIDTH - SAFE_X, card_bottom],
            radius=28,
            fill=card_rgb + (215,),
            outline=accent_rgb + (185,),
            width=2,
        )
        for b_i, item in enumerate(songs):
            ry = card_top + 24 + b_i * row_h
            cy = ry + row_h // 2
            draw.ellipse([SAFE_X + 42, cy - 7, SAFE_X + 56, cy + 7], fill=accent_rgb + (255,))
            song_title = str(item.get("label", "")).strip().upper()
            song_font = fit_single_line(draw, song_title, FONT_BOLD_PATH, 32, 18, CONTENT_W - 122)
            draw.text((SAFE_X + 82, cy), song_title, fill=(255, 255, 255), font=song_font, anchor="lm")
            if b_i < len(songs) - 1:
                draw.line([(SAFE_X + 40, ry + row_h - 4), (WIDTH - SAFE_X - 40, ry + row_h - 4)], fill=(255, 255, 255, 28), width=1)
        sub_y = None

    elif layout == "editorial_timeline":
        items = bars[:5] if bars else [{"label": headline, "value": hero_stat or "FACT"}]
        draw.line([(SAFE_X, card_top), (WIDTH - SAFE_X, card_top)], fill=accent_rgb + (135,), width=2)
        spine_top = card_top + 48
        spine_x = WIDTH // 2
        row_step = 94
        spine_bottom = min(spine_top + max(1, len(items) - 1) * row_step, HEIGHT - SAFE_BOTTOM - 170)
        half_col_w = (CONTENT_W // 2) - 56

        draw.line([(spine_x, spine_top), (spine_x, spine_bottom)], fill=accent_rgb + (190,), width=3)
        for b_i, item in enumerate(items):
            ny = spine_top + b_i * row_step
            if ny > spine_bottom + 20:
                break
            draw.ellipse([spine_x - 10, ny - 10, spine_x + 10, ny + 10], fill=accent_rgb + (255,), outline=(255, 255, 255, 230), width=2)
            lbl = str(item.get("label", "")).strip().upper()
            val = str(item.get("value", "")).strip().upper()
            val_font = fit_single_line(draw, val, FONT_BOLD_PATH, 30, 16, half_col_w)
            lbl_font = fit_single_line(draw, lbl, FONT_REG_PATH, 26, 15, half_col_w)
            if b_i % 2 == 0:
                draw.line([(spine_x - 12, ny), (spine_x - 36, ny)], fill=accent_rgb + (140,), width=2)
                draw.text((spine_x - 48, ny - 14), val, fill=accent_rgb + (255,), font=val_font, anchor="rm")
                draw.text((spine_x - 48, ny + 20), lbl, fill=(255, 255, 255, 235), font=lbl_font, anchor="rm")
            else:
                draw.line([(spine_x + 12, ny), (spine_x + 36, ny)], fill=accent_rgb + (140,), width=2)
                draw.text((spine_x + 48, ny - 14), val, fill=accent_rgb + (255,), font=val_font, anchor="lm")
                draw.text((spine_x + 48, ny + 20), lbl, fill=(255, 255, 255, 235), font=lbl_font, anchor="lm")

        rule_bottom = spine_bottom + 54
        draw.line([(SAFE_X, rule_bottom), (WIDTH - SAFE_X, rule_bottom)], fill=accent_rgb + (135,), width=2)
        sub_y = rule_bottom + 28

    elif layout == "diagonal_vs_split":
        split_h = 560
        split_bottom = min(card_top + split_h, HEIGHT - SAFE_BOTTOM - 125)
        half_w = int(CONTENT_W * 0.56)

        draw.rounded_rectangle([SAFE_X - 4, card_top - 4, WIDTH - SAFE_X + 4, split_bottom + 4], radius=30, fill=(255, 255, 255, 10))
        draw.polygon([(SAFE_X, card_top), (WIDTH - SAFE_X, card_top), (SAFE_X, split_bottom)], fill=accent_rgb + (46,))
        draw.polygon([(WIDTH - SAFE_X, card_top), (WIDTH - SAFE_X, split_bottom), (SAFE_X, split_bottom)], fill=alt_accent_rgb + (50,))
        draw.line([(SAFE_X, split_bottom), (WIDTH - SAFE_X, card_top)], fill=(255, 255, 255, 215), width=5)
        draw.rounded_rectangle([SAFE_X, card_top, WIDTH - SAFE_X, split_bottom], radius=28, outline=accent_rgb + (195,), width=2)

        left_lbl = str(bars[0]["label"]).strip().upper() if len(bars) >= 1 else "PLAYER ONE"
        left_val = str(bars[0]["value"]).strip().upper() if len(bars) >= 1 else (hero_stat or "STAR").upper()
        right_lbl = str(bars[1]["label"]).strip().upper() if len(bars) >= 2 else "PLAYER TWO"
        right_val = str(bars[1]["value"]).strip().upper() if len(bars) >= 2 else "STAR"

        draw.rounded_rectangle([SAFE_X + 34, card_top + 34, SAFE_X + 190, card_top + 76], radius=21, fill=card_rgb + (235,), outline=accent_rgb + (220,), width=2)
        draw.text((SAFE_X + 112, card_top + 55), "PLAYER A", fill=accent_rgb + (255,), font=fonts["badge"], anchor="mm")
        left_font, left_wrapped = fit_text_block(draw, left_lbl, FONT_BOLD_PATH, 42, 22, half_w, max_lines=2, line_spacing=6)
        draw.multiline_text((SAFE_X + 36, card_top + 96), left_wrapped, fill=(255, 255, 255), font=left_font, spacing=6)
        left_val_font = fit_single_line(draw, left_val, FONT_BOLD_PATH, 30, 18, half_w)
        draw.text((SAFE_X + 36, card_top + 210), left_val, fill=accent_rgb + (255,), font=left_val_font, anchor="lm")

        draw.rounded_rectangle([WIDTH - SAFE_X - 190, split_bottom - 76, WIDTH - SAFE_X - 34, split_bottom - 34], radius=21, fill=card_rgb + (235,), outline=alt_accent_rgb + (220,), width=2)
        draw.text((WIDTH - SAFE_X - 112, split_bottom - 55), "PLAYER B", fill=alt_accent_rgb + (255,), font=fonts["badge"], anchor="mm")
        right_val_font = fit_single_line(draw, right_val, FONT_BOLD_PATH, 30, 18, half_w)
        draw.text((WIDTH - SAFE_X - 36, split_bottom - 210), right_val, fill=alt_accent_rgb + (255,), font=right_val_font, anchor="rm")
        right_font, right_wrapped = fit_text_block(draw, right_lbl, FONT_BOLD_PATH, 42, 22, half_w, max_lines=2, line_spacing=6)
        draw.multiline_text((WIDTH - SAFE_X - 36, split_bottom - 170), right_wrapped, fill=(255, 255, 255), font=right_font, spacing=6, anchor="ra", align="right")

        cx, cy = WIDTH // 2, (card_top + split_bottom) // 2
        draw.ellipse([cx - 82, cy - 82, cx + 82, cy + 82], fill=(255, 255, 255, 26))
        draw.ellipse([cx - 68, cy - 68, cx + 68, cy + 68], fill=card_rgb + (250,), outline=(255, 255, 255, 245), width=3)
        draw.ellipse([cx - 58, cy - 58, cx + 58, cy + 58], outline=accent_rgb + (180,), width=2)
        draw.text((cx, cy), "VS", fill=accent2_rgb + (255,), font=fonts["vs"], anchor="mm")
        sub_y = split_bottom + 40

    elif layout == "weekend_scoreboard":
        row_y = card_top
        rows = bars[:5] if bars else [{"label": headline, "value": hero_stat}]
        row_h = 84
        for item in rows:
            raw_lbl = str(item.get("label", "")).strip().upper()
            val = str(item.get("value", "")).strip().upper()
            if " VS " in raw_lbl:
                home, away = raw_lbl.split(" VS ", 1)
            else:
                home, away = raw_lbl, ""

            draw.rounded_rectangle([SAFE_X, row_y, WIDTH - SAFE_X, row_y + row_h], radius=14, fill=card_rgb + (215,), outline=accent_rgb + (130,), width=2)
            box_w = 152
            cx = WIDTH // 2
            draw.rounded_rectangle([cx - box_w // 2, row_y + 12, cx + box_w // 2, row_y + row_h - 12], radius=10, fill=accent_rgb + (235,))
            val_font = fit_single_line(draw, val, FONT_BOLD_PATH, 28, 15, box_w - 20)
            draw.text((cx, row_y + row_h // 2), val, fill=base_rgb + (255,), font=val_font, anchor="mm")
            side_w = (cx - box_w // 2) - SAFE_X - 36
            if away:
                home_font = fit_single_line(draw, home, FONT_BOLD_PATH, 26, 15, side_w)
                away_font = fit_single_line(draw, away, FONT_BOLD_PATH, 26, 15, side_w)
                draw.text((cx - box_w // 2 - 20, row_y + row_h // 2), home, fill=(255, 255, 255), font=home_font, anchor="rm")
                draw.text((cx + box_w // 2 + 20, row_y + row_h // 2), away, fill=(255, 255, 255), font=away_font, anchor="lm")
            else:
                home_font = fit_single_line(draw, home, FONT_BOLD_PATH, 26, 15, side_w)
                draw.text((SAFE_X + 26, row_y + row_h // 2), home, fill=(255, 255, 255), font=home_font, anchor="lm")
            row_y += row_h + 16
        sub_y = row_y + 18

    elif layout == "editorial_spotlight_list":
        items = bars[:5] if bars else [{"label": headline, "value": hero_stat}]
        row_h = 84
        card_bottom = min(card_top + 28 + len(items) * row_h, HEIGHT - SAFE_BOTTOM - 125)
        draw.rounded_rectangle([SAFE_X, card_top, WIDTH - SAFE_X, card_bottom], radius=24, fill=card_rgb + (215,), outline=accent_rgb + (185,), width=2)
        for b_i, item in enumerate(items):
            ry = card_top + 20 + b_i * row_h
            lbl_text = str(item.get("label", "")).strip().upper()
            val_text = str(item.get("value", "")).strip().upper()
            val_w = 180 if val_text else 0
            lbl_font = fit_single_line(draw, lbl_text, FONT_BOLD_PATH, 28, 16, CONTENT_W - 130 - val_w)
            val_font = fit_single_line(draw, val_text, FONT_BOLD_PATH, 28, 16, 170)
            draw.text((SAFE_X + 34, ry + 36), f"{b_i + 1}.", fill=accent_rgb + (255,), font=fonts["label"], anchor="lm")
            draw.text((SAFE_X + 84, ry + 36), lbl_text, fill=(255, 255, 255), font=lbl_font, anchor="lm")
            if val_text:
                draw.text((WIDTH - SAFE_X - 30, ry + 36), val_text, fill=accent2_rgb + (235,), font=val_font, anchor="rm")
            if b_i < len(items) - 1:
                draw.line([(SAFE_X + 30, ry + row_h - 6), (WIDTH - SAFE_X - 30, ry + row_h - 6)], fill=(255, 255, 255, 28), width=1)
        sub_y = card_bottom + 34

    elif layout == "glass_release_chart":
        items = bars[:5] if bars else [{"label": headline, "value": hero_stat}]
        frame_bottom = min(card_top + 36 + len(items) * 90, HEIGHT - SAFE_BOTTOM - 120)
        draw.rounded_rectangle([SAFE_X - 10, card_top - 10, WIDTH - SAFE_X + 10, frame_bottom + 10], radius=30, fill=(255, 255, 255, 10), outline=accent_rgb + (155,), width=2)
        ry = card_top + 12
        for item in items:
            lbl_text = str(item.get("label", "")).strip().upper()
            val_text = str(item.get("value", "")).strip().upper()
            val_w = 180 if val_text else 0
            lbl_font = fit_single_line(draw, lbl_text, FONT_BOLD_PATH, 28, 16, CONTENT_W - 100 - val_w)
            val_font = fit_single_line(draw, val_text, FONT_BOLD_PATH, 28, 16, 170)
            draw.rounded_rectangle([SAFE_X + 12, ry, WIDTH - SAFE_X - 12, ry + 72], radius=36, fill=card_rgb + (225,), outline=(255, 255, 255, 45), width=1)
            draw.text((SAFE_X + 44, ry + 36), lbl_text, fill=(255, 255, 255), font=lbl_font, anchor="lm")
            if val_text:
                draw.text((WIDTH - SAFE_X - 44, ry + 36), val_text, fill=accent_rgb + (255,), font=val_font, anchor="rm")
            ry += 88
        sub_y = frame_bottom + 34

    elif layout in ("scoreboard_bars", "equalizer_bars", "pulse_bars") and len(bars) >= 2:
        card_bottom = min(card_top + 460, HEIGHT - SAFE_BOTTOM - 120)
        draw.rounded_rectangle([SAFE_X, card_top, WIDTH - SAFE_X, card_bottom], radius=28 if layout != "scoreboard_bars" else 16, fill=card_rgb + (210,), outline=accent_rgb + (175,), width=2)
        row_h = (card_bottom - card_top - 60) // len(bars[:3])
        for b_i, item in enumerate(bars[:3]):
            ry = card_top + 40 + b_i * row_h
            lbl = f"{b_i + 1}. {str(item.get('label', '')).strip().upper()}"
            val = str(item.get("value", "")).strip().upper()
            pct = max(20, min(100, int(item.get("percent", 75))))
            val_w = 180 if val else 0
            lbl_font = fit_single_line(draw, lbl, FONT_BOLD_PATH, 28, 16, CONTENT_W - 88 - val_w)
            val_font = fit_single_line(draw, val, FONT_BOLD_PATH, 28, 16, 170)
            draw.text((SAFE_X + 36, ry), lbl, fill=(255, 255, 255), font=lbl_font, anchor="lm")
            if val:
                draw.text((WIDTH - SAFE_X - 36, ry), val, fill=accent_rgb + (255,), font=val_font, anchor="rm")
            track_y = ry + 32
            track_w = CONTENT_W - 72
            fill_w = int(track_w * (pct / 100.0))
            if layout == "scoreboard_bars":
                draw.rectangle([SAFE_X + 36, track_y, SAFE_X + 36 + track_w, track_y + 18], fill=(255, 255, 255, 35))
                draw.rectangle([SAFE_X + 36, track_y, SAFE_X + 36 + fill_w, track_y + 18], fill=accent_rgb + (255,))
            elif layout == "pulse_bars":
                segs = 14
                seg_w = (track_w - (segs - 1) * 6) // segs
                filled_segs = max(1, int(segs * (pct / 100.0)))
                for sg in range(segs):
                    sx = SAFE_X + 36 + sg * (seg_w + 6)
                    col = accent_rgb + (255,) if sg < filled_segs else (255, 255, 255, 30)
                    draw.rounded_rectangle([sx, track_y, sx + seg_w, track_y + 24], radius=4, fill=col)
            else:
                draw.rounded_rectangle([SAFE_X + 36, track_y, SAFE_X + 36 + track_w, track_y + 22], radius=11, fill=(255, 255, 255, 35))
                draw.rounded_rectangle([SAFE_X + 36, track_y, SAFE_X + 36 + fill_w, track_y + 22], radius=11, fill=accent_rgb + (255,))
        sub_y = card_bottom + 42

    elif layout in ("fixture_list", "chart_countdown", "rhythm_list"):
        row_y = card_top + 10
        points = bars[:3] if len(bars) >= 2 else [{"label": headline, "value": hero_stat}]
        for b_i, item in enumerate(points):
            rad = 10 if layout == "fixture_list" else 24
            draw.rounded_rectangle([SAFE_X, row_y, WIDTH - SAFE_X, row_y + 120], radius=rad, fill=card_rgb + (210,), outline=accent_rgb + (120 if layout == "rhythm_list" else 55,), width=2)
            if layout == "fixture_list":
                draw.rectangle([SAFE_X, row_y, SAFE_X + 10, row_y + 120], fill=accent_rgb + (255,))
            tag = f"#{b_i + 1}" if layout == "chart_countdown" else f"0{b_i + 1}"
            lbl_text = str(item.get("label", "")).strip().upper()
            val_text = str(item.get("value", "")).strip().upper()
            val_w = 180 if val_text else 0
            lbl_font = fit_single_line(draw, lbl_text, FONT_BOLD_PATH, 28, 16, CONTENT_W - 200 - val_w)
            val_font = fit_single_line(draw, val_text, FONT_BOLD_PATH, 28, 16, 170)
            draw.text((SAFE_X + 44, row_y + 60), tag, fill=accent_rgb + (255,), font=fonts["num"], anchor="lm")
            draw.text((SAFE_X + 148, row_y + 60), lbl_text, fill=(255, 255, 255), font=lbl_font, anchor="lm")
            if val_text:
                draw.text((WIDTH - SAFE_X - 36, row_y + 60), val_text, fill=accent2_rgb + (235,), font=val_font, anchor="rm")
            row_y += 144
        sub_y = row_y + 24

    elif layout in ("tactical_split", "dual_chart_split", "crossover_split"):
        box_w = (CONTENT_W - 28) // 2
        card_h = 300
        rad = 12 if layout == "tactical_split" else 28
        left_val = (str(bars[0]["value"]).strip() if len(bars) >= 1 else hero_stat).upper()
        left_lbl = (str(bars[0]["label"]).strip() if len(bars) >= 1 else cfg["label"]).upper()
        right_val = (str(bars[1]["value"]).strip() if len(bars) >= 2 else "STAT").upper()
        right_lbl = (str(bars[1]["label"]).strip() if len(bars) >= 2 else "RANK").upper()

        left_val_font = fit_single_line(draw, left_val, FONT_BOLD_PATH, 50, 22, box_w - 40)
        left_lbl_font = fit_single_line(draw, left_lbl, FONT_BOLD_PATH, 24, 15, box_w - 36)
        right_val_font = fit_single_line(draw, right_val, FONT_BOLD_PATH, 50, 22, box_w - 40)
        right_lbl_font = fit_single_line(draw, right_lbl, FONT_BOLD_PATH, 24, 15, box_w - 36)

        draw.rounded_rectangle([SAFE_X, card_top, SAFE_X + box_w, card_top + card_h], radius=rad, fill=card_rgb + (215,), outline=accent_rgb + (185,), width=2)
        draw.text((SAFE_X + box_w // 2, card_top + 115), left_val, fill=accent_rgb + (255,), font=left_val_font, anchor="mm")
        draw.text((SAFE_X + box_w // 2, card_top + 210), left_lbl, fill=accent2_rgb + (220,), font=left_lbl_font, anchor="mm")

        rx = SAFE_X + box_w + 28
        draw.rounded_rectangle([rx, card_top, rx + box_w, card_top + card_h], radius=rad, fill=card_rgb + (215,), outline=(255, 255, 255, 70), width=2)
        draw.text((rx + box_w // 2, card_top + 115), right_val, fill=(255, 255, 255), font=right_val_font, anchor="mm")
        draw.text((rx + box_w // 2, card_top + 210), right_lbl, fill=accent2_rgb + (220,), font=right_lbl_font, anchor="mm")
        sub_y = card_top + card_h + 52

    else:
        card_h = 340
        draw.rounded_rectangle([SAFE_X, card_top, WIDTH - SAFE_X, card_top + card_h], radius=30, fill=card_rgb + (210,), outline=accent_rgb + (200,), width=2)
        if layout == "vinyl_spotlight":
            cx, cy = WIDTH // 2, card_top + card_h // 2
            for ring in (120, 140, 160):
                draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring], outline=accent_rgb + (45,), width=2)
        elif layout == "stage_spotlight":
            draw.line([(SAFE_X + 60, card_top + 36), (WIDTH - SAFE_X - 60, card_top + 36)], fill=accent_rgb + (180,), width=4)
            draw.line([(SAFE_X + 60, card_top + card_h - 36), (WIDTH - SAFE_X - 60, card_top + card_h - 36)], fill=accent_rgb + (180,), width=4)
        hero_display = (hero_stat or "FACT").upper()
        hero_font = fit_single_line(draw, hero_display, FONT_BOLD_PATH, 118, 34, CONTENT_W - 80)
        draw.text((WIDTH // 2, card_top + card_h // 2), hero_display, fill=accent_rgb + (255,), font=hero_font, anchor="mm")
        sub_y = card_top + card_h + 52

    if sub_y is not None and subtext:
        max_sub_h = max(60, (HEIGHT - SAFE_BOTTOM) - sub_y - 24)
        sub_font, fitted_sub = fit_text_block(
            draw, subtext, FONT_REG_PATH, 38, 20, CONTENT_W, max_height=max_sub_h, max_lines=3, line_spacing=10
        )
        draw.multiline_text((SAFE_X, sub_y), fitted_sub, fill=accent2_rgb, font=sub_font, spacing=10)

    img.convert("RGB").save(img_path, format="PNG")
    return img_path


def pick_audio_track() -> Path | None:
    if not SOUNDS_DIR.exists():
        return None
    tracks = list(SOUNDS_DIR.glob("*.mp3"))
    return random.choice(tracks) if tracks else None


def compile_video(slides: list[Path], durations: list[float], out_mp4: Path) -> Path:
    xfade_styles = ["slideleft", "fadeblack", "wipeleft", "smoothleft"]
    inputs = []
    filter_parts = []

    for i, (s, dur) in enumerate(zip(slides, durations)):
        frames = int(round(dur * FPS))
        zoom_step = round(0.05 / max(1, frames), 6)
        inputs += ["-loop", "1", "-t", str(dur), "-i", str(s.resolve())]
        filter_parts.append(
            f"[{i}:v]scale=1200:-1,"
            f"zoompan=z='min(zoom+{zoom_step},1.05)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"setsar=1,format=yuv420p[v{i}]"
        )

    prev = "v0"
    running_offset = durations[0]
    for i in range(1, len(slides)):
        offset = round(running_offset - TRANSITION_DUR, 2)
        trans = xfade_styles[(i - 1) % len(xfade_styles)]
        out_label = f"xf{i}"
        filter_parts.append(
            f"[{prev}][v{i}]xfade=transition={trans}:duration={TRANSITION_DUR}:offset={offset}[{out_label}]"
        )
        prev = out_label
        running_offset = offset + durations[i]

    total_sec = round(sum(durations) - (len(slides) - 1) * TRANSITION_DUR, 2)
    audio = pick_audio_track()
    audio_idx = len(slides)

    cmd = ["ffmpeg", "-y", *inputs]
    if audio:
        cmd += ["-stream_loop", "-1", "-i", str(audio)]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]

    cmd += [
        "-filter_complex", ";".join(filter_parts),
        "-map", f"[{prev}]",
        "-map", f"{audio_idx}:a",
        "-t", str(total_sec),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return out_mp4


def upload_to_catbox(file_path: Path) -> str:
    subprocess.run(
        ["gh", "release", "create", "latest", "--title", "Latest Video", "--notes", "Auto-generated"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["gh", "release", "upload", "latest", str(file_path), "--clobber"],
        check=True,
    )
    repo = os.environ["GITHUB_REPOSITORY"]
    return f"https://github.com/{repo}/releases/download/latest/{file_path.name}"


def send_to_webhook(video_path: Path, plan: dict):
    raw_caption = plan["caption"].strip()
    caption = strip_engagement_sentences(raw_caption)
    if not caption:
        caption = plan["topic"].strip()

    clean_keywords = [kw.lstrip("#").strip() for kw in plan.get("keywords", []) if kw.strip()]
    keywords_str = ", ".join(clean_keywords)
    full_caption = f"{caption}\n\n{keywords_str}" if keywords_str else caption

    video_url = upload_to_catbox(video_path)
    print(f"Uploaded video URL: {video_url}")

    resp = requests.post(
        POST_WEBHOOK_URL,
        json={
            "topic": plan["topic"],
            "caption": full_caption,
            "keywords": clean_keywords,
            "is_aigc": "false",
            "video_url": video_url,
        },
        timeout=60,
    )
    resp.raise_for_status()
    print(f"Published to webhook ({resp.status_code}): {plan['topic']}")


if __name__ == "__main__":
    history = load_history()
    topic_id, category, is_this_or_that, music_mode = pick_topic_and_category()
    print(f"[{NOW_WAT.isoformat()}] Selected topic: {topic_id} | Category: {category}")

    plan, history = generate_verified_plan(
        topic_id,
        category,
        history,
        is_this_or_that=is_this_or_that,
        music_mode=music_mode,
    )

    themes = THEMES.copy()
    textures = TEXTURES.copy()
    layouts = CATEGORY_CONFIG[category]["layouts"].copy()

    # Prevent repeating the exact previous theme + texture combo
    random.shuffle(themes)
    random.shuffle(textures)
    if history.get("last_design_combo") == f"{themes[0]['name']}|{textures[0]}":
        themes.append(themes.pop(0))
        textures.append(textures.pop(0))
    history["last_design_combo"] = f"{themes[0]['name']}|{textures[0]}"

    # Prevent repeating the previous layout (and double-ensure diagonal_vs_split is only for THIS OR THAT)
    available_layouts = [
        l for l in layouts
        if l != history.get("last_layout") and (is_this_or_that or l != "diagonal_vs_split")
    ]
    random.shuffle(available_layouts)
    history["last_layout"] = available_layouts[0]
    save_history(history)

    print(f"Verified topic: {plan['topic']}")

    slide_paths = []
    slide_durations = []
    for i, s in enumerate(plan["slides"]):
        slide_num = i + 1
        if slide_num == 1:
            chosen_layout = "title_cover"
            slide_durations.append(TITLE_SLIDE_DURATION)
        elif slide_num == SLIDE_COUNT:
            chosen_layout = "closing_cta"
            slide_durations.append(CLOSING_SLIDE_DURATION)
        elif is_this_or_that:
            chosen_layout = "diagonal_vs_split"
            slide_durations.append(SLIDE_DURATION)
        elif music_mode == "artists_to_listen":
            chosen_layout = "artist_songs_list"
            slide_durations.append(SLIDE_DURATION)
        elif music_mode == "music_trivia":
            chosen_layout = "stage_spotlight" if category == "afrobeats" else "vinyl_spotlight"
            slide_durations.append(SLIDE_DURATION)
        else:
            chosen_layout = available_layouts[i % len(available_layouts)]
            slide_durations.append(SLIDE_DURATION)

        slide_paths.append(
            build_slide_image(
                s,
                slide_num,
                topic_id,
                category,
                themes[i % len(themes)],
                themes[(i + 5) % len(themes)],
                textures[i % len(textures)],
                chosen_layout,
                is_this_or_that=is_this_or_that,
                music_mode=music_mode,
            )
        )

    output_mp4 = OUT_DIR / "final_tiktok.mp4"
    compile_video(slide_paths, slide_durations, output_mp4)
    send_to_webhook(output_mp4, plan)
