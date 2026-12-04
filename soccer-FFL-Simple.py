import datetime
import json
import os
import random
import re
import pandas as pd
import streamlit as st

from db_sync import (
    DEFAULT_PHOTO_SIZE_PCT,
    DEFAULT_PHOTO_X_PCT,
    DEFAULT_PHOTO_Y_PCT,
    delete_field_catalog_item,
    delete_field_position,
    import_generations_config_excel,
    init_database,
    insert_history_match,
    load_cards_config_df,
    load_field_positions_df,
    load_fields_catalog_df,
    load_generations_config_df,
    load_history_df,
    load_injuries_states_df,
    load_jokers_df,
    load_players_df,
    rename_field_display_name,
    resolve_field_image_src,
    save_cards_config_df,
    save_field_position,
    save_generations_config_df,
    save_injuries_states_df,
    save_jokers_df,
    save_players_df,
    text_to_score,
    upsert_field_catalog_item,
)

FIELDS_DIR = "terrains"
PHOTOS_DIRS = ["photos", "images", "joueurs", "."]
os.makedirs(FIELDS_DIR, exist_ok=True)

DEFAULT_SLOTS = [
    ("T1_1", "Équipe 1 — Poste 1", 12.0, 22.0, 1.0),
    ("T1_2", "Équipe 1 — Poste 2", 26.0, 32.0, 1.0),
    ("T1_3", "Équipe 1 — Poste 3", 26.0, 68.0, 1.0),
    ("T1_4", "Équipe 1 — Poste 4", 42.0, 26.0, 1.0),
    ("T1_5", "Équipe 1 — Poste 5", 42.0, 74.0, 1.0),
    ("T2_1", "Équipe 2 — Poste 1", 88.0, 78.0, 1.0),
    ("T2_2", "Équipe 2 — Poste 2", 74.0, 68.0, 1.0),
    ("T2_3", "Équipe 2 — Poste 3", 74.0, 32.0, 1.0),
    ("T2_4", "Équipe 2 — Poste 4", 58.0, 74.0, 1.0),
    ("T2_5", "Équipe 2 — Poste 5", 58.0, 26.0, 1.0),
]

FONT_OPTIONS = {
    "Système (Défaut)": "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
    "Inter (Moderne)": "'Inter', system-ui, sans-serif",
    "Montserrat (Sportif)": "'Montserrat', system-ui, sans-serif",
    "Oswald (Impact / Stade)": "'Oswald', system-ui, sans-serif",
    "Roboto Mono (Stats / Technique)": "'Roboto Mono', monospace",
}

st.set_page_config(
    page_title="Soccer FFL Kompo",
    page_icon="⚽",
    layout="wide",
)

# Toujours initialiser la BDD en premier avant toute requête
init_database()


def _has_player_photo(photo_val: str) -> bool:
    p = str(photo_val or "").strip()
    if not p or p.lower() == "nan":
        return False
    if p.startswith("data:image") or p.startswith("http://") or p.startswith("https://"):
        return True
    for d in PHOTOS_DIRS:
        candidate = os.path.join(d, p) if d != "." else p
        if os.path.isfile(candidate):
            return True
    # Si le nom de fichier photo est renseigné dans la colonne Photo, on le signale aussi
    return bool(os.path.splitext(p)[1])


def _normalize_token(txt: str) -> str:
    s = str(txt or "").lower().strip()
    replacements = {
        "é": "e", "è": "e", "ê": "e", "ë": "e",
        "à": "a", "â": "a", "ä": "a",
        "î": "i", "ï": "i",
        "ô": "o", "ö": "o",
        "ù": "u", "û": "u", "ü": "u",
        "ç": "c",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    return re.sub(r"[^a-z0-9\s]", " ", s)


def _parse_whatsapp_attendance(raw_text: str, players_df: pd.DataFrame) -> tuple[list[str], list[str], list[str]]:
    """
    Analyse un texte WhatsApp et retourne :
    (joueurs_detectes, jokers_detectes, lignes_non_reconnues)
    """
    if not raw_text or not raw_text.strip() or players_df.empty:
        return [], [], []

    aliases: list[tuple[str, str]] = []
    for _, r in players_df.iterrows():
        pname = str(r.get("Nom du Joueur", "")).strip()
        if not pname:
            continue
        aliases.append((_normalize_token(pname), pname))
        surnoms = str(r.get("Surnoms", "") or "")
        for s in re.split(r"[,;/|\n]+", surnoms):
            s_clean = _normalize_token(s)
            if len(s_clean) >= 2:
                aliases.append((s_clean, pname))

    # Tri par longueur décroissante pour matcher les noms composés avant les prénoms courts
    aliases.sort(key=lambda item: len(item[0]), reverse=True)

    detected_players: list[str] = []
    detected_jokers: list[str] = []
    unmatched_lines: list[str] = []

    absent_markers = ("absent", "pas la", "pas là", "bless", "forfait", "out", "non dispo", "je peux pas")

    for line in raw_text.splitlines():
        line_str = line.strip()
        if not line_str:
            continue
        norm_line = f" {_normalize_token(line_str)} "

        # Ignore les lignes explicitement marquées absentes
        if any(m in norm_line for m in absent_markers):
            continue

        line_matched = False

        # Détection éventuelle d'un joker sur la ligne
        joker_match = re.search(r"\bjoker\s+([a-zà-ÿ0-9_-]+)", line_str, flags=re.IGNORECASE)
        if joker_match:
            j_name = f"Joker {joker_match.group(1).strip().title()}"
            if j_name not in detected_jokers:
                detected_jokers.append(j_name)
            line_matched = True

        for alias_norm, pname in aliases:
            if re.search(rf"(?<!\w){re.escape(alias_norm)}(?!\w)", norm_line):
                if pname not in detected_players:
                    detected_players.append(pname)
                line_matched = True

        if not line_matched and len(re.sub(r"[^a-zA-ZÀ-ÿ]", "", line_str)) >= 2:
            unmatched_lines.append(line_str)

    return detected_players, detected_jokers, unmatched_lines


def _sync_local_fields_and_load_catalog():
    local_files = sorted([
        f
        for f in os.listdir(FIELDS_DIR)
        if os.path.isfile(os.path.join(FIELDS_DIR, f))
        and os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg", ".webp")
    ])
    cat_df = load_fields_catalog_df()
    cat_map = {
        r["file_key"]: {
            "display_name": r["display_name"],
            "image_b64": r["image_b64"],
        }
        for _, r in cat_df.iterrows()
    }
    for fname in local_files:
        if fname not in cat_map:
            with open(os.path.join(FIELDS_DIR, fname), "rb") as f:
                upsert_field_catalog_item(
                    file_key=fname,
                    display_name=os.path.splitext(fname)[0],
                    image_bytes=f.read(),
                )
    cat_df = load_fields_catalog_df()
    cat_map = {
        r["file_key"]: {
            "display_name": r["display_name"],
            "image_b64": r["image_b64"],
        }
        for _, r in cat_df.iterrows()
    }
    all_keys = list(dict.fromkeys(list(cat_map.keys()) + local_files))
    return all_keys, cat_map


def _compute_team_stats(team_players: list[dict]) -> tuple[int, int, int, int]:
    if not team_players:
        return (0, 0, 0, 0)
    att = round(sum(p["Attaque"] for p in team_players) / len(team_players))
    dfn = round(sum(p["Défense"] for p in team_players) / len(team_players))
    gk = round(sum(p["Gardien"] for p in team_players) / len(team_players))
    col = round(sum(p["Collectif"] for p in team_players) / len(team_players))
    return (int(att), int(dfn), int(gk), int(col))


def _balance_teams(pool: list[dict], tries: int = 400) -> tuple[list[dict], list[dict]]:
    if len(pool) <= 1:
        return (list(pool), [])
    best_diff = float("inf")
    best_t1, best_t2 = [], []
    half = len(pool) // 2

    for _ in range(tries):
        shuffled = pool[:]
        random.shuffle(shuffled)
        t1 = shuffled[:half]
        t2 = shuffled[half:]
        s1 = _compute_team_stats(t1)
        s2 = _compute_team_stats(t2)
        diff = abs(s1[0] - s2[0]) + abs(s1[1] - s2[1]) + abs(s1[2] - s2[2]) + abs(s1[3] - s2[3])
        if diff < best_diff:
            best_diff = diff
            best_t1, best_t2 = t1, t2
            if best_diff == 0:
                break
    return best_t1, best_t2


def _apply_visual_theme(font_family: str, card_title_px: int, card_radius_px: int, card_bg_alpha: float):
    css_block = (
        "<style>"
        "@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&family=Montserrat:wght@500;700;800&family=Oswald:wght@500;700&family=Roboto+Mono:wght@500;700&display=swap');"
        f"html, body, [class*='stApp'], .stMarkdown, .stButton button, .stSelectbox, .stMultiSelect, .stTextInput, .stTextArea {{ font-family: {font_family} !important; }}"
        f".ffl-card-box {{ border-radius: {card_radius_px}px !important; background: rgba(15, 23, 42, {card_bg_alpha}) !important; font-size: {card_title_px}px !important; }}"
        "</style>"
    )
    st.markdown(css_block, unsafe_allow_html=True)


def _render_field_composition(
    field_key: str,
    cat_map: dict,
    team1: list[dict],
    team2: list[dict],
    card_size_pct: float,
    pos_dict: dict,
    active_slot: str | None = None,
    show_grid_for_slot: bool = False,
    min_height_px: int = 580,
    max_width_px: int = 1280,
    generation_label: str = "",
    special_card_label: str = "",
):
    info = cat_map.get(field_key, {})
    title = info.get("display_name") or os.path.splitext(field_key)[0]
    img_src = resolve_field_image_src(field_key, info.get("image_b64", ""), FIELDS_DIR)

    t1_slots = [s[0] for s in DEFAULT_SLOTS if s[0].startswith("T1_")]
    t2_slots = [s[0] for s in DEFAULT_SLOTS if s[0].startswith("T2_")]

    assignments = {}
    for idx, p in enumerate(team1[:5]):
        assignments[t1_slots[idx]] = (p, "#38bdf8")
    for idx, p in enumerate(team2[:5]):
        assignments[t2_slots[idx]] = (p, "#f87171")

    if not assignments:
        for slot_id, _, _, _, _ in DEFAULT_SLOTS:
            col = "#38bdf8" if slot_id.startswith("T1_") else "#f87171"
            assignments[slot_id] = (
                {
                    "Nom": slot_id.replace("T1_", "E1-").replace("T2_", "E2-"),
                    "Note": "",
                },
                col,
            )

    overlay_parts = []
    for slot_id, _, def_x, def_y, def_scale in DEFAULT_SLOTS:
        if slot_id not in assignments:
            continue
        p_data, team_col = assignments[slot_id]
        p_cfg = pos_dict.get(slot_id, {})
        x = float(p_cfg.get("x", def_x))
        y = float(p_cfg.get("y", def_y))
        scale = float(p_cfg.get("scale", def_scale))
        w_pct = float(card_size_pct) * scale
        is_active = active_slot is not None and slot_id == active_slot
        border_col = "#00f0ff" if is_active else team_col
        z_idx = 25 if is_active else 10
        shadow_css = "0 0 16px rgba(0,240,255,0.75)" if is_active else "0 6px 14px rgba(0,0,0,0.45)"

        note_val = p_data.get("Note", "")
        tag_bits = []
        if note_val != "":
            tag_bits.append(f"GEN {note_val}")
        if generation_label and generation_label != "Aucune":
            tag_bits.append(generation_label)
        if special_card_label and special_card_label != "Standard":
            tag_bits.append(special_card_label)

        badge_html = (
            "<span style='font-size:9px;padding:1px 6px;border-radius:999px;"
            f"background:rgba(255,255,255,0.14);margin-top:3px;'>{' • '.join(tag_bits)}</span>"
            if tag_bits
            else ""
        )

        photo_badge = (
            "<span style='font-size:10px;opacity:0.9;margin-bottom:2px;'>📷</span>"
            if p_data.get("HasPhoto")
            else ""
        )

        card_html = (
            f"<div class='ffl-card-box' style='"
            f"position:absolute;left:{x}%;top:{y}%;width:{w_pct}%;aspect-ratio:3/4;"
            f"transform:translate(-50%,-50%);border:2px solid {border_col};"
            "color:#ffffff;display:flex;flex-direction:column;"
            "align-items:center;justify-content:center;text-align:center;padding:4px;"
            f"font-weight:700;box-shadow:{shadow_css};z-index:{z_idx};pointer-events:none;'>"
            f"{photo_badge}"
            f"<span style='line-height:1.15;word-break:break-word;'>{p_data['Nom']}</span>"
            f"{badge_html}"
            f"<span style='font-size:9px;opacity:0.75;margin-top:2px;'>{scale:.2f}x</span>"
            "</div>"
        )
        overlay_parts.append(card_html)

        if is_active and show_grid_for_slot:
            overlay_parts.append(
                f"<div style='position:absolute;left:0;right:0;top:{y}%;height:1px;background:rgba(0,240,255,0.5);z-index:15;pointer-events:none;'></div>"
                f"<div style='position:absolute;top:0;bottom:0;left:{x}%;width:1px;background:rgba(0,240,255,0.5);z-index:15;pointer-events:none;'></div>"
            )

    if img_src:
        img_tag = (
            f"<img src='{img_src}' alt='{title}' "
            "style='width:100%;height:100%;object-fit:contain;display:block;user-select:none;pointer-events:none;' />"
        )
    else:
        img_tag = (
            "<div style='width:100%;height:100%;display:flex;align-items:center;justify-content:center;"
            f"color:rgba(255,255,255,0.45);font-size:14px;'>Aucun visuel pour « {title} »</div>"
        )

    container_html = (
        "<div style='"
        f"position:relative;width:100%;max-width:{max_width_px}px;aspect-ratio:16/10;"
        f"min-height:{min_height_px}px;margin:0.5rem auto 1rem auto;border-radius:14px;overflow:hidden;"
        "background:radial-gradient(circle at center,rgba(255,255,255,0.06),rgba(0,0,0,0.34));"
        "border:1px solid rgba(255,255,255,0.16);'>"
        f"{img_tag}"
        f"{''.join(overlay_parts)}"
        "</div>"
    )
    st.markdown(container_html, unsafe_allow_html=True)


st.title("⚽ Soccer FFL Kompo")

# États de style / carte / génération dans session_state
if "ui_font_choice" not in st.session_state:
    st.session_state["ui_font_choice"] = "Système (Défaut)"
if "ui_card_font_px" not in st.session_state:
    st.session_state["ui_card_font_px"] = 11
if "ui_card_radius_px" not in st.session_state:
    st.session_state["ui_card_radius_px"] = 10
if "ui_card_alpha" not in st.session_state:
    st.session_state["ui_card_alpha"] = 0.82
if "ui_generation" not in st.session_state:
    st.session_state["ui_generation"] = "Aucune"
if "ui_special_card" not in st.session_state:
    st.session_state["ui_special_card"] = "Standard"

_apply_visual_theme(
    font_family=FONT_OPTIONS.get(st.session_state["ui_font_choice"], FONT_OPTIONS["Système (Défaut)"]),
    card_title_px=int(st.session_state["ui_card_font_px"]),
    card_radius_px=int(st.session_state["ui_card_radius_px"]),
    card_bg_alpha=float(st.session_state["ui_card_alpha"]),
)

tab_match, tab_players, tab_jokers, tab_states, tab_calib, tab_history = st.tabs([
    "🏟️ Composition & Match",
    "👥 Joueurs",
    "🃏 Jokers",
    "🩺 États & Blessures",
    "📐 Calibrage, Cartes & Police",
    "📜 Historique",
])

all_field_keys, catalog_map = _sync_local_fields_and_load_catalog()
players_df = load_players_df()
jokers_df = load_jokers_df()
states_df = load_injuries_states_df()
fp_df = load_field_positions_df()
gen_cfg_df = load_generations_config_df()
cards_cfg_df = load_cards_config_df()

player_names = players_df["Nom du Joueur"].tolist() if not players_df.empty else []
photo_lookup = {}
if not players_df.empty:
    for _, r in players_df.iterrows():
        photo_lookup[str(r["Nom du Joueur"])] = _has_player_photo(r.get("Photo", ""))

if "present_players_ms" not in st.session_state:
    st.session_state["present_players_ms"] = player_names[: min(10, len(player_names))]
else:
    st.session_state["present_players_ms"] = [
        p for p in st.session_state["present_players_ms"] if p in player_names
    ]

# ==============================================================================
# ONGLET 1 : COMPOSITION & MATCH
# ==============================================================================
with tab_match:
    # 1. Analyse de convocation WhatsApp
    with st.expander("💬 Analyse de convocation WhatsApp", expanded=False):
        wa_text = st.text_area(
            "Colle ici la convocation ou les réponses WhatsApp :",
            height=130,
            placeholder="Ex:\nPrésents:\n- Beny\n- Nico P\n- Saumon\n- Joker Léo",
            key="wa_convoc_input",
        )
        wa_c1, wa_c2, wa_c3 = st.columns([1, 1, 2])
        with wa_c1:
            if st.button("🔍 Analyser & Cocher", type="primary", key="btn_parse_wa"):
                det_p, det_j, unmatched = _parse_whatsapp_attendance(wa_text, players_df)
                st.session_state["wa_last_players"] = det_p
                st.session_state["wa_last_jokers"] = det_j
                st.session_state["wa_last_unmatched"] = unmatched
                if det_p:
                    st.session_state["present_players_ms"] = det_p
                    for pname in player_names:
                        st.session_state[f"pchk_{pname}"] = pname in det_p
                st.rerun()
        with wa_c2:
            if st.button("➕ Ajouter aux présents", key="btn_add_wa"):
                det_p, det_j, unmatched = _parse_whatsapp_attendance(wa_text, players_df)
                st.session_state["wa_last_players"] = det_p
                st.session_state["wa_last_jokers"] = det_j
                st.session_state["wa_last_unmatched"] = unmatched
                merged = list(dict.fromkeys(st.session_state.get("present_players_ms", []) + det_p))
                st.session_state["present_players_ms"] = merged
                for pname in merged:
                    st.session_state[f"pchk_{pname}"] = True
                st.rerun()
        with wa_c3:
            if "wa_last_players" in st.session_state:
                st.write(f"**Joueurs détectés ({len(st.session_state['wa_last_players'])}) :** {', '.join(st.session_state['wa_last_players']) or 'Aucun'}")
                if st.session_state.get("wa_last_jokers"):
                    st.write(f"**Jokers détectés :** {', '.join(st.session_state['wa_last_jokers'])}")
                if st.session_state.get("wa_last_unmatched"):
                    st.caption(f"Lignes non reconnues : {' | '.join(st.session_state['wa_last_unmatched'])}")

    # 2. Liste de tous les joueurs à cliquer avec icône photo si présente
    with st.expander("⚡ Sélection rapide cliquable de tous les joueurs (avec icône 📷 si photo)", expanded=True):
        q_c1, q_c2, q_c3 = st.columns([1, 1, 2])
        with q_c1:
            if st.button("✅ Tout sélectionner", key="btn_sel_all_players"):
                st.session_state["present_players_ms"] = player_names[:]
                for p in player_names:
                    st.session_state[f"pchk_{p}"] = True
                st.rerun()
        with q_c2:
            if st.button("🧹 Tout décocher", key="btn_clear_all_players"):
                st.session_state["present_players_ms"] = []
                for p in player_names:
                    st.session_state[f"pchk_{p}"] = False
                st.rerun()
        with q_c3:
            search_q = st.text_input("Filtrer un joueur / surnom :", value="", placeholder="Tape un nom...", key="quick_player_filter").strip().lower()

        filtered_players = []
        if not players_df.empty:
            for _, r in players_df.iterrows():
                pname = str(r["Nom du Joueur"])
                surn = str(r.get("Surnoms", "") or "")
                if not search_q or search_q in pname.lower() or search_q in surn.lower():
                    filtered_players.append(pname)

        if not filtered_players:
            st.info("Aucun joueur trouvé.")
        else:
            current_set = set(st.session_state.get("present_players_ms", []))
            grid_cols = st.columns(5)
            changed_from_grid = False
            for idx, pname in enumerate(filtered_players):
                chk_key = f"pchk_{pname}"
                if chk_key not in st.session_state:
                    st.session_state[chk_key] = pname in current_set
                elif (pname in current_set) != st.session_state[chk_key] and not st.session_state.get("_syncing_ms", False):
                    st.session_state[chk_key] = pname in current_set

                has_ph = photo_lookup.get(pname, False)
                lbl = f"{pname} 📷" if has_ph else pname
                with grid_cols[idx % 5]:
                    prev_val = st.session_state[chk_key]
                    new_val = st.checkbox(lbl, key=chk_key)
                    if new_val != prev_val:
                        changed_from_grid = True
                        cur_list = st.session_state.get("present_players_ms", [])
                        if new_val and pname not in cur_list:
                            cur_list.append(pname)
                        elif not new_val and pname in cur_list:
                            cur_list.remove(pname)
                        st.session_state["present_players_ms"] = cur_list
            if changed_from_grid:
                st.rerun()

    # Multiselect synchronisé
    selected_players = st.multiselect(
        "Joueurs présents (liste synchronisée) :",
        options=player_names,
        format_func=lambda n: f"{n} 📷" if photo_lookup.get(n, False) else n,
        key="present_players_ms",
    )

    state_map = {}
    if not states_df.empty:
        for _, r in states_df.iterrows():
            state_map[r["État / Blessure"]] = {
                "Attaque": int(r["Modif Attaque"]),
                "Défense": int(r["Modif Défense"]),
                "Gardien": int(r["Modif Gardien"]),
                "Collectif": int(r["Modif Collectif"]),
            }

    state_options = ["En forme (0)"] + list(state_map.keys())
    player_states = {}
    if selected_players:
        with st.expander("🩺 Ajuster l'état / forme des joueurs présents", expanded=False):
            cols_st = st.columns(min(3, len(selected_players)))
            for idx, pname in enumerate(selected_players):
                with cols_st[idx % len(cols_st)]:
                    player_states[pname] = st.selectbox(
                        pname,
                        options=state_options,
                        index=0,
                        key=f"pstate_{pname}",
                    )

    p_lookup = {r["Nom du Joueur"]: r for _, r in players_df.iterrows()} if not players_df.empty else {}
    pool = []
    for pname in selected_players:
        row = p_lookup.get(pname)
        if row is None:
            continue
        mod = state_map.get(player_states.get(pname, ""), {"Attaque": 0, "Défense": 0, "Gardien": 0, "Collectif": 0})
        att = max(1, min(10, int(row["Attaque"]) + mod["Attaque"]))
        dfn = max(1, min(10, int(row["Défense"]) + mod["Défense"]))
        gk = max(1, min(10, int(row["Gardien"]) + mod["Gardien"]))
        col = max(1, min(10, int(row["Collectif"]) + mod["Collectif"]))
        note = round((att + dfn + col) / 3)
        pool.append({
            "Nom": pname,
            "Attaque": att,
            "Défense": dfn,
            "Gardien": gk,
            "Collectif": col,
            "Note": note,
            "HasPhoto": _has_player_photo(row.get("Photo", "")),
        })

    c_btn1, c_btn2 = st.columns([1, 2])
    with c_btn1:
        if st.button("⚖️ Générer / Équilibrer les équipes", type="primary", key="btn_balance_teams"):
            t1, t2 = _balance_teams(pool)
            st.session_state["team1_comp"] = t1
            st.session_state["team2_comp"] = t2

    with c_btn2:
        chosen_match_field = st.selectbox(
            "Terrain d'affichage :",
            options=all_field_keys if all_field_keys else [""],
            format_func=lambda k: catalog_map.get(k, {}).get("display_name") or os.path.splitext(k)[0] if k else "Aucun terrain",
            key="match_field_choice",
        )

    if "team1_comp" not in st.session_state or "team2_comp" not in st.session_state:
        t1_init, t2_init = _balance_teams(pool)
        st.session_state["team1_comp"] = t1_init
        st.session_state["team2_comp"] = t2_init

    t1 = st.session_state.get("team1_comp", [])
    t2 = st.session_state.get("team2_comp", [])
    s1 = _compute_team_stats(t1)
    s2 = _compute_team_stats(t2)

    m1, m2 = st.columns(2)
    with m1:
        st.markdown(f"### 🔵 Équipe 1 — ATT {s1[0]} | DEF {s1[1]} | GK {s1[2]} | COL {s1[3]}")
        st.write(", ".join([f"{p['Nom']}{' 📷' if p.get('HasPhoto') else ''} ({p['Note']})" for p in t1]) or "Aucun joueur")
    with m2:
        st.markdown(f"### 🔴 Équipe 2 — ATT {s2[0]} | DEF {s2[1]} | GK {s2[2]} | COL {s2[3]}")
        st.write(", ".join([f"{p['Nom']}{' 📷' if p.get('HasPhoto') else ''} ({p['Note']})" for p in t2]) or "Aucun joueur")

    if chosen_match_field:
        fp_match = fp_df[fp_df["field_name"] == chosen_match_field]
        m_size = float(fp_match["card_size_pct"].iloc[0]) if not fp_match.empty else 13.5
        m_pos = {}
        if not fp_match.empty:
            try:
                m_pos = json.loads(fp_match["pos_json"].iloc[0] or "{}")
            except Exception:
                m_pos = {}
        _render_field_composition(
            field_key=chosen_match_field,
            cat_map=catalog_map,
            team1=t1,
            team2=t2,
            card_size_pct=m_size,
            pos_dict=m_pos,
            min_height_px=560,
            max_width_px=1200,
            generation_label=st.session_state.get("ui_generation", "Aucune"),
            special_card_label=st.session_state.get("ui_special_card", "Standard"),
        )

    if st.button("💾 Enregistrer ce match dans l'historique", key="btn_save_history"):
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        match_id = f"M_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        insert_history_match(
            match_id=match_id,
            now_str=now_str,
            t1_names=", ".join([p["Nom"] for p in t1]),
            t1_stats=s1,
            t2_names=", ".join([p["Nom"] for p in t2]),
            t2_stats=s2,
            team1_json=json.dumps(t1, ensure_ascii=False),
            team2_json=json.dumps(t2, ensure_ascii=False),
        )
        st.success(f"Match {match_id} enregistré dans l'historique.")

# ==============================================================================
# ONGLET 2 : JOUEURS
# ==============================================================================
with tab_players:
    st.subheader("👥 Base des Joueurs")
    with_photo_cnt = sum(1 for v in photo_lookup.values() if v)
    st.caption(f"Total joueurs : {len(players_df)} — Avec photo renseignée (📷) : {with_photo_cnt}")

    edited_players = st.data_editor(
        players_df,
        num_rows="dynamic",
        width="stretch",
        key="players_editor",
    )
    if st.button("💾 Sauvegarder les joueurs", key="btn_save_players"):
        save_players_df(edited_players)
        st.success("Joueurs enregistrés dans la BDD.")
        st.rerun()

# ==============================================================================
# ONGLET 3 : JOKERS
# ==============================================================================
with tab_jokers:
    st.subheader("🃏 Base des Jokers")
    edited_jokers = st.data_editor(
        jokers_df,
        num_rows="dynamic",
        width="stretch",
        key="jokers_editor",
    )
    if st.button("💾 Sauvegarder les jokers", key="btn_save_jokers"):
        save_jokers_df(edited_jokers)
        st.success("Jokers enregistrés dans la BDD.")
        st.rerun()

# ==============================================================================
# ONGLET 4 : ÉTATS & BLESSURES
# ==============================================================================
with tab_states:
    st.subheader("🩺 États, Forme & Blessures")
    edited_states = st.data_editor(
        states_df,
        num_rows="dynamic",
        width="stretch",
        key="states_editor",
    )
    if st.button("💾 Sauvegarder les états", key="btn_save_states"):
        save_injuries_states_df(edited_states)
        st.success("États enregistrés dans la BDD.")
        st.rerun()

# ==============================================================================
# ONGLET 5 : CALIBRAGE, CARTES & POLICE
# ==============================================================================
with tab_calib:
    st.subheader("📐 Calibrage Terrains, Cartes, Générations & Police")

    sub_t1, sub_t2, sub_t3, sub_t4 = st.tabs([
        "🏟️ Terrain & Positions 3D",
        "🧬 Générations",
        "🃏 Cartes Spéciales",
        "🔤 Police & Style Cartes",
    ])

    with sub_t1:
        st.caption("Upload direct en BDD, renommage à chaud sans toucher au nom du fichier, et aperçu grand format.")

        with st.expander("📤 Ajouter un terrain dans la BDD", expanded=False):
            up_c1, up_c2 = st.columns([2, 2])
            with up_c1:
                uploaded_field = st.file_uploader(
                    "Choisir un visuel de terrain (PNG / JPG / WEBP)",
                    type=["png", "jpg", "jpeg", "webp"],
                    key="up_field_file",
                )
            with up_c2:
                default_lbl = os.path.splitext(uploaded_field.name)[0] if uploaded_field else ""
                custom_lbl = st.text_input(
                    "Nom d'affichage en BDD (optionnel)",
                    value=default_lbl,
                    placeholder="Ex: Terrain Volcan 3D",
                    key="up_field_label",
                )
            if uploaded_field is not None and st.button("📥 Enregistrer dans la BDD", key="btn_add_field_db"):
                final_lbl = custom_lbl.strip() or os.path.splitext(uploaded_field.name)[0]
                upsert_field_catalog_item(
                    file_key=uploaded_field.name,
                    display_name=final_lbl,
                    image_bytes=uploaded_field.getvalue(),
                )
                st.success(f"Terrain « {final_lbl} » ajouté en BDD.")
                st.rerun()

        if not all_field_keys:
            st.info("Aucun terrain disponible. Ajoute un visuel via l'upload ci-dessus ou dans `terrains/`.")
        else:
            sel_c, ren_c = st.columns([2, 2])
            with sel_c:
                selected_key = st.selectbox(
                    "Terrain à calibrer :",
                    options=all_field_keys,
                    format_func=lambda k: f"{catalog_map.get(k, {}).get('display_name') or os.path.splitext(k)[0]}  ({k})",
                    key="calib_selected_field_key",
                )

            cur_info = catalog_map.get(selected_key, {})
            cur_name = cur_info.get("display_name") or os.path.splitext(selected_key)[0]

            with ren_c:
                edited_field_name = st.text_input(
                    "Renommer ce terrain (BDD) :",
                    value=cur_name,
                    key=f"rename_input_{selected_key}",
                )
                act_c1, act_c2 = st.columns([1, 1])
                with act_c1:
                    if st.button("💾 Renommer", key=f"btn_rename_apply_{selected_key}"):
                        if edited_field_name.strip():
                            rename_field_display_name(selected_key, edited_field_name.strip())
                            st.success(f"Renommé en « {edited_field_name.strip()} ».")
                            st.rerun()
                with act_c2:
                    if st.button("🗑️ Supprimer BDD", key=f"btn_delete_field_db_{selected_key}"):
                        delete_field_catalog_item(selected_key)
                        st.warning(f"« {cur_name} » supprimé de la BDD.")
                        st.rerun()

            fp_sub = fp_df[fp_df["field_name"] == selected_key]
            base_sz_def = float(fp_sub["card_size_pct"].iloc[0]) if not fp_sub.empty else 13.5
            saved_map = {}
            if not fp_sub.empty:
                try:
                    saved_map = json.loads(fp_sub["pos_json"].iloc[0] or "{}")
                except Exception:
                    saved_map = {}

            pos_dict = {}
            for slot_id, _, dx, dy, ds in DEFAULT_SLOTS:
                item = saved_map.get(slot_id, {})
                pos_dict[slot_id] = {
                    "x": float(item.get("x", dx)),
                    "y": float(item.get("y", dy)),
                    "scale": float(item.get("scale", ds)),
                }

            active_title = edited_field_name.strip() or cur_name
            st.markdown(f"### Aperçu temps réel — **{active_title}**")

            card_size_pct = st.slider(
                "Taille de base des cartes (% largeur terrain) :",
                min_value=5.0,
                max_value=26.0,
                value=float(max(5.0, min(26.0, base_sz_def))),
                step=0.25,
                key=f"calib_base_size_{selected_key}",
            )

            with st.expander("✨ Assistant Effet 3D / Perspective rapide", expanded=False):
                persp_intensity = st.slider(
                    "Intensité perspective 3D :",
                    min_value=0.0,
                    max_value=0.6,
                    value=0.25,
                    step=0.02,
                    key=f"persp_intensity_{selected_key}",
                )
                if st.button("🎯 Appliquer l'échelle 3D selon la position Y", key=f"btn_apply_3d_{selected_key}"):
                    for slot_id in pos_dict:
                        y_norm = max(0.0, min(1.0, pos_dict[slot_id]["y"] / 100.0))
                        pos_dict[slot_id]["scale"] = round(0.85 + (y_norm - 0.5) * 2.0 * persp_intensity, 2)
                    save_field_position(selected_key, card_size_pct, pos_dict)
                    st.rerun()

            slot_label_map = {s[0]: s[1] for s in DEFAULT_SLOTS}
            s_c1, s_c2, s_c3, s_c4 = st.columns([2, 1, 1, 1])
            with s_c1:
                active_slot = st.selectbox(
                    "Poste à ajuster :",
                    options=[s[0] for s in DEFAULT_SLOTS],
                    format_func=lambda sid: slot_label_map[sid],
                    key=f"calib_active_slot_{selected_key}",
                )
            with s_c2:
                val_x = st.slider(
                    "Pos X (%)",
                    min_value=0.0,
                    max_value=100.0,
                    value=float(pos_dict[active_slot]["x"]),
                    step=0.5,
                    key=f"calib_x_{selected_key}_{active_slot}",
                )
            with s_c3:
                val_y = st.slider(
                    "Pos Y (%)",
                    min_value=0.0,
                    max_value=100.0,
                    value=float(pos_dict[active_slot]["y"]),
                    step=0.5,
                    key=f"calib_y_{selected_key}_{active_slot}",
                )
            with s_c4:
                val_sc = st.slider(
                    "Échelle 3D",
                    min_value=0.5,
                    max_value=1.6,
                    value=float(pos_dict[active_slot]["scale"]),
                    step=0.02,
                    key=f"calib_sc_{selected_key}_{active_slot}",
                )

            pos_dict[active_slot]["x"] = val_x
            pos_dict[active_slot]["y"] = val_y
            pos_dict[active_slot]["scale"] = val_sc

            _render_field_composition(
                field_key=selected_key,
                cat_map=catalog_map,
                team1=[],
                team2=[],
                card_size_pct=card_size_pct,
                pos_dict=pos_dict,
                active_slot=active_slot,
                show_grid_for_slot=True,
                min_height_px=600,
                max_width_px=1280,
                generation_label=st.session_state.get("ui_generation", "Aucune"),
                special_card_label=st.session_state.get("ui_special_card", "Standard"),
            )

            save_c1, save_c2 = st.columns([1, 1])
            with save_c1:
                if st.button("💾 Enregistrer les positions", type="primary", key=f"btn_save_fpos_{selected_key}"):
                    save_field_position(selected_key, card_size_pct, pos_dict)
                    st.success(f"Positions enregistrées pour « {active_title} ».")
            with save_c2:
                if st.button("↩️ Réinitialiser ce terrain", key=f"btn_reset_fpos_{selected_key}"):
                    delete_field_position(selected_key)
                    st.info("Positions réinitialisées.")
                    st.rerun()

    with sub_t2:
        gen_list = ["Aucune"] + [g for g in gen_cfg_df["Génération"].tolist() if str(g).strip()] if not gen_cfg_df.empty else ["Aucune", "fc-27", "fc-26", "fut-25", "fut-24"]
        cur_gen = st.session_state.get("ui_generation", "Aucune")
        if cur_gen not in gen_list:
            gen_list.append(cur_gen)
        chosen_gen = st.selectbox("Génération active sur les cartes :", options=gen_list, index=gen_list.index(cur_gen), key="sel_active_gen")
        st.session_state["ui_generation"] = chosen_gen

        if st.button("📥 Importer depuis database_cartes_config.xlsx", key="btn_imp_gen_excel"):
            res = import_generations_config_excel(force_overwrite=False)
            if res.get("error"):
                st.error(res["error"])
            else:
                st.success(f"{res.get('imported', 0)} génération(s) importée(s).")
                st.rerun()

        edited_gen = st.data_editor(gen_cfg_df, num_rows="dynamic", width="stretch", key="gen_editor")
        if st.button("💾 Sauvegarder générations", key="btn_save_gen"):
            save_generations_config_df(edited_gen)
            st.success("Configuration des générations enregistrée.")
            st.rerun()

    with sub_t3:
        special_opts = ["Standard", "TOTW", "Hero", "Icone", "Spéciale"]
        if not cards_cfg_df.empty and "Carte" in cards_cfg_df.columns:
            for c_val in cards_cfg_df["Carte"].tolist():
                if str(c_val).strip() and str(c_val).strip() not in special_opts:
                    special_opts.append(str(c_val).strip())
        cur_sp = st.session_state.get("ui_special_card", "Standard")
        if cur_sp not in special_opts:
            special_opts.append(cur_sp)
        chosen_sp = st.selectbox("Style / Type de carte actif :", options=special_opts, index=special_opts.index(cur_sp), key="sel_active_special_card")
        st.session_state["ui_special_card"] = chosen_sp

        edited_cards = st.data_editor(cards_cfg_df, num_rows="dynamic", width="stretch", key="cards_editor")
        if st.button("💾 Sauvegarder cartes spéciales", key="btn_save_cards"):
            save_cards_config_df(edited_cards)
            st.success("Configuration des cartes enregistrée.")
            st.rerun()

    with sub_t4:
        st.caption("Personnalise la police de l'interface, la taille du texte dans les cartes et l'arrondi/opacité des cartes.")
        f_cols = st.columns(2)
        with f_cols[0]:
            font_keys = list(FONT_OPTIONS.keys())
            cur_font = st.session_state.get("ui_font_choice", font_keys[0])
            idx_font = font_keys.index(cur_font) if cur_font in font_keys else 0
            new_font = st.selectbox("Police d'écriture :", options=font_keys, index=idx_font, key="sel_ui_font")
        with f_cols[1]:
            new_card_px = st.slider("Taille texte cartes (px) :", min_value=9, max_value=18, value=int(st.session_state.get("ui_card_font_px", 11)), step=1, key="sld_card_font_px")

        r_cols = st.columns(2)
        with r_cols[0]:
            new_radius = st.slider("Arrondi des cartes (px) :", min_value=0, max_value=24, value=int(st.session_state.get("ui_card_radius_px", 10)), step=1, key="sld_card_radius_px")
        with r_cols[1]:
            new_alpha = st.slider("Opacité fond des cartes :", min_value=0.35, max_value=1.0, value=float(st.session_state.get("ui_card_alpha", 0.82)), step=0.05, key="sld_card_alpha")

        if st.button("✨ Appliquer la police & le style", type="primary", key="btn_apply_font_style"):
            st.session_state["ui_font_choice"] = new_font
            st.session_state["ui_card_font_px"] = new_card_px
            st.session_state["ui_card_radius_px"] = new_radius
            st.session_state["ui_card_alpha"] = new_alpha
            st.success("Style et police appliqués.")
            st.rerun()

# ==============================================================================
# ONGLET 6 : HISTORIQUE
# ==============================================================================
with tab_history:
    st.subheader("📜 Historique des Matchs")
    hist_df = load_history_df()
    if hist_df.empty:
        st.info("Aucun match enregistré pour le moment.")
    else:
        display_cols = [c for c in ["Match_ID", "Date", "T1_Joueurs", "T2_Joueurs", "T1_Att", "T1_Def", "T2_Att", "T2_Def"] if c in hist_df.columns]
        st.dataframe(hist_df[display_cols], width="stretch", hide_index=True)
