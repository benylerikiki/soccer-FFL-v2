import streamlit as st
import pandas as pd
import os
import shutil
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from PIL import Image, ImageChops, ImageDraw, ImageFont
import io
import itertools
import re
import base64
import random
from datetime import datetime

from db_sync import (
    DEFAULT_PHOTO_SIZE_PCT,
    DEFAULT_PHOTO_X_PCT,
    DEFAULT_PHOTO_Y_PCT,
    import_generations_config_excel,
    init_database,
    insert_history_match,
    load_cards_config_df,
    load_generations_config_df,
    load_history_df,
    load_injuries_states_df,
    load_jokers_df,
    load_players_df,
    push_db_to_github,
    save_cards_config_df,
    save_generations_config_df,
    save_injuries_states_df,
    save_jokers_df,
    save_players_df,
    text_to_score,
)

# Fichiers et dossiers requis
DEFAULT_FONT_PATH = 'FootballAttack.otf'
LOGO_PATH = 'icon_ffl.png'
IMAGE_PATH = 'Intro.jpeg'
FUT_CARDS_DIR = 'cards_fut'
CARTE_FUT_DIR = 'carte_fut'
CARTE_FUT_PREV_DIR = 'cartes_fut_prev'
PHOTO_JOUEUR_DIR = 'photo_joueur'
FONTS_DIR = 'fonts'

os.makedirs(FUT_CARDS_DIR, exist_ok=True)
os.makedirs(CARTE_FUT_DIR, exist_ok=True)
os.makedirs(CARTE_FUT_PREV_DIR, exist_ok=True)
os.makedirs(PHOTO_JOUEUR_DIR, exist_ok=True)
os.makedirs(FONTS_DIR, exist_ok=True)

if os.path.exists(DEFAULT_FONT_PATH):
    dest_default = os.path.join(FONTS_DIR, DEFAULT_FONT_PATH)
    if not os.path.exists(dest_default):
        shutil.copyfile(DEFAULT_FONT_PATH, dest_default)

init_database()

FIELD_THEMES = {
    "🌿 Pelouse Tondue (Pro)": {
        "bg": "#1b5e38",
        "stripe_light": "#227344",
        "stripe_dark": "#185432",
        "line_color": "#ffffff",
        "line_alpha": 0.92,
        "glow": False,
        "vignette": True,
    },
    "🏟️ Stade de Nuit (Projecteurs)": {
        "bg": "#0f3825",
        "stripe_light": "#154931",
        "stripe_dark": "#0c2e1e",
        "line_color": "#f4fbf7",
        "line_alpha": 0.95,
        "glow": True,
        "vignette": True,
    },
    "🏙️ Futsal / Bitume Urbain": {
        "bg": "#1e242b",
        "stripe_light": "#252d36",
        "stripe_dark": "#1a2026",
        "line_color": "#38bdf8",
        "line_alpha": 0.9,
        "glow": True,
        "vignette": False,
    },
    "🔥 Rouge & Carbone (FFL Dark)": {
        "bg": "#1a1417",
        "stripe_light": "#24191e",
        "stripe_dark": "#140f12",
        "line_color": "#f8fafc",
        "line_alpha": 0.9,
        "glow": False,
        "vignette": True,
    },
    "🌅 Coucher de Soleil / Synthé": {
        "bg": "#163a4a",
        "stripe_light": "#1c495d",
        "stripe_dark": "#112e3b",
        "line_color": "#fde68a",
        "line_alpha": 0.9,
        "glow": False,
        "vignette": True,
    },
}


def clamp_attr(val: int) -> int:
    return max(1, min(10, int(val)))


def apply_modifiers_to_players(players_list: list, modifiers_by_player: dict) -> list:
    """Retourne une copie des joueurs avec les malus/bonus d'attributs appliqués (bornés 1..10)."""
    adjusted = []
    for p in players_list:
        p_copy = dict(p)
        name = str(p_copy.get("Nom du Joueur", ""))
        base_att = text_to_score(p_copy.get("Attaque", 5))
        base_def = text_to_score(p_copy.get("Défense", 5))
        base_gk = text_to_score(p_copy.get("Gardien", 1))
        base_col = text_to_score(p_copy.get("Collectif", 5))

        mod = modifiers_by_player.get(name, {})
        d_att = int(mod.get("delta_att", 0))
        d_def = int(mod.get("delta_def", 0))
        d_gk = int(mod.get("delta_gk", 0))
        d_col = int(mod.get("delta_col", 0))

        p_copy["Attaque_Base"] = base_att
        p_copy["Défense_Base"] = base_def
        p_copy["Gardien_Base"] = base_gk
        p_copy["Collectif_Base"] = base_col

        p_copy["Attaque"] = clamp_attr(base_att + d_att)
        p_copy["Défense"] = clamp_attr(base_def + d_def)
        p_copy["Gardien"] = clamp_attr(base_gk + d_gk)
        p_copy["Collectif"] = clamp_attr(base_col + d_col)
        p_copy["Etat_Label"] = mod.get("label", "")
        adjusted.append(p_copy)
    return adjusted


# --- AFFICHAGE SÉCURISÉ DES IMAGES ---
def safe_display_photo(image_path: str, caption: str = None, width: int = 100) -> bool:
    if not image_path or not os.path.exists(image_path):
        st.warning(f"⚠️ Fichier introuvable : `{image_path}`")
        return False
    try:
        with Image.open(image_path) as test_img:
            test_img.verify()
        with Image.open(image_path) as img:
            img.load()
            st.image(img.convert("RGBA"), caption=caption, width=width)
        return True
    except Exception as e:
        st.error(f"⚠️ Image corrompue ou illisible (`{os.path.basename(image_path)}`) : {e}")
        return False


# --- GESTION DES MINIATURES DE PRÉVISUALISATION (100px) ---
def resize_and_save_preview(source_path, target_dir=CARTE_FUT_PREV_DIR, target_width=100):
    try:
        filename = os.path.basename(source_path)
        target_path = os.path.join(target_dir, filename)
        if not os.path.exists(target_path):
            with Image.open(source_path) as test_img:
                test_img.verify()
            with Image.open(source_path) as img:
                img.load()
                w_percent = (target_width / float(img.size[0]))
                h_size = int(float(img.size[1]) * float(w_percent))
                img_resized = img.resize((target_width, h_size), Image.Resampling.LANCZOS)
                img_resized.save(target_path)
        return target_path
    except Exception:
        return source_path


def sync_all_previews():
    if os.path.exists(CARTE_FUT_DIR):
        for f in os.listdir(CARTE_FUT_DIR):
            if f.lower().endswith('.png'):
                resize_and_save_preview(os.path.join(CARTE_FUT_DIR, f))
    for default_c in ['card_blue.png', 'card_red.png', 'card_yellow.png']:
        if os.path.exists(default_c):
            resize_and_save_preview(default_c)


# --- GESTION DES JOUEURS & PHOTOS ---
def get_player_id(player_name: str) -> str:
    clean = re.sub(r'[^a-zA-Z0-9]', '_', str(player_name).strip().lower())
    return re.sub(r'_+', '_', clean).strip('_')


def get_player_photo_path(player_name: str) -> str:
    if not player_name:
        return None
    clean_name = re.sub(r'^joker\s+', '', str(player_name).strip().lower())
    pid = get_player_id(clean_name)

    for ext in ['.png', '.jpg', '.jpeg']:
        path = os.path.join(PHOTO_JOUEUR_DIR, f"{pid}{ext}")
        if os.path.exists(path):
            return path
        path_raw = os.path.join(PHOTO_JOUEUR_DIR, f"{get_player_id(player_name)}{ext}")
        if os.path.exists(path_raw):
            return path_raw
    return None


def get_card_generation(filename):
    base = os.path.basename(filename).lower()
    match = re.search(r'(fut[-]?\d+|fifa[-]?\d+|toty[-]?\d+|tots[-]?\d+|hero[-]?\d+|fc[-]?\d+)', base)
    if match:
        return match.group(1)
    parts = re.split(r'[-_]', base)
    return parts[0] if len(parts) > 0 else 'default'


def get_available_cards_list():
    available_cards = []
    if os.path.exists(CARTE_FUT_DIR):
        available_cards = sorted([os.path.join(CARTE_FUT_DIR, f) for f in os.listdir(CARTE_FUT_DIR) if f.lower().endswith('.png')])
    for default_c in ['card_blue.png', 'card_red.png', 'card_yellow.png']:
        if os.path.exists(default_c) and default_c not in available_cards:
            available_cards.append(default_c)
    if not available_cards:
        available_cards = ['card_blue.png', 'card_red.png', 'card_yellow.png']
    return available_cards


def pick_distinct_cards(pool_cards: list, fallback_cards: list = None, count: int = 3) -> list:
    unique_pool = []
    for c in (pool_cards or []):
        if c and os.path.exists(c) and c not in unique_pool:
            unique_pool.append(c)

    if len(unique_pool) >= count:
        return random.sample(unique_pool, count)

    chosen = list(unique_pool)
    for c in (fallback_cards or []):
        if len(chosen) >= count:
            break
        if c and os.path.exists(c) and c not in chosen:
            chosen.append(c)

    if not chosen:
        defaults = [d for d in ['card_blue.png', 'card_red.png', 'card_yellow.png'] if os.path.exists(d)]
        chosen = defaults or (pool_cards or [])[:1]

    while len(chosen) < count:
        chosen.append(chosen[-1])

    return chosen[:count]


def get_card_photo_params(card_path):
    card_name = os.path.basename(card_path)

    cfg_df = st.session_state.get('cards_config_df')
    if cfg_df is not None and not cfg_df.empty and "Carte" in cfg_df.columns:
        match = cfg_df[cfg_df["Carte"] == card_name]
        if not match.empty:
            row = match.iloc[0]
            return (
                float(row.get("Taille (%)", DEFAULT_PHOTO_SIZE_PCT)),
                float(row.get("Pos_X (%)", DEFAULT_PHOTO_X_PCT)),
                float(row.get("Pos_Y (%)", DEFAULT_PHOTO_Y_PCT)),
            )

    gen_name = get_card_generation(card_path).lower()
    gen_df = st.session_state.get('generations_config_df')
    if gen_df is not None and not gen_df.empty and "Génération" in gen_df.columns:
        g_match = gen_df[gen_df["Génération"].str.lower() == gen_name]
        if not g_match.empty:
            g_row = g_match.iloc[0]
            return (
                float(g_row.get("Taille (%)", DEFAULT_PHOTO_SIZE_PCT)),
                float(g_row.get("Pos_X (%)", DEFAULT_PHOTO_X_PCT)),
                float(g_row.get("Pos_Y (%)", DEFAULT_PHOTO_Y_PCT)),
            )

    return float(DEFAULT_PHOTO_SIZE_PCT), float(DEFAULT_PHOTO_X_PCT), float(DEFAULT_PHOTO_Y_PCT)


def save_match_to_history(df_t1, df_t2):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    t1_names = ", ".join(df_t1["Nom du Joueur"].tolist())
    t2_names = ", ".join(df_t2["Nom du Joueur"].tolist())

    t1_stats = (
        int(df_t1['Attaque'].apply(text_to_score).sum()),
        int(df_t1['Défense'].apply(text_to_score).sum()),
        int(df_t1['Gardien'].apply(text_to_score).sum()),
        int(df_t1['Collectif'].apply(text_to_score).sum()),
    )
    t2_stats = (
        int(df_t2['Attaque'].apply(text_to_score).sum()),
        int(df_t2['Défense'].apply(text_to_score).sum()),
        int(df_t2['Gardien'].apply(text_to_score).sum()),
        int(df_t2['Collectif'].apply(text_to_score).sum()),
    )

    match_id = f"Match_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    insert_history_match(
        match_id=match_id,
        now_str=now_str,
        t1_names=t1_names,
        t1_stats=t1_stats,
        t2_names=t2_names,
        t2_stats=t2_stats,
        team1_json=df_t1.to_json(orient="records"),
        team2_json=df_t2.to_json(orient="records"),
    )


sync_all_previews()

# --- CONFIGURATION DE LA PAGE ---
app_icon = "⚽"
if os.path.exists(LOGO_PATH):
    try:
        with Image.open(LOGO_PATH) as test_logo:
            test_logo.verify()
        app_icon = Image.open(LOGO_PATH).convert("RGBA")
    except Exception:
        app_icon = "⚽"

st.set_page_config(
    page_title="Soccer FFL Kompo",
    page_icon=app_icon,
    layout="wide",
)

# --- INITIALISATION SÉCURISÉE DES ÉTATS ---
if 'show_landing' not in st.session_state:
    st.session_state['show_landing'] = True

if "enter" in st.query_params:
    st.session_state['show_landing'] = False

if 'db_editor_version' not in st.session_state:
    st.session_state['db_editor_version'] = 0

if 'jokers_editor_version' not in st.session_state:
    st.session_state['jokers_editor_version'] = 0

if 'cards_cfg_editor_version' not in st.session_state:
    st.session_state['cards_cfg_editor_version'] = 0

if 'gen_cfg_editor_version' not in st.session_state:
    st.session_state['gen_cfg_editor_version'] = 0

if 'injuries_editor_version' not in st.session_state:
    st.session_state['injuries_editor_version'] = 0

if 'auto_selected' not in st.session_state:
    st.session_state.auto_selected = set()

if 'match_jokers_list' not in st.session_state:
    st.session_state.match_jokers_list = []

if 'match_modifiers' not in st.session_state:
    st.session_state.match_modifiers = {}

if 'field_theme' not in st.session_state:
    st.session_state['field_theme'] = "🌿 Pelouse Tondue (Pro)"

if 'teams_popup_source' not in st.session_state:
    st.session_state['teams_popup_source'] = "match"

if 'active_font_path' not in st.session_state:
    default_in_folder = os.path.join(FONTS_DIR, DEFAULT_FONT_PATH)
    if os.path.exists(default_in_folder):
        st.session_state['active_font_path'] = default_in_folder
    elif os.path.exists(DEFAULT_FONT_PATH):
        st.session_state['active_font_path'] = DEFAULT_FONT_PATH
    else:
        st.session_state['active_font_path'] = None

if 'players_df' not in st.session_state:
    st.session_state.players_df = load_players_df()

if 'jokers_db' not in st.session_state:
    st.session_state.jokers_db = load_jokers_df()

if 'cards_config_df' not in st.session_state:
    st.session_state.cards_config_df = load_cards_config_df()

if 'generations_config_df' not in st.session_state:
    st.session_state.generations_config_df = load_generations_config_df()

if 'injuries_states_df' not in st.session_state:
    st.session_state.injuries_states_df = load_injuries_states_df()

NUMERIC_OPTIONS = list(range(1, 11))

# ==========================================
# 2. CSS & STYLES
# ==========================================
if os.path.exists(LOGO_PATH):
    with open(LOGO_PATH, "rb") as f:
        icon_bytes = f.read()
    icon_b64 = base64.b64encode(icon_bytes).decode('utf-8')

    pwa_javascript_fix = f"""
        <script>
            var link = document.querySelector("link[rel*='icon']") || document.createElement('link');
            link.type = 'image/png';
            link.rel = 'shortcut icon';
            link.href = 'data:image/png;base64,{icon_b64}';
            document.getElementsByTagName('head')[0].appendChild(link);

            var appleLink = document.createElement('link');
            appleLink.rel = 'apple-touch-icon';
            appleLink.sizes = '180x180';
            appleLink.href = 'data:image/png;base64,{icon_b64}';
            document.getElementsByTagName('head')[0].appendChild(appleLink);
        </script>
    """
    st.markdown(pwa_javascript_fix, unsafe_allow_html=True)

st.markdown(
    """
    <style>
    div[data-testid="stImage"] img {
        object-fit: contain !important;
        max-width: 180px !important;
        height: auto !important;
        margin: 0 auto !important;
        display: block !important;
    }

    @media (max-width: 768px) {
        div[data-testid="stHorizontalBlock"]:has(div[data-testid="stCheckbox"]) {
            display: grid !important;
            grid-template-columns: repeat(3, 1fr) !important;
            gap: 8px !important;
        }
        div[data-testid="stHorizontalBlock"]:has(div[data-testid="stCheckbox"]) > div[data-testid="stColumn"] {
            width: 100% !important;
            max-width: 100% !important;
            min-width: 0 !important;
            flex: none !important;
        }
        div[data-testid="stCheckbox"] label {
            font-size: 13px !important;
        }
    }

    .landing-card-container {
        display: flex;
        justify-content: center;
        align-items: center;
        width: 100%;
        margin-top: 20px;
    }

    .landing-card {
        display: inline-flex;
        flex-direction: column;
        max-width: 650px;
        width: 100%;
        border-radius: 16px;
        overflow: hidden;
        box-shadow: 0 10px 30px rgba(0,0,0,0.6);
        background-color: #1e1e1e;
    }

    .landing-card img {
        width: 100%;
        height: auto;
        display: block;
        object-fit: contain;
    }

    .landing-card a.landing-btn {
        display: block;
        width: 100%;
        background-color: #28a745;
        color: white !important;
        text-align: center;
        font-size: 20px;
        font-weight: bold;
        padding: 16px 0;
        text-decoration: none !important;
        transition: background-color 0.2s ease, transform 0.1s ease;
        box-sizing: border-box;
    }

    .landing-card a.landing-btn:hover {
        background-color: #218838;
        color: white !important;
    }

    .landing-card a.landing-btn:active {
        transform: scale(0.99);
    }
    </style>
    """,
    unsafe_allow_html=True
)

# ==========================================
# 🖼️ PAGE DE GARDE
# ==========================================
if st.session_state.get('show_landing', True):
    if os.path.exists(IMAGE_PATH):
        with open(IMAGE_PATH, "rb") as f:
            img_bytes = f.read()
        img_b64 = base64.b64encode(img_bytes).decode('utf-8')

        st.markdown(
            f"""
            <div class="landing-card-container">
                <div class="landing-card">
                    <img src="data:image/jpeg;base64,{img_b64}" alt="Soccer FFL Kompo Intro">
                    <a class="landing-btn" href="?enter=true" target="_self">Entrez faire votre Kompo ⚽</a>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.warning(f"⚠️ Fichier d'image introuvable (`{IMAGE_PATH}`).")
        if st.button("Entrez faire votre Kompo ⚽", type="primary"):
            st.session_state['show_landing'] = False
            st.rerun()

    st.stop()

# ==========================================
# ⚽ RENDU DU TERRAIN & INCRUSTATION CARTE
# ==========================================
def create_player_card(card_path, player_name, is_custom_fut=False, override_font_path=None, override_photo_params=None):
    if not os.path.exists(card_path):
        return None

    card_img = Image.open(card_path).convert("RGBA")
    if is_custom_fut:
        return card_img

    w, h = card_img.size

    photo_path = get_player_photo_path(player_name)
    if photo_path and os.path.exists(photo_path):
        try:
            if override_photo_params is not None:
                size_pct, pos_x_pct, pos_y_pct = override_photo_params
            else:
                size_pct, pos_x_pct, pos_y_pct = get_card_photo_params(card_path)

            with Image.open(photo_path) as test_p:
                test_p.verify()

            with Image.open(photo_path).convert("RGBA") as photo_img:
                photo_img.load()
                p_w, p_h = photo_img.size
                target_w = max(10, int(w * (size_pct / 100.0)))
                scale = target_w / p_w
                new_p_w = target_w
                new_p_h = max(10, int(p_h * scale))

                photo_resized = photo_img.resize((new_p_w, new_p_h), Image.Resampling.LANCZOS)

                center_x = int(w * (pos_x_pct / 100.0))
                center_y = int(h * (pos_y_pct / 100.0))
                paste_x = center_x - (new_p_w // 2)
                paste_y = center_y - (new_p_h // 2)

                layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                layer.paste(photo_resized, (paste_x, paste_y), photo_resized)

                card_alpha = card_img.split()[3]
                clipped_alpha = ImageChops.darker(layer.split()[3], card_alpha)
                layer.putalpha(clipped_alpha)

                card_img = Image.alpha_composite(card_img, layer)
        except Exception:
            pass

    draw = ImageDraw.Draw(card_img)
    max_text_width = w * 0.85
    y_pos = int(h * 0.74)
    font_size = max(20, int(w * 0.15))
    stroke_w = max(2, int(font_size * 0.07))

    raw_name = player_name.strip()
    if raw_name.lower().startswith("joker"):
        parts = raw_name.split(maxsplit=1)
        lines = ["JOKER", parts[1].upper()] if len(parts) > 1 else ["JOKER"]
    else:
        lines = [raw_name.upper()]

    used_font_path = override_font_path or st.session_state.get('active_font_path')

    def load_font_obj(sz):
        if used_font_path and os.path.exists(used_font_path):
            try:
                return ImageFont.truetype(used_font_path, sz)
            except Exception:
                pass
        try:
            return ImageFont.truetype(DEFAULT_FONT_PATH, sz)
        except Exception:
            return ImageFont.load_default()

    while font_size > 10:
        font = load_font_obj(font_size)
        widths = [(draw.textbbox((0, 0), line, font=font)[2] - draw.textbbox((0, 0), line, font=font)[0]) for line in lines]
        if max(widths) <= max_text_width:
            break
        font_size -= 2

    font = load_font_obj(font_size)

    if len(lines) == 1:
        text_bbox = draw.textbbox((0, 0), lines[0], font=font)
        text_w = text_bbox[2] - text_bbox[0]
        text_h = text_bbox[3] - text_bbox[1]
        x_pos = (w - text_w) / 2
        y_pos_centered = y_pos - (text_h / 2)
        draw.text((x_pos, y_pos_centered), lines[0], fill="white", font=font, stroke_width=stroke_w, stroke_fill="black")
    else:
        bbox0 = draw.textbbox((0, 0), lines[0], font=font)
        bbox1 = draw.textbbox((0, 0), lines[1], font=font)
        h0 = bbox0[3] - bbox0[1]
        h1 = bbox1[3] - bbox1[1]
        w0 = bbox0[2] - bbox0[0]
        w1 = bbox1[2] - bbox1[0]

        spacing = 4
        total_h = h0 + h1 + spacing
        start_y = y_pos - (total_h / 2)

        draw.text(((w - w0) / 2, start_y), lines[0], fill="white", font=font, stroke_width=stroke_w, stroke_fill="black")
        draw.text(((w - w1) / 2, start_y + h0 + spacing), lines[1], fill="white", font=font, stroke_width=stroke_w, stroke_fill="black")

    return card_img


def draw_combined_field(t1, t2, override_cards=None, field_theme_name=None, override_font_path=None):
    theme_key = field_theme_name or st.session_state.get("field_theme", "🌿 Pelouse Tondue (Pro)")
    theme = FIELD_THEMES.get(theme_key, FIELD_THEMES["🌿 Pelouse Tondue (Pro)"])

    bg_color = theme["bg"]
    line_color = theme["line_color"]
    line_alpha = theme["line_alpha"]

    fig, ax = plt.subplots(figsize=(10, 6.5))
    fig.patch.set_facecolor(bg_color)
    ax.set_facecolor(bg_color)

    nb_stripes = 10
    stripe_w = 100.0 / nb_stripes
    for s_idx in range(nb_stripes):
        s_col = theme["stripe_light"] if s_idx % 2 == 0 else theme["stripe_dark"]
        ax.add_patch(
            patches.Rectangle(
                (s_idx * stripe_w, 0),
                stripe_w,
                60,
                facecolor=s_col,
                edgecolor="none",
                alpha=0.85,
                zorder=0,
            )
        )

    if theme.get("vignette"):
        ax.add_patch(
            patches.Rectangle(
                (-6, -4),
                112,
                72,
                facecolor="#000000",
                edgecolor="none",
                alpha=0.14,
                zorder=1,
            )
        )

    if theme.get("glow"):
        for lw_mult, a_mult in [(4.2, 0.14), (2.2, 0.28)]:
            ax.plot([0, 100, 100, 0, 0], [0, 0, 60, 60, 0], color=line_color, linewidth=2.0 * lw_mult, alpha=a_mult, zorder=1.5)
            ax.plot([50, 50], [0, 60], color=line_color, linewidth=2.0 * lw_mult, alpha=a_mult, zorder=1.5)
            ax.add_patch(patches.Circle((50, 30), 9, edgecolor=line_color, facecolor="none", linewidth=1.5 * lw_mult, alpha=a_mult, zorder=1.5))
            ax.add_patch(patches.Rectangle((0, 15), 12, 30, edgecolor=line_color, facecolor="none", linewidth=1.5 * lw_mult, alpha=a_mult, zorder=1.5))
            ax.add_patch(patches.Rectangle((88, 15), 12, 30, edgecolor=line_color, facecolor="none", linewidth=1.5 * lw_mult, alpha=a_mult, zorder=1.5))

    ax.plot([0, 100, 100, 0, 0], [0, 0, 60, 60, 0], color=line_color, linewidth=2.2, alpha=line_alpha, zorder=2)
    ax.plot([50, 50], [0, 60], color=line_color, linewidth=2.2, alpha=line_alpha, zorder=2)
    center_circle = patches.Circle((50, 30), 9, edgecolor=line_color, facecolor="none", linewidth=1.8, alpha=line_alpha, zorder=2)
    ax.add_patch(center_circle)
    ax.scatter(50, 30, color=line_color, s=22, alpha=line_alpha, zorder=2)

    ax.add_patch(patches.Rectangle((0, 15), 12, 30, edgecolor=line_color, facecolor="none", linewidth=1.8, alpha=line_alpha, zorder=2))
    ax.scatter(9, 30, color=line_color, s=18, alpha=line_alpha, zorder=2)
    ax.add_patch(patches.Rectangle((88, 15), 12, 30, edgecolor=line_color, facecolor="none", linewidth=1.8, alpha=line_alpha, zorder=2))
    ax.scatter(91, 30, color=line_color, s=18, alpha=line_alpha, zorder=2)

    card_width = 13.5
    card_height = 18.0

    default_t1_card = 'card_blue.png'
    default_t2_card = 'card_red.png'
    default_joker_card = 'card_yellow.png'

    if override_cards:
        global_card_t1 = override_cards.get('t1', default_t1_card)
        global_card_t2 = override_cards.get('t2', default_t2_card)
        global_card_joker = override_cards.get('joker', default_joker_card)
    else:
        global_card_t1 = st.session_state.get('global_card_t1', default_t1_card)
        global_card_t2 = st.session_state.get('global_card_t2', default_t2_card)
        global_card_joker = st.session_state.get('global_card_joker', default_joker_card)

    pos1 = [(7, 30), (23, 13), (23, 47), (40, 17), (40, 43)]
    players1 = t1.copy()
    players1['Gk_Num'] = players1['Gardien'].apply(text_to_score)
    players1 = players1.sort_values(by="Gk_Num", ascending=False).reset_index(drop=True)

    for i, row in players1.iterrows():
        if i >= len(pos1):
            break
        x, y = pos1[i]
        p_name = str(row['Nom du Joueur'])
        is_joker = bool(row.get('is_joker', False))

        chosen_path = global_card_joker if is_joker else global_card_t1
        if not os.path.exists(chosen_path):
            chosen_path = default_joker_card if is_joker else default_t1_card

        card_img = create_player_card(chosen_path, p_name, override_font_path=override_font_path)
        if card_img:
            ax.imshow(card_img, extent=[x - card_width/2, x + card_width/2, y - card_height/2, y + card_height/2], zorder=3)

    pos2 = [(93, 30), (77, 13), (77, 47), (60, 17), (60, 43)]
    players2 = t2.copy()
    players2['Gk_Num'] = players2['Gardien'].apply(text_to_score)
    players2 = players2.sort_values(by="Gk_Num", ascending=False).reset_index(drop=True)

    for i, row in players2.iterrows():
        if i >= len(pos2):
            break
        x, y = pos2[i]
        p_name = str(row['Nom du Joueur'])
        is_joker = bool(row.get('is_joker', False))

        chosen_path = global_card_joker if is_joker else global_card_t2
        if not os.path.exists(chosen_path):
            chosen_path = default_joker_card if is_joker else default_t2_card

        card_img = create_player_card(chosen_path, p_name, override_font_path=override_font_path)
        if card_img:
            ax.imshow(card_img, extent=[x - card_width/2, x + card_width/2, y - card_height/2, y + card_height/2], zorder=3)

    ax.text(25, 64, "ÉQUIPE 1", color=line_color, fontsize=16, weight='bold', ha='center', va='center')
    ax.text(75, 64, "ÉQUIPE 2", color=line_color, fontsize=16, weight='bold', ha='center', va='center')

    ax.set_xlim(-6, 106)
    ax.set_ylim(-4, 68)
    ax.axis('off')
    plt.tight_layout()
    return fig


@st.dialog("Compositions du Match", width="large")
def show_teams_popup(t1, t2, override_cards=None, field_theme_name=None, override_font_path=None):
    chosen_theme_key = field_theme_name or st.session_state.get("field_theme", "🌿 Pelouse Tondue (Pro)")
    st.write(f"Match équilibré généré avec succès ! 📸 — *{chosen_theme_key}*")
    fig_combined = draw_combined_field(
        t1,
        t2,
        override_cards=override_cards,
        field_theme_name=chosen_theme_key,
        override_font_path=override_font_path,
    )
    st.pyplot(fig_combined, use_container_width=True)

    buf = io.BytesIO()
    png_bg = FIELD_THEMES.get(chosen_theme_key, FIELD_THEMES["🌿 Pelouse Tondue (Pro)"])["bg"]
    fig_combined.savefig(buf, format="png", bbox_inches='tight', dpi=250, facecolor=png_bg)
    buf.seek(0)

    st.download_button(label="📸 Télécharger l'image (PNG)", data=buf, file_name="Compositions_FFL.png", mime="image/png", use_container_width=True)
    st.write("---")

    text_whatsapp = "⚽ *COMPOSITIONS DU MATCH* ⚽\n\n"
    text_whatsapp += "🔵 *ÉQUIPE 1* :\n"
    for _, row in t1.iterrows():
        text_whatsapp += f"• {row['Nom du Joueur']}\n"

    text_whatsapp += "\n🔴 *ÉQUIPE 2* :\n"
    for _, row in t2.iterrows():
        text_whatsapp += f"• {row['Nom du Joueur']}\n"

    st.markdown("**📋 Texte à copier pour WhatsApp (Noms uniquement) :**")
    st.code(text_whatsapp, language="text")
    if st.button("Fermer"):
        st.rerun()


def compute_teams(players_list, j1, j2, force_t1_names, force_t2_names):
    best_diff = float('inf')
    best_team1, best_team2 = None, None
    valid_combo_found = False

    set_force_t1 = set(force_t1_names)
    set_force_t2 = set(force_t2_names)

    for combo in itertools.combinations(players_list, 5):
        t1 = list(combo)
        t2 = [p for p in players_list if p not in t1]

        names_t1 = set(p['Nom du Joueur'] for p in t1)
        names_t2 = set(p['Nom du Joueur'] for p in t2)

        if not set_force_t1.issubset(names_t1):
            continue
        if not set_force_t2.issubset(names_t2):
            continue

        if j1 != "Aucune restriction" and j2 != "Aucun":
            if (j1 in names_t1 and j2 in names_t1) or (j1 in names_t2 and j2 in names_t2):
                continue

        valid_combo_found = True
        df_t1 = pd.DataFrame(t1)
        df_t2 = pd.DataFrame(t2)

        t1_att_sum = df_t1['Attaque'].apply(text_to_score).sum()
        t1_def_sum = df_t1['Défense'].apply(text_to_score).sum()
        t1_gk_sum = df_t1['Gardien'].apply(text_to_score).sum()
        t1_col_sum = df_t1['Collectif'].apply(text_to_score).sum()

        t2_att_sum = df_t2['Attaque'].apply(text_to_score).sum()
        t2_def_sum = df_t2['Défense'].apply(text_to_score).sum()
        t2_gk_sum = df_t2['Gardien'].apply(text_to_score).sum()
        t2_col_sum = df_t2['Collectif'].apply(text_to_score).sum()

        total_diff = abs(t1_att_sum - t2_att_sum) + abs(t1_def_sum - t2_def_sum) + abs(t1_gk_sum - t2_gk_sum) + abs(t1_col_sum - t2_col_sum)

        if total_diff < best_diff:
            best_diff = total_diff
            best_team1 = df_t1
            best_team2 = df_t2

    return valid_combo_found, best_team1, best_team2


# --- EN-TÊTE PRINCIPAL ---
col_logo, col_title, col_home = st.columns([1, 5, 1])
with col_logo:
    if os.path.exists(LOGO_PATH):
        safe_display_photo(LOGO_PATH, width=80)
    else:
        st.title("⚽")
with col_title:
    st.header("Soccer FFL Kompo")
with col_home:
    if st.button("🏠 Accueil"):
        if "enter" in st.query_params:
            del st.query_params["enter"]
        st.session_state['show_landing'] = True
        st.rerun()

if st.session_state.get("open_teams_popup", False):
    st.session_state.open_teams_popup = False
    popup_source = st.session_state.get("teams_popup_source", "match")
    if popup_source == "history":
        override = st.session_state.get("active_hist_override_cards", None)
        active_theme = st.session_state.get("active_hist_field_theme", st.session_state.get("field_theme", None))
        active_font = st.session_state.get("active_hist_font_path", st.session_state.get("active_font_path", None))
    else:
        override = st.session_state.get("active_override_cards", None)
        active_theme = st.session_state.get("active_field_theme", st.session_state.get("field_theme", None))
        active_font = st.session_state.get("active_font_path", None)

    show_teams_popup(
        st.session_state.last_team1,
        st.session_state.last_team2,
        override_cards=override,
        field_theme_name=active_theme,
        override_font_path=active_font,
    )

tab1, tab_hist, tab_font, tab_calib, tab_gallery, tab2 = st.tabs([
    "⚖️ Équilibrage du Jour",
    "📜 Historique",
    "🎨 Police & Cartes",
    "📐 Calibrage Cartes",
    "🖼️ Cartes Nues",
    "🏃 Gestion des Bases"
])

# ==========================================
# ⚖️ TAB 1 : ÉQUILIBRAGE DU JOUR
# ==========================================
with tab1:
    df_sorted = st.session_state.players_df.sort_values(by="Nom du Joueur").reset_index(drop=True)
    all_names = df_sorted["Nom du Joueur"].tolist()

    with st.expander("📋 Analyser une convocation WhatsApp (Optionnel)", expanded=False):
        convoc_text = st.text_area("Colle le texte brut de ta convocation ici :", height=150, key="convoc_text_input")
        if st.button("🔍 Extraire et Valider les Joueurs", key="btn_parse_convoc"):
            if convoc_text.strip():
                match_presents = re.search(r"présents?\b[:\-\s]*(.*)", convoc_text, re.IGNORECASE | re.DOTALL)
                target_text = match_presents.group(1) if match_presents else convoc_text
                stop_pattern = r"\n\s*(jokers?|absents?|infirmerie|en attente|à confirmer|a confirmer)\b"
                target_text = re.split(stop_pattern, target_text, flags=re.IGNORECASE)[0]
                target_text = re.sub(r"\)\s*(?=[a-zA-ZÀ-ÿ])", "), ", target_text)

                raw_segments = re.split(r"[\n,;]+", target_text)
                cleaned_names = []
                for seg in raw_segments:
                    s = re.sub(r"\(\s*\d+\s*\)", "", seg)
                    s = re.sub(r"^\s*[\d\.\-\*\•\:]+\s*", "", s)
                    s = s.strip()
                    if s:
                        cleaned_names.append(s)

                df_db = st.session_state.players_df
                alias_map = {}
                for _, row in df_db.iterrows():
                    real_name = str(row["Nom du Joueur"]).strip()
                    alias_map.setdefault(real_name.lower(), []).append(real_name)
                    for sn in [s.strip().lower() for s in str(row.get("Surnoms", "")).split(",") if s.strip()]:
                        if real_name not in alias_map.setdefault(sn, []):
                            alias_map[sn].append(real_name)

                found_players = set()
                for candidate in cleaned_names:
                    if candidate.lower() in alias_map and len(alias_map[candidate.lower()]) == 1:
                        found_players.add(alias_map[candidate.lower()][0])

                st.session_state.auto_selected = found_players
                for p_name in df_db["Nom du Joueur"].dropna().unique():
                    st.session_state[f"chk_p_{p_name}"] = (p_name in found_players)
                st.rerun()

    st.subheader("1. Sélection des joueurs réguliers présents")
    for name in all_names:
        key = f"chk_p_{name}"
        if key not in st.session_state:
            st.session_state[key] = (name in st.session_state.auto_selected)

    selected_names = []
    cols = st.columns(3)
    for idx, name in enumerate(all_names):
        col = cols[idx % 3]
        key = f"chk_p_{name}"
        has_photo = " 📸" if get_player_photo_path(name) else ""
        has_mod = " 🩺" if name in st.session_state.match_modifiers else ""
        if col.checkbox(f"{name}{has_photo}{has_mod}", key=key):
            selected_names.append(name)
            st.session_state.auto_selected.add(name)
        else:
            st.session_state.auto_selected.discard(name)

    nb_regulars = len(selected_names)
    nb_jokers = len(st.session_state.match_jokers_list)
    total_players_count = nb_regulars + nb_jokers

    st.write("---")
    st.subheader(f"2. Jokers / Invités du Jour ({nb_jokers})")

    if st.session_state.match_jokers_list:
        for idx_jk, jk in enumerate(st.session_state.match_jokers_list):
            c_txt, c_del = st.columns([5, 1])
            with c_txt:
                p_status = "📸" if get_player_photo_path(jk['Nom du Joueur']) else ""
                m_status = "🩺" if jk['Nom du Joueur'] in st.session_state.match_modifiers else ""
                st.info(f"🃏 **{jk['Nom du Joueur']}** {p_status}{m_status} — Notes : Att {jk['Attaque']} | Déf {jk['Défense']} | Gk {jk['Gardien']} | Col {jk['Collectif']}")
            with c_del:
                if st.button("❌", key=f"del_match_jk_{idx_jk}"):
                    st.session_state.match_jokers_list.pop(idx_jk)
                    st.rerun()

    if total_players_count < 10:
        with st.expander("➕ Ajouter un Joker au match", expanded=True):
            jokers_db = st.session_state.jokers_db
            has_db_jokers = not jokers_db.empty and "Nom Joker" in jokers_db.columns
            mode_choice = st.radio("Source du Joker :", ["Sélectionner depuis la BDD Jokers", "Saisir un nouveau Joker"] if has_db_jokers else ["Saisir un nouveau Joker"], horizontal=True, key="joker_source_mode_tab1")

            if mode_choice == "Sélectionner depuis la BDD Jokers":
                db_joker_names = sorted(jokers_db["Nom Joker"].dropna().unique().tolist())
                current_jk_names = [j["Nom du Joueur"] for j in st.session_state.match_jokers_list]
                available_db_names = [n for n in db_joker_names if f"Joker {n}" not in current_jk_names and n not in current_jk_names]

                if available_db_names:
                    chosen_jk_name = st.selectbox("Choisir le Joker :", options=available_db_names, key="sel_joker_from_db_tab1")
                    jk_data = jokers_db[jokers_db["Nom Joker"] == chosen_jk_name].iloc[0]
                    if st.button("➕ Ajouter ce Joker au match", key="btn_add_joker_db_tab1", type="primary"):
                        st.session_state.match_jokers_list.append({
                            "Nom du Joueur": f"Joker {chosen_jk_name}" if not chosen_jk_name.startswith("Joker") else chosen_jk_name,
                            "Attaque": text_to_score(jk_data.get("Attaque", 5)),
                            "Défense": text_to_score(jk_data.get("Défense", 5)),
                            "Gardien": text_to_score(jk_data.get("Gardien", 1)),
                            "Collectif": text_to_score(jk_data.get("Collectif", 5)),
                            "Surnoms": "",
                            "is_joker": True
                        })
                        st.rerun()
            else:
                with st.form("form_add_manual_joker_tab1"):
                    new_jk_name = st.text_input("Prénom du Joker", value=f"Joker {nb_jokers + 1}")
                    new_jk_score = st.number_input("Note Globale (1-10)", min_value=1, max_value=10, value=5)
                    save_to_db_chk = st.checkbox("Enregistrer aussi dans la BDD Jokers", value=True)

                    if st.form_submit_button("➕ Ajouter ce Joker au match"):
                        if new_jk_name.strip():
                            clean_jk_name = new_jk_name.strip()
                            final_name = f"Joker {clean_jk_name}" if not clean_jk_name.startswith("Joker") else clean_jk_name
                            num_s = text_to_score(new_jk_score)

                            st.session_state.match_jokers_list.append({
                                "Nom du Joueur": final_name,
                                "Attaque": num_s, "Défense": num_s, "Gardien": 1, "Collectif": num_s,
                                "Surnoms": "", "is_joker": True
                            })

                            if save_to_db_chk:
                                new_entry = pd.DataFrame([{
                                    "Nom Joker": clean_jk_name, "Joueur Rattaché": "Aucun",
                                    "Note Globale": num_s, "Attaque": num_s, "Défense": num_s,
                                    "Gardien": 1, "Collectif": num_s, "Photo": ""
                                }])
                                st.session_state.jokers_db = pd.concat([st.session_state.jokers_db, new_entry], ignore_index=True)
                                save_jokers_df(st.session_state.jokers_db)
                                st.session_state.jokers_editor_version += 1
                            st.rerun()

    regular_players_df = st.session_state.players_df[st.session_state.players_df["Nom du Joueur"].isin(selected_names)].copy()
    regular_players_df['is_joker'] = False
    raw_match_players_list = regular_players_df.to_dict(orient='records') + st.session_state.match_jokers_list
    raw_match_names = [p["Nom du Joueur"] for p in raw_match_players_list]

    for stale_name in [k for k in st.session_state.match_modifiers if k not in raw_match_names]:
        st.session_state.match_modifiers.pop(stale_name, None)

    st.write("---")
    st.subheader(f"3. Forme, Fatigue ou Blessure des Convoqués ({total_players_count} sélectionnés)")

    if not raw_match_names:
        st.caption("Sélectionne d'abord les joueurs présents (ou des jokers) ci-dessus pour appliquer un malus/bonus.")
    else:
        apply_health_mod = st.checkbox(
            "🩺 Appliquer une modification d'attributs (malade / fatigué / blessure)",
            value=bool(st.session_state.match_modifiers),
            key="chk_convoc_health_mod",
        )

        if apply_health_mod:
            states_df = st.session_state.injuries_states_df
            state_labels = states_df["État / Blessure"].tolist() if not states_df.empty else ["Fatigué"]
            state_options = state_labels + ["✍️ Autre / Blessure personnalisée"]

            c_m1, c_m2 = st.columns(2)
            with c_m1:
                target_mod_player = st.selectbox(
                    "Joueur convoqué concerné :",
                    options=sorted(raw_match_names),
                    key="sel_mod_player_convoc",
                )
            with c_m2:
                chosen_state_opt = st.selectbox(
                    "État / Blessure :",
                    options=state_options,
                    key="sel_mod_state_convoc",
                )

            if chosen_state_opt == "✍️ Autre / Blessure personnalisée":
                custom_state_label = st.text_input(
                    "Nom de la blessure ou de l'état :",
                    value="Entorse / Douleur",
                    key="txt_custom_state_label",
                )
                def_d_att, def_d_def, def_d_gk, def_d_col = -1, -1, 0, -1
            else:
                custom_state_label = chosen_state_opt
                st_row = states_df[states_df["État / Blessure"] == chosen_state_opt].iloc[0]
                def_d_att = int(st_row["Modif Attaque"])
                def_d_def = int(st_row["Modif Défense"])
                def_d_gk = int(st_row["Modif Gardien"])
                def_d_col = int(st_row["Modif Collectif"])

            sync_key = f"{target_mod_player}|{chosen_state_opt}|{custom_state_label}"
            if st.session_state.get("last_mod_sync_key") != sync_key:
                existing_m = st.session_state.match_modifiers.get(target_mod_player)
                if existing_m and existing_m.get("label") == custom_state_label:
                    st.session_state["mod_delta_att"] = int(existing_m.get("delta_att", def_d_att))
                    st.session_state["mod_delta_def"] = int(existing_m.get("delta_def", def_d_def))
                    st.session_state["mod_delta_gk"] = int(existing_m.get("delta_gk", def_d_gk))
                    st.session_state["mod_delta_col"] = int(existing_m.get("delta_col", def_d_col))
                else:
                    st.session_state["mod_delta_att"] = def_d_att
                    st.session_state["mod_delta_def"] = def_d_def
                    st.session_state["mod_delta_gk"] = def_d_gk
                    st.session_state["mod_delta_col"] = def_d_col
                st.session_state["last_mod_sync_key"] = sync_key

            st.caption("Ajuste librement la modification des attributs pour ce match (valeurs négatives = malus, positives = bonus) :")
            d1, d2, d3, d4 = st.columns(4)
            with d1:
                m_att = st.number_input("Attaque", min_value=-8, max_value=8, step=1, key="mod_delta_att")
            with d2:
                m_def = st.number_input("Défense", min_value=-8, max_value=8, step=1, key="mod_delta_def")
            with d3:
                m_gk = st.number_input("Gardien", min_value=-8, max_value=8, step=1, key="mod_delta_gk")
            with d4:
                m_col = st.number_input("Collectif", min_value=-8, max_value=8, step=1, key="mod_delta_col")

            save_state_to_db = st.checkbox(
                "💾 Enregistrer / mettre à jour cet état ou cette blessure dans la base SQLite",
                value=False,
                key="chk_save_state_db",
            )

            if st.button("✅ Valider cette modification pour le joueur", type="primary", key="btn_apply_player_mod"):
                clean_lbl = custom_state_label.strip() or "État / Blessure"
                st.session_state.match_modifiers[target_mod_player] = {
                    "label": clean_lbl,
                    "delta_att": int(m_att),
                    "delta_def": int(m_def),
                    "delta_gk": int(m_gk),
                    "delta_col": int(m_col),
                }
                if save_state_to_db:
                    cur_states = st.session_state.injuries_states_df.copy()
                    new_st = {
                        "État / Blessure": clean_lbl,
                        "Modif Attaque": int(m_att),
                        "Modif Défense": int(m_def),
                        "Modif Gardien": int(m_gk),
                        "Modif Collectif": int(m_col),
                    }
                    if not cur_states.empty and clean_lbl in cur_states["État / Blessure"].values:
                        idx_s = cur_states[cur_states["État / Blessure"] == clean_lbl].index[0]
                        for k, v in new_st.items():
                            cur_states.loc[idx_s, k] = v
                    else:
                        cur_states = pd.concat([cur_states, pd.DataFrame([new_st])], ignore_index=True)
                    st.session_state.injuries_states_df = cur_states
                    save_injuries_states_df(cur_states)
                    st.session_state.injuries_editor_version += 1

                st.success(f"✅ Modification appliquée à **{target_mod_player}** ({clean_lbl}).")
                st.rerun()

            if st.session_state.match_modifiers:
                st.markdown("**Modifications actives pour ce match :**")
                for p_mod, info_mod in list(st.session_state.match_modifiers.items()):
                    c_info, c_rm = st.columns([6, 1])
                    with c_info:
                        st.info(
                            f"🩺 **{p_mod}** — *{info_mod['label']}* : "
                            f"Att `{info_mod['delta_att']:+d}` | Déf `{info_mod['delta_def']:+d}` | "
                            f"Gk `{info_mod['delta_gk']:+d}` | Col `{info_mod['delta_col']:+d}`"
                        )
                    with c_rm:
                        if st.button("🗑️", key=f"rm_mod_{p_mod}"):
                            st.session_state.match_modifiers.pop(p_mod, None)
                            st.rerun()
        else:
            if st.session_state.match_modifiers:
                st.session_state.match_modifiers.clear()
                st.rerun()

    all_match_players_list = apply_modifiers_to_players(raw_match_players_list, st.session_state.match_modifiers)
    all_match_names = [p["Nom du Joueur"] for p in all_match_players_list]

    st.write("---")
    st.subheader(f"4. Affinités et Oppositions ({total_players_count} / 10 joueurs)")

    col_force_t1, col_force_t2 = st.columns(2)
    with col_force_t1:
        force_t1 = st.multiselect("🔵 Forcer ensemble Équipe 1 :", options=sorted(all_match_names), max_selections=5, key="force_t1_tab1")
    with col_force_t2:
        remaining_for_t2 = [n for n in sorted(all_match_names) if n not in force_t1]
        force_t2 = st.multiselect("🔴 Forcer ensemble Équipe 2 :", options=remaining_for_t2, max_selections=5, key="force_t2_tab1")

    col_j1, col_j2 = st.columns(2)
    with col_j1:
        j1 = st.selectbox("Séparer le joueur...", options=["Aucune restriction"] + sorted(all_match_names), key="sep_j1_tab1")
    with col_j2:
        remaining_options = [n for n in all_match_names if n != j1] if j1 != "Aucune restriction" else []
        j2 = st.selectbox("... d'avec :", options=["Aucun"] + sorted(remaining_options), key="sep_j2_tab1") if j1 != "Aucune restriction" else "Aucun"

    # ==========================================
    # 5. CARTES & TERRAIN POUR CE MATCH
    # ==========================================
    st.write("---")
    st.subheader("5. Cartes & Terrain pour ce Match")
    main_use_default_cards = st.checkbox("Utiliser les cartes globales configurées", value=True, key="main_use_default_cards_chk")

    available_cards_list = get_available_cards_list()
    generations = {}
    for c_path in available_cards_list:
        gen = get_card_generation(c_path)
        generations.setdefault(gen, []).append(c_path)

    main_override_cards = None
    if not main_use_default_cards:
        main_card_mode = st.radio(
            "Mode de sélection des cartes :",
            ["Manuel (Équipe par Équipe)", "Aléatoire complet (Génération FUT / FC)"],
            key="main_card_mode_select"
        )

        if main_card_mode == "Manuel (Équipe par Équipe)":
            mc_t1 = st.selectbox("Carte Équipe 1 :", options=available_cards_list, key="match_sel_t1_card")
            mc_t2 = st.selectbox("Carte Équipe 2 :", options=available_cards_list, key="match_sel_t2_card")
            mc_joker = st.selectbox("Carte Jokers :", options=available_cards_list, key="match_sel_joker_card")

            if len({mc_t1, mc_t2, mc_joker}) < 3:
                st.warning("⚠️ Attention : au moins deux cartes sélectionnées sont identiques.")

            main_override_cards = {'t1': mc_t1, 't2': mc_t2, 'joker': mc_joker}
        else:
            gen_keys = list(generations.keys())
            selected_gen_main = st.selectbox("Série homogène / Génération :", options=gen_keys, key="main_sel_gen")

            c_rnd_gen, c_rnd_auto = st.columns(2)
            with c_rnd_gen:
                if st.button("🎲 3 cartes dans cette génération", key="main_btn_rnd_gen", use_container_width=True):
                    g_cards = generations[selected_gen_main]
                    picked = pick_distinct_cards(g_cards, available_cards_list, 3)
                    st.session_state['main_random_gen_label'] = selected_gen_main
                    st.session_state['main_random_override'] = {
                        't1': picked[0],
                        't2': picked[1],
                        'joker': picked[2],
                    }
                    st.rerun()

            with c_rnd_auto:
                if st.button("✨ Génération & 3 cartes auto", key="main_btn_rnd_auto_gen", use_container_width=True):
                    eligible_gens = [g for g, cards in generations.items() if len(set(cards)) >= 3]
                    chosen_gen = random.choice(eligible_gens if eligible_gens else gen_keys)
                    picked = pick_distinct_cards(generations[chosen_gen], available_cards_list, 3)
                    st.session_state['main_random_gen_label'] = chosen_gen
                    st.session_state['main_random_override'] = {
                        't1': picked[0],
                        't2': picked[1],
                        'joker': picked[2],
                    }
                    st.rerun()

            if 'main_random_override' not in st.session_state:
                g_cards = generations[selected_gen_main]
                picked = pick_distinct_cards(g_cards, available_cards_list, 3)
                st.session_state['main_random_gen_label'] = selected_gen_main
                st.session_state['main_random_override'] = {
                    't1': picked[0],
                    't2': picked[1],
                    'joker': picked[2],
                }

            main_override_cards = st.session_state.get('main_random_override', None)
            if st.session_state.get('main_random_gen_label'):
                st.caption(f"Génération tirée : **{st.session_state['main_random_gen_label']}** (3 cartes distinctes garanties)")
    else:
        main_override_cards = {
            't1': st.session_state.get('global_card_t1', 'card_blue.png'),
            't2': st.session_state.get('global_card_t2', 'card_red.png'),
            'joker': st.session_state.get('global_card_joker', 'card_yellow.png')
        }

    if main_override_cards:
        st.markdown("**👁️ Aperçu des cartes sélectionnées :**")
        prev_sample_name = all_match_names[0] if all_match_names else "Antho"
        prev_font = st.session_state.get('active_font_path', DEFAULT_FONT_PATH)
        p_cols = st.columns(3)
        cards_to_show = [
            ("🔵 Équipe 1", main_override_cards.get('t1')),
            ("🔴 Équipe 2", main_override_cards.get('t2')),
            ("🃏 Jokers", main_override_cards.get('joker')),
        ]
        for idx_c, (lbl_c, path_c) in enumerate(cards_to_show):
            with p_cols[idx_c]:
                st.caption(f"{lbl_c} — `{os.path.basename(path_c) if path_c else 'N/A'}`")
                if path_c and os.path.exists(path_c):
                    img_c = create_player_card(path_c, prev_sample_name, is_custom_fut=False, override_font_path=prev_font)
                    if img_c:
                        st.image(img_c, width=140)

    st.markdown("**🏟️ Terrain pour ce Match :**")
    theme_names_list = list(FIELD_THEMES.keys())
    global_theme_name = st.session_state.get("field_theme", theme_names_list[0])
    use_global_theme = st.checkbox(
        f"Utiliser le thème global ({global_theme_name})",
        value=True,
        key="main_use_global_theme_chk",
    )

    if use_global_theme:
        match_field_theme = global_theme_name
    else:
        default_match_idx = (
            theme_names_list.index(st.session_state.get("match_field_theme_sel", global_theme_name))
            if st.session_state.get("match_field_theme_sel", global_theme_name) in theme_names_list
            else 0
        )
        match_field_theme = st.selectbox(
            "Thème de terrain pour ce match :",
            options=theme_names_list,
            index=default_match_idx,
            key="match_field_theme_sel",
        )

    st.write("---")

    if st.button("⚡ Générer l'Équilibrage Parfait", key="btn_generate_teams_tab1", type="primary"):
        if total_players_count != 10:
            st.error(f"Il faut exactement 10 joueurs (actuellement {total_players_count}/10).")
        else:
            valid_combo, best_team1, best_team2 = compute_teams(all_match_players_list, j1, j2, force_t1, force_t2)
            if not valid_combo:
                st.error("Impossible de générer les équipes avec ces contraintes.")
            else:
                st.session_state.last_team1 = best_team1
                st.session_state.last_team2 = best_team2
                save_match_to_history(best_team1, best_team2)
                st.session_state.teams_popup_source = "match"
                st.session_state.open_teams_popup = True
                st.session_state.active_override_cards = main_override_cards if not main_use_default_cards else None
                st.session_state.active_field_theme = match_field_theme
                st.rerun()

# ==========================================
# 📜 TAB HISTORIQUE
# ==========================================
with tab_hist:
    st.header("📜 Historique")
    hist_data = load_history_df()
    if hist_data.empty:
        st.info("Aucun match enregistré.")
    else:
        match_labels = [f"📅 {row['Date']} — T1: {row['T1_Joueurs']} vs T2: {row['T2_Joueurs']}" for _, row in hist_data.iterrows()]
        selected_match_idx = st.selectbox("Sélectionner :", options=range(len(match_labels)), format_func=lambda i: match_labels[i], key="hist_match_select")
        chosen_row = hist_data.iloc[selected_match_idx]

        c_hist1, c_hist2 = st.columns(2)
        with c_hist1:
            df_h1 = pd.read_json(io.StringIO(chosen_row['Team1_JSON']))
            st.dataframe(df_h1[["Nom du Joueur", "Attaque", "Défense", "Gardien", "Collectif"]], hide_index=True)
        with c_hist2:
            df_h2 = pd.read_json(io.StringIO(chosen_row['Team2_JSON']))
            st.dataframe(df_h2[["Nom du Joueur", "Attaque", "Défense", "Gardien", "Collectif"]], hide_index=True)

        with st.expander("🎨 Personnaliser les cartes, la police et le terrain pour ce match", expanded=False):
            hist_use_custom = st.checkbox(
                "Modifier les paramètres visuels pour ce match historique",
                value=False,
                key=f"hist_custom_chk_{selected_match_idx}",
            )

            hist_available_cards = get_available_cards_list()
            hist_generations = {}
            for c_path in hist_available_cards:
                hist_generations.setdefault(get_card_generation(c_path), []).append(c_path)

            hist_available_fonts = [f for f in os.listdir(FONTS_DIR) if f.lower().endswith(('.otf', '.ttf'))] if os.path.exists(FONTS_DIR) else []
            if DEFAULT_FONT_PATH not in hist_available_fonts:
                hist_available_fonts.append(DEFAULT_FONT_PATH)

            default_font_file = os.path.basename(st.session_state.get("active_font_path") or DEFAULT_FONT_PATH)
            if default_font_file not in hist_available_fonts:
                default_font_file = hist_available_fonts[0]

            hist_override_cards = None
            hist_font_path = st.session_state.get("active_font_path", DEFAULT_FONT_PATH)
            hist_field_theme = st.session_state.get("field_theme", list(FIELD_THEMES.keys())[0])

            if hist_use_custom:
                h_col_f, h_col_t = st.columns(2)
                with h_col_f:
                    chosen_h_font = st.selectbox(
                        "Police :",
                        options=hist_available_fonts,
                        index=hist_available_fonts.index(default_font_file),
                        key=f"hist_font_sel_{selected_match_idx}",
                    )
                    candidate_font = os.path.join(FONTS_DIR, chosen_h_font)
                    hist_font_path = candidate_font if os.path.exists(candidate_font) else chosen_h_font

                with h_col_t:
                    h_theme_names = list(FIELD_THEMES.keys())
                    def_t_idx = h_theme_names.index(hist_field_theme) if hist_field_theme in h_theme_names else 0
                    hist_field_theme = st.selectbox(
                        "Terrain :",
                        options=h_theme_names,
                        index=def_t_idx,
                        key=f"hist_theme_sel_{selected_match_idx}",
                    )

                h_card_mode = st.radio(
                    "Cartes du match :",
                    ["Manuel (Équipe par Équipe)", "Aléatoire par Génération FUT / FC"],
                    horizontal=True,
                    key=f"hist_card_mode_{selected_match_idx}",
                )

                cur_t1_card = st.session_state.get("global_card_t1", "card_blue.png")
                cur_t2_card = st.session_state.get("global_card_t2", "card_red.png")
                cur_jk_card = st.session_state.get("global_card_joker", "card_yellow.png")

                if h_card_mode == "Manuel (Équipe par Équipe)":
                    hc1, hc2, hc3 = st.columns(3)
                    with hc1:
                        idx_1 = hist_available_cards.index(cur_t1_card) if cur_t1_card in hist_available_cards else 0
                        hc_t1 = st.selectbox("Carte Équipe 1 :", options=hist_available_cards, index=idx_1, key=f"hist_c1_{selected_match_idx}")
                    with hc2:
                        idx_2 = hist_available_cards.index(cur_t2_card) if cur_t2_card in hist_available_cards else 0
                        hc_t2 = st.selectbox("Carte Équipe 2 :", options=hist_available_cards, index=idx_2, key=f"hist_c2_{selected_match_idx}")
                    with hc3:
                        idx_3 = hist_available_cards.index(cur_jk_card) if cur_jk_card in hist_available_cards else 0
                        hc_jk = st.selectbox("Carte Jokers :", options=hist_available_cards, index=idx_3, key=f"hist_cjk_{selected_match_idx}")

                    if len({hc_t1, hc_t2, hc_jk}) < 3:
                        st.warning("⚠️ Attention : au moins deux cartes sélectionnées sont identiques.")

                    hist_override_cards = {"t1": hc_t1, "t2": hc_t2, "joker": hc_jk}
                else:
                    h_gen_keys = list(hist_generations.keys())
                    sel_h_gen = st.selectbox("Génération / série :", options=h_gen_keys, key=f"hist_gen_{selected_match_idx}")
                    rnd_state_key = f"hist_rnd_pack_{selected_match_idx}"

                    c_hr1, c_hr2 = st.columns(2)
                    with c_hr1:
                        if st.button("🎲 3 cartes dans cette génération", key=f"hist_btn_rnd_gen_{selected_match_idx}", use_container_width=True):
                            picked = pick_distinct_cards(hist_generations[sel_h_gen], hist_available_cards, 3)
                            st.session_state[rnd_state_key] = {"t1": picked[0], "t2": picked[1], "joker": picked[2], "gen": sel_h_gen}
                            st.rerun()
                    with c_hr2:
                        if st.button("✨ Génération & 3 cartes auto", key=f"hist_btn_rnd_auto_{selected_match_idx}", use_container_width=True):
                            elig = [g for g, cs in hist_generations.items() if len(set(cs)) >= 3]
                            g_auto = random.choice(elig if elig else h_gen_keys)
                            picked = pick_distinct_cards(hist_generations[g_auto], hist_available_cards, 3)
                            st.session_state[rnd_state_key] = {"t1": picked[0], "t2": picked[1], "joker": picked[2], "gen": g_auto}
                            st.rerun()

                    if rnd_state_key not in st.session_state:
                        picked = pick_distinct_cards(hist_generations[sel_h_gen], hist_available_cards, 3)
                        st.session_state[rnd_state_key] = {"t1": picked[0], "t2": picked[1], "joker": picked[2], "gen": sel_h_gen}

                    pack_h = st.session_state[rnd_state_key]
                    hist_override_cards = {"t1": pack_h["t1"], "t2": pack_h["t2"], "joker": pack_h["joker"]}
                    st.caption(f"Génération tirée : **{pack_h['gen']}** (3 cartes distinctes)")

                sample_h_name = str(df_h1["Nom du Joueur"].iloc[0]) if not df_h1.empty else "Antho"
                hp_cols = st.columns(3)
                for idx_hp, (lbl_hp, p_hp) in enumerate([
                    ("🔵 Équipe 1", hist_override_cards["t1"]),
                    ("🔴 Équipe 2", hist_override_cards["t2"]),
                    ("🃏 Jokers", hist_override_cards["joker"]),
                ]):
                    with hp_cols[idx_hp]:
                        st.caption(f"{lbl_hp} — `{os.path.basename(p_hp)}`")
                        img_hp = create_player_card(p_hp, sample_h_name, is_custom_fut=False, override_font_path=hist_font_path)
                        if img_hp:
                            st.image(img_hp, width=130)

        if st.button("🔄 Re-générer ce match", key="btn_regen_hist_match", type="primary"):
            st.session_state.last_team1 = df_h1
            st.session_state.last_team2 = df_h2
            st.session_state.teams_popup_source = "history"
            if hist_use_custom:
                st.session_state.active_hist_override_cards = hist_override_cards
                st.session_state.active_hist_font_path = hist_font_path
                st.session_state.active_hist_field_theme = hist_field_theme
            else:
                st.session_state.active_hist_override_cards = None
                st.session_state.active_hist_font_path = st.session_state.get("active_font_path", DEFAULT_FONT_PATH)
                st.session_state.active_hist_field_theme = st.session_state.get("field_theme", list(FIELD_THEMES.keys())[0])
            st.session_state.open_teams_popup = True
            st.rerun()

# ==========================================
# 🎨 TAB POLICE & CARTES
# ==========================================
with tab_font:
    st.header("🎨 Police, Cartes Globales & Terrain")
    available_cards = get_available_cards_list()
    generations = {}
    for c_path in available_cards:
        gen = get_card_generation(c_path)
        generations.setdefault(gen, []).append(c_path)

    available_fonts = [f for f in os.listdir(FONTS_DIR) if f.lower().endswith(('.otf', '.ttf'))] if os.path.exists(FONTS_DIR) else []
    if DEFAULT_FONT_PATH not in available_fonts:
        available_fonts.append(DEFAULT_FONT_PATH)

    col_f1, col_f2 = st.columns([1, 2])
    with col_f1:
        selected_font_filename = st.selectbox("Police active :", options=available_fonts, key="global_font_select")
        if st.button("💾 Appliquer la Police", key="btn_apply_font_global", type="primary"):
            st.session_state['active_font_path'] = os.path.join(FONTS_DIR, selected_font_filename)
            st.success("✅ Mis à jour !")
            st.rerun()

        uploaded_global_card = st.file_uploader("Ajouter une carte PNG", type=["png"], key="upload_global_card_file")
        if uploaded_global_card:
            if st.button("📤 Enregistrer carte", key="btn_save_uploaded_global_card"):
                target_path = os.path.join(CARTE_FUT_DIR, uploaded_global_card.name)
                with open(target_path, "wb") as f:
                    f.write(uploaded_global_card.getvalue())
                resize_and_save_preview(target_path)
                st.success("✅ Carte ajoutée !")
                st.rerun()

    with col_f2:
        card_mode_global = st.radio("Mode d'attribution global :", ["Manuel", "Aléatoire par Génération FUT/FC"], key="card_mode_global_radio")

        if card_mode_global == "Manuel":
            sel_t1 = st.selectbox("Carte Équipe 1 :", options=available_cards, key="global_sel_team1_card")
            sel_t2 = st.selectbox("Carte Équipe 2 :", options=available_cards, key="global_sel_team2_card")
            sel_joker = st.selectbox("Carte Jokers :", options=available_cards, key="global_sel_joker_card")
            if st.button("💾 Assigner les cartes globales", key="btn_assign_global_cards"):
                st.session_state['global_card_t1'] = sel_t1
                st.session_state['global_card_t2'] = sel_t2
                st.session_state['global_card_joker'] = sel_joker
                st.success("✅ Enregistré !")
                st.rerun()
        else:
            selected_gen_global = st.selectbox("Choisir la génération / série homogène :", options=list(generations.keys()), key="global_gen_select")
            if st.button("🎲 Tirer un pack aléatoire global de cette génération", key="btn_random_global_gen", type="primary"):
                picked = pick_distinct_cards(generations[selected_gen_global], available_cards, 3)
                st.session_state['global_card_t1'] = picked[0]
                st.session_state['global_card_t2'] = picked[1]
                st.session_state['global_card_joker'] = picked[2]
                st.success(f"✅ Pack aléatoire de la génération **{selected_gen_global}** appliqué !")
                st.rerun()

    st.write("---")
    st.subheader("🏟️ Visuel du Terrain Global")
    theme_names = list(FIELD_THEMES.keys())
    current_theme = st.session_state.get("field_theme", theme_names[0])
    chosen_theme = st.selectbox(
        "Style de terrain :",
        options=theme_names,
        index=theme_names.index(current_theme) if current_theme in theme_names else 0,
        key="field_theme_selector",
    )
    if chosen_theme != current_theme:
        st.session_state["field_theme"] = chosen_theme
        st.success(f"✅ Visuel du terrain mis à jour : **{chosen_theme}**")
        st.rerun()

    if not st.session_state.players_df.empty and len(st.session_state.players_df) >= 10:
        sample_df = st.session_state.players_df.head(10).copy()
        sample_df["is_joker"] = False
        fig_theme_prev = draw_combined_field(sample_df.iloc[:5], sample_df.iloc[5:10], field_theme_name=chosen_theme)
        st.pyplot(fig_theme_prev, use_container_width=True)
        plt.close(fig_theme_prev)

    st.write("---")
    st.subheader("👁️ Prévisualisation complète & Test des Cartes")

    reg_list_all = st.session_state.players_df["Nom du Joueur"].tolist() if not st.session_state.players_df.empty else []
    jok_list_all = [f"Joker {j}" for j in st.session_state.jokers_db["Nom Joker"].tolist()] if not st.session_state.jokers_db.empty and "Nom Joker" in st.session_state.jokers_db.columns else []
    all_combined_names = sorted(list(set(reg_list_all + jok_list_all)))

    if all_combined_names:
        selected_preview_player = st.selectbox("Sélectionner un joueur ou joker existant :", options=all_combined_names, key="preview_player_dropdown")
        custom_preview_name = selected_preview_player
    else:
        custom_preview_name = "Antho"

    preview_font_path = st.session_state.get('active_font_path', DEFAULT_FONT_PATH)

    prev_cols = st.columns(3)
    cards_preview_meta = [
        ("🔵 Équipe 1 (Global)", st.session_state.get('global_card_t1', 'card_blue.png')),
        ("🔴 Équipe 2 (Global)", st.session_state.get('global_card_t2', 'card_red.png')),
        ("🃏 Jokers (Global)", st.session_state.get('global_card_joker', 'card_yellow.png'))
    ]

    for idx_p, (c_label, c_path) in enumerate(cards_preview_meta):
        with prev_cols[idx_p]:
            st.caption(f"**{c_label}**")
            if os.path.exists(c_path):
                img_prev = create_player_card(c_path, custom_preview_name, is_custom_fut=False, override_font_path=preview_font_path)
                if img_prev:
                    st.image(img_prev, use_container_width=False)
                else:
                    st.warning("Erreur rendu")
            else:
                st.info("Introuvable")

# ==========================================
# 📐 TAB CALIBRAGE CARTES
# ==========================================
with tab_calib:
    st.header("📐 Calibrage par Génération (Défaut) & Exception par Carte")
    st.caption("Priorité automatique : **Réglage individuel de la carte** > **Réglage de la génération entière** > **Défaut (82 / 50 / 35)**.")

    calib_cards = get_available_cards_list()
    generations_map = {}
    for cp in calib_cards:
        generations_map.setdefault(get_card_generation(cp), []).append(cp)
    gen_list = sorted(generations_map.keys())

    reg_list_cal = st.session_state.players_df["Nom du Joueur"].tolist() if not st.session_state.players_df.empty else []
    jok_list_cal = [f"Joker {j}" for j in st.session_state.jokers_db["Nom Joker"].tolist()] if not st.session_state.jokers_db.empty and "Nom Joker" in st.session_state.jokers_db.columns else []
    all_names_cal = sorted(list(set(reg_list_cal + jok_list_cal)))
    players_with_photo = [n for n in all_names_cal if get_player_photo_path(n)]
    sample_options = players_with_photo if players_with_photo else (all_names_cal if all_names_cal else ["Antho"])

    mode_calib = st.radio(
        "Niveau de calibrage :",
        ["🧬 Par Génération entière (défaut)", "🃏 Carte individuelle (exception / correction)"],
        horizontal=True,
        key="calib_level_mode"
    )

    if mode_calib.startswith("🧬"):
        col_g_ctrl, col_g_prev = st.columns([1.2, 1])
        with col_g_ctrl:
            selected_gen_cal = st.selectbox("Génération à calibrer :", options=gen_list, key="calib_gen_select")
            sample_card_for_gen = generations_map[selected_gen_cal][0]
            selected_gen_player = st.selectbox("Portrait témoin :", options=sample_options, key="calib_gen_player")

            if st.session_state.get("calib_loaded_gen") != selected_gen_cal:
                gen_df = st.session_state.generations_config_df
                found_row = gen_df[gen_df["Génération"].str.lower() == selected_gen_cal.lower()] if not gen_df.empty else pd.DataFrame()
                if not found_row.empty:
                    r0 = found_row.iloc[0]
                    g_sz, g_x, g_y = float(r0["Taille (%)"]), float(r0["Pos_X (%)"]), float(r0["Pos_Y (%)"])
                else:
                    g_sz, g_x, g_y = DEFAULT_PHOTO_SIZE_PCT, DEFAULT_PHOTO_X_PCT, DEFAULT_PHOTO_Y_PCT
                st.session_state["calib_loaded_gen"] = selected_gen_cal
                st.session_state["gen_slider_size"] = int(round(g_sz))
                st.session_state["gen_slider_x"] = int(round(g_x))
                st.session_state["gen_slider_y"] = int(round(g_y))

            g_cal_size = st.slider("Taille portrait (% largeur carte) :", min_value=30, max_value=140, key="gen_slider_size")
            g_cal_x = st.slider("Position X (% — 50 = centré) :", min_value=10, max_value=90, key="gen_slider_x")
            g_cal_y = st.slider("Position Y (% — haut vers bas) :", min_value=10, max_value=75, key="gen_slider_y")

            if st.button("💾 Enregistrer calibrage de la génération", type="primary", use_container_width=True, key="btn_save_gen_calib"):
                gen_df = st.session_state.generations_config_df.copy()
                new_g = {"Génération": selected_gen_cal, "Taille (%)": g_cal_size, "Pos_X (%)": g_cal_x, "Pos_Y (%)": g_cal_y}
                if not gen_df.empty and selected_gen_cal.lower() in gen_df["Génération"].str.lower().values:
                    idx = gen_df[gen_df["Génération"].str.lower() == selected_gen_cal.lower()].index[0]
                    for k, v in new_g.items():
                        gen_df.loc[idx, k] = v
                else:
                    gen_df = pd.concat([gen_df, pd.DataFrame([new_g])], ignore_index=True)

                st.session_state.generations_config_df = gen_df
                save_generations_config_df(gen_df)
                st.session_state.gen_cfg_editor_version += 1
                st.success(f"✅ Calibrage enregistré pour toute la génération **{selected_gen_cal}** !")
                st.rerun()

        with col_g_prev:
            st.caption(f"**Aperçu génération `{selected_gen_cal}`** (`{os.path.basename(sample_card_for_gen)}`)")
            img_g_prev = create_player_card(
                sample_card_for_gen,
                selected_gen_player,
                is_custom_fut=False,
                override_font_path=st.session_state.get('active_font_path', DEFAULT_FONT_PATH),
                override_photo_params=(g_cal_size, g_cal_x, g_cal_y),
            )
            if img_g_prev:
                st.image(img_g_prev, width=220)

    else:
        col_cal_ctrl, col_cal_prev = st.columns([1.2, 1])
        with col_cal_ctrl:
            selected_calib_card = st.selectbox(
                "Carte individuelle à ajuster :",
                options=calib_cards,
                format_func=lambda p: f"{os.path.basename(p)} [{get_card_generation(p)}]",
                key="calib_card_select"
            )
            selected_calib_player = st.selectbox("Portrait témoin :", options=sample_options, key="calib_player_select")

            card_basename = os.path.basename(selected_calib_card)
            has_individual_override = (
                not st.session_state.cards_config_df.empty
                and "Carte" in st.session_state.cards_config_df.columns
                and card_basename in st.session_state.cards_config_df["Carte"].values
            )
            if has_individual_override:
                st.info(f"🎯 **{card_basename}** possède un réglage individuel actif.")
            else:
                st.caption(f"🧬 **{card_basename}** utilise actuellement le réglage de la génération `{get_card_generation(selected_calib_card)}`.")

            if st.session_state.get("calib_loaded_card") != card_basename:
                cur_size, cur_x, cur_y = get_card_photo_params(selected_calib_card)
                st.session_state["calib_loaded_card"] = card_basename
                st.session_state["calib_slider_size"] = int(round(cur_size))
                st.session_state["calib_slider_x"] = int(round(cur_x))
                st.session_state["calib_slider_y"] = int(round(cur_y))

            cal_size = st.slider("Taille portrait (% largeur carte) :", min_value=30, max_value=140, key="calib_slider_size")
            cal_x = st.slider("Position X (% — 50 = centré) :", min_value=10, max_value=90, key="calib_slider_x")
            cal_y = st.slider("Position Y (% — haut vers bas) :", min_value=10, max_value=75, key="calib_slider_y")

            c_btn1, c_btn2 = st.columns(2)
            with c_btn1:
                if st.button("💾 Enregistrer cette carte", type="primary", use_container_width=True, key="btn_save_single_calib"):
                    cfg_df = st.session_state.cards_config_df.copy()
                    new_entry = {"Carte": card_basename, "Taille (%)": cal_size, "Pos_X (%)": cal_x, "Pos_Y (%)": cal_y}
                    if not cfg_df.empty and card_basename in cfg_df["Carte"].values:
                        idx = cfg_df[cfg_df["Carte"] == card_basename].index[0]
                        for k, v in new_entry.items():
                            cfg_df.loc[idx, k] = v
                    else:
                        cfg_df = pd.concat([cfg_df, pd.DataFrame([new_entry])], ignore_index=True)

                    st.session_state.cards_config_df = cfg_df
                    save_cards_config_df(cfg_df)
                    st.session_state.cards_cfg_editor_version += 1
                    st.success(f"✅ Réglage individuel enregistré pour **{card_basename}** !")
                    st.rerun()

            with c_btn2:
                if st.button("↩️ Retour génération", use_container_width=True, disabled=not has_individual_override, key="btn_reset_single_calib"):
                    cfg_df = st.session_state.cards_config_df.copy()
                    cfg_df = cfg_df[cfg_df["Carte"] != card_basename].reset_index(drop=True)
                    st.session_state.cards_config_df = cfg_df
                    st.session_state.pop("calib_loaded_card", None)
                    save_cards_config_df(cfg_df)
                    st.session_state.cards_cfg_editor_version += 1
                    st.success(f"✅ Exception supprimée pour **{card_basename}** (retour à la génération).")
                    st.rerun()

        with col_cal_prev:
            st.caption(f"**Aperçu temps réel ({card_basename})**")
            calib_preview_img = create_player_card(
                selected_calib_card,
                selected_calib_player,
                is_custom_fut=False,
                override_font_path=st.session_state.get('active_font_path', DEFAULT_FONT_PATH),
                override_photo_params=(cal_size, cal_x, cal_y)
            )
            if calib_preview_img:
                st.image(calib_preview_img, width=220)

    st.write("---")
    if st.button("📥 Forcer la réimportation de `database_cartes_config.xlsx`", key="btn_reimport_cards_xlsx"):
        res_imp = import_generations_config_excel(force_overwrite=True)
        st.session_state["last_reimport_info"] = res_imp
        st.session_state.generations_config_df = load_generations_config_df()
        st.session_state.pop("calib_loaded_gen", None)
        st.session_state.gen_cfg_editor_version += 1
        st.rerun()

    if "last_reimport_info" in st.session_state:
        info = st.session_state["last_reimport_info"]
        if info.get("error"):
            st.error(f"⚠️ Réimportation : {info['error']} (Colonnes vues : `{info.get('columns')}`)")
        elif info.get("imported", 0) > 0:
            st.success(f"✅ {info['imported']} génération(s) importée(s) depuis `database_cartes_config.xlsx` !")
        else:
            st.warning(
                f"⚠️ 0 ligne importée (Fichier présent : `{info.get('exists')}`, "
                f"Colonnes détectées : `{info.get('columns')}`)."
            )

    st.subheader("🧬 Table SQLite — Réglages par Génération (Défaut)")
    edited_gen_df = st.data_editor(
        st.session_state.generations_config_df,
        num_rows="dynamic",
        hide_index=True,
        use_container_width=True,
        key=f"editor_gen_cfg_{st.session_state.gen_cfg_editor_version}"
    )
    if st.button("💾 Enregistrer les générations", key="btn_save_gen_table"):
        st.session_state.generations_config_df = edited_gen_df
        st.session_state.pop("calib_loaded_gen", None)
        save_generations_config_df(edited_gen_df)
        st.success("✅ Table `generation_config` sauvegardée !")
        st.rerun()

    st.subheader("🃏 Table SQLite — Exceptions Individuelles par Carte")
    edited_cfg_df = st.data_editor(
        st.session_state.cards_config_df,
        num_rows="dynamic",
        hide_index=True,
        use_container_width=True,
        key=f"editor_cards_cfg_{st.session_state.cards_cfg_editor_version}"
    )
    if st.button("💾 Enregistrer les exceptions cartes", key="btn_save_cfg_table"):
        st.session_state.cards_config_df = edited_cfg_df
        st.session_state.pop("calib_loaded_card", None)
        save_cards_config_df(edited_cfg_df)
        st.success("✅ Table `cartes_config` sauvegardée !")
        st.rerun()

# ==========================================
# 🖼️ TAB GALERIE CARTES NUES
# ==========================================
with tab_gallery:
    st.header("🖼️ Cartes Nues")

    gallery_cards = get_available_cards_list()
    if not gallery_cards:
        st.info("Aucune carte disponible.")
    else:
        c_ctrl1, c_ctrl2 = st.columns(2)
        with c_ctrl1:
            nb_cols_cards = st.slider("Cartes par ligne :", min_value=2, max_value=6, value=4, key="gallery_cards_cols")
        with c_ctrl2:
            card_width_px = st.slider("Largeur des cartes (px) :", min_value=100, max_value=300, value=160, step=20, key="gallery_cards_width")

        for start_idx in range(0, len(gallery_cards), nb_cols_cards):
            row_cards = gallery_cards[start_idx:start_idx + nb_cols_cards]
            cols = st.columns(nb_cols_cards)
            for idx_c, card_path in enumerate(row_cards):
                with cols[idx_c]:
                    card_name = os.path.basename(card_path)
                    if os.path.exists(card_path):
                        try:
                            with Image.open(card_path) as img_raw:
                                img_raw.load()
                                st.image(img_raw.convert("RGBA"), width=card_width_px)
                        except Exception as e:
                            st.error(f"⚠️ {card_name} : {e}")
                    else:
                        st.warning("⚠️ Introuvable")
                    st.caption(card_name)

# ==========================================
# 🏃 TAB 2 : GESTION DES BASES & PHOTOS
# ==========================================
with tab2:
    st.header("Gestion des Bases de Données (SQLite) & Photos")
    subtab_players, subtab_jokers, subtab_injuries, subtab_photos = st.tabs([
        "📋 Base Joueurs",
        "🃏 Base Jokers",
        "🩺 États & Blessures",
        "📸 Gestion des Photos",
    ])

    with subtab_players:
        with st.expander("➕ Ajouter un joueur"):
            with st.form("form_add_player_tab2"):
                name = st.text_input("Nom / Pseudo")
                att_l = st.selectbox("Attaque", options=NUMERIC_OPTIONS, index=4, key="add_p_att")
                def_l = st.selectbox("Défense", options=NUMERIC_OPTIONS, index=4, key="add_p_def")
                gk_l = st.selectbox("Gardien", options=NUMERIC_OPTIONS, index=0, key="add_p_gk")
                col_l = st.selectbox("Collectif", options=NUMERIC_OPTIONS, index=4, key="add_p_col")
                surnames = st.text_input("Surnoms")
                if st.form_submit_button("Ajouter"):
                    if name.strip():
                        new_p = pd.DataFrame({"Nom du Joueur": [name.strip()], "Attaque": [att_l], "Défense": [def_l], "Gardien": [gk_l], "Collectif": [col_l], "Surnoms": [surnames.strip()], "Photo": [""]})
                        st.session_state.players_df = pd.concat([st.session_state.players_df, new_p], ignore_index=True)
                        save_players_df(st.session_state.players_df)
                        st.rerun()

        edited_players = st.data_editor(st.session_state.players_df, hide_index=True, use_container_width=True, key=f"editor_players_{st.session_state.db_editor_version}")
        if st.button("💾 Enregistrer modifications joueurs", key="btn_save_players_db", type="primary"):
            st.session_state.players_df = edited_players
            save_players_df(edited_players)
            st.success("✅ Sauvegardé dans `soccer_ffl.db` !")
            st.rerun()

    with subtab_jokers:
        edited_jokers_df = st.data_editor(st.session_state.jokers_db, num_rows="dynamic", hide_index=True, use_container_width=True, key=f"editor_jokers_{st.session_state.jokers_editor_version}")
        if st.button("💾 Enregistrer modifications jokers", key="btn_save_jokers_db", type="primary"):
            st.session_state.jokers_db = edited_jokers_df
            save_jokers_df(edited_jokers_df)
            st.success("✅ Sauvegardé dans `soccer_ffl.db` !")
            st.rerun()

    with subtab_injuries:
        st.subheader("🩺 Catalogue des États, Fatigue & Blessures")
        st.caption("Ajoute, modifie ou supprime ici les modèles d'états/blessures et leurs modifications d'attributs (ex. `-2` en Attaque, `-1` en Collectif).")
        edited_injuries_df = st.data_editor(
            st.session_state.injuries_states_df,
            num_rows="dynamic",
            hide_index=True,
            use_container_width=True,
            key=f"editor_injuries_states_{st.session_state.injuries_editor_version}",
        )
        if st.button("💾 Enregistrer états & blessures", key="btn_save_injuries_db", type="primary"):
            st.session_state.injuries_states_df = edited_injuries_df
            save_injuries_states_df(edited_injuries_df)
            st.success("✅ Catalogue des états & blessures sauvegardé dans `soccer_ffl.db` !")
            st.rerun()

    with subtab_photos:
        st.subheader("📸 Upload & Liaison simple des photos")

        reg_list = st.session_state.players_df["Nom du Joueur"].tolist() if not st.session_state.players_df.empty else []
        jok_list = [f"Joker {j}" for j in st.session_state.jokers_db["Nom Joker"].tolist()] if not st.session_state.jokers_db.empty and "Nom Joker" in st.session_state.jokers_db.columns else []
        all_linkable_players = sorted(list(set(reg_list + jok_list)))

        if all_linkable_players:
            selected_player_to_photo = st.selectbox("Associer une photo à :", options=all_linkable_players, key="select_player_photo_target")
            uploaded_raw_file = st.file_uploader("Sélectionner la photo (PNG / JPG) :", type=["png", "jpg", "jpeg"], key="upload_raw_photo_file")

            if uploaded_raw_file and st.button("📤 Enregistrer et lier la photo", type="primary"):
                photo_bytes = uploaded_raw_file.getvalue()
                try:
                    with Image.open(io.BytesIO(photo_bytes)) as check_img:
                        check_img.verify()
                    with Image.open(io.BytesIO(photo_bytes)) as check_img_load:
                        check_img_load.load()
                except Exception as e:
                    st.error(f"❌ Fichier image invalide ou corrompu : {e}")
                    st.stop()

                clean_target_name = re.sub(r'^joker\s+', '', selected_player_to_photo.strip().lower())
                file_id = get_player_id(clean_target_name)
                ext = os.path.splitext(uploaded_raw_file.name)[1].lower()
                if ext not in ['.png', '.jpg', '.jpeg']:
                    ext = '.png'

                new_filename = f"{file_id}{ext}"
                target_photo_path = os.path.join(PHOTO_JOUEUR_DIR, new_filename)

                with open(target_photo_path, "wb") as f:
                    f.write(photo_bytes)

                if selected_player_to_photo in reg_list:
                    idx = st.session_state.players_df[st.session_state.players_df["Nom du Joueur"] == selected_player_to_photo].index[0]
                    st.session_state.players_df.loc[idx, "Photo"] = new_filename
                    save_players_df(st.session_state.players_df)
                    st.session_state.db_editor_version += 1
                elif selected_player_to_photo.startswith("Joker "):
                    joker_real_name = selected_player_to_photo.replace("Joker ", "").strip()
                    idx = st.session_state.jokers_db[st.session_state.jokers_db["Nom Joker"] == joker_real_name].index[0]
                    st.session_state.jokers_db.loc[idx, "Photo"] = new_filename
                    save_jokers_df(st.session_state.jokers_db)
                    st.session_state.jokers_editor_version += 1

                st.success(f"✅ Photo enregistrée et liée à **{selected_player_to_photo}** !")
                st.rerun()

        st.write("---")
        st.markdown("##### 🗑️ Gestion des photos enregistrées")
        if os.path.exists(PHOTO_JOUEUR_DIR):
            existing_photos = [f for f in os.listdir(PHOTO_JOUEUR_DIR) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
            if existing_photos:
                p_cols = st.columns(3)
                for idx_ph, p_file in enumerate(existing_photos):
                    with p_cols[idx_ph % 3]:
                        full_path = os.path.join(PHOTO_JOUEUR_DIR, p_file)
                        safe_display_photo(full_path, caption=p_file, width=100)

                        matched_player = "Aucun"
                        for p in reg_list:
                            if get_player_photo_path(p) == full_path:
                                matched_player = f"Joueur: {p}"
                                break
                        if matched_player == "Aucun":
                            for j in jok_list:
                                if get_player_photo_path(j) == full_path:
                                    matched_player = f"Joker: {j}"
                                    break
                        st.caption(f"Lié à : **{matched_player}**")

                        if st.button(f"🗑️ Supprimer", key=f"del_photo_{p_file}_{idx_ph}"):
                            try:
                                os.remove(full_path)
                            except Exception:
                                pass

                            if not st.session_state.players_df.empty and "Photo" in st.session_state.players_df.columns:
                                st.session_state.players_df.loc[st.session_state.players_df["Photo"] == p_file, "Photo"] = ""
                                save_players_df(st.session_state.players_df)
                                st.session_state.db_editor_version += 1

                            if not st.session_state.jokers_db.empty and "Photo" in st.session_state.jokers_db.columns:
                                st.session_state.jokers_db.loc[st.session_state.jokers_db["Photo"] == p_file, "Photo"] = ""
                                save_jokers_df(st.session_state.jokers_db)
                                st.session_state.jokers_editor_version += 1

                            st.success(f"Photo **{p_file}** supprimée !")
                            st.rerun()
            else:
                st.info("Aucune photo enregistrée.")
