import json
import os
import streamlit as st
from db_sync import (
    load_fields_catalog_df,
    upsert_field_catalog_item,
    rename_field_display_name,
    delete_field_catalog_item,
    resolve_field_image_src,
    load_field_positions_df,
    save_field_position,
)

FIELDS_DIR = "terrains"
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

st.subheader("🏟️ Position des Cartes & Effet 3D par Terrain")
st.caption("Upload libre en BDD, renommage à chaud sans toucher au nom du fichier, et aperçu grand format.")

# 1. AJOUT / UPLOAD DIRECT EN BDD
with st.expander("📤 Ajouter un terrain dans la BDD", expanded=False):
    up_col1, up_col2 = st.columns([2, 2])
    with up_col1:
        uploaded_field = st.file_uploader(
            "Visuel du terrain (PNG / JPG / WEBP)",
            type=["png", "jpg", "jpeg", "webp"],
            key="field_uploader_widget",
        )
    with up_col2:
        suggested_label = os.path.splitext(uploaded_field.name)[0] if uploaded_field else ""
        custom_label = st.text_input(
            "Nom d'affichage en BDD (optionnel)",
            value=suggested_label,
            placeholder="Ex: Terrain Volcan 3D",
            key="field_upload_display_name",
        )

    if uploaded_field is not None and st.button("📥 Enregistrer dans la BDD", key="btn_upload_field_db"):
        final_name = custom_label.strip() or os.path.splitext(uploaded_field.name)[0]
        upsert_field_catalog_item(
            file_key=uploaded_field.name,
            display_name=final_name,
            image_bytes=uploaded_field.getvalue(),
        )
        st.success(f"Terrain « {final_name} » enregistré en BDD.")
        st.rerun()

# 2. SYNCHRO DOSSIER LOCAL + CHARGEMENT CATALOGUE BDD
local_files = sorted([
    f for f in os.listdir(FIELDS_DIR)
    if os.path.isfile(os.path.join(FIELDS_DIR, f))
    and os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg", ".webp")
])

catalog_df = load_fields_catalog_df()
catalog_map = {
    r["file_key"]: {"display_name": r["display_name"], "image_b64": r["image_b64"]}
    for _, r in catalog_df.iterrows()
}

for fname in local_files:
    if fname not in catalog_map:
        with open(os.path.join(FIELDS_DIR, fname), "rb") as f:
            upsert_field_catalog_item(
                file_key=fname,
                display_name=os.path.splitext(fname)[0],
                image_bytes=f.read(),
            )

catalog_df = load_fields_catalog_df()
catalog_map = {
    r["file_key"]: {"display_name": r["display_name"], "image_b64": r["image_b64"]}
    for _, r in catalog_df.iterrows()
}

all_field_keys = list(dict.fromkeys(list(catalog_map.keys()) + local_files))
if not all_field_keys:
    st.info("Ajoute un terrain via l'upload ci-dessus ou place un PNG dans `terrains/`.")
    st.stop()

# 3. SÉLECTION + RENOMMAGE À CHAUD
sel_col, ren_col = st.columns([2, 2])
with sel_col:
    selected_key = st.selectbox(
        "Terrain à calibrer :",
        options=all_field_keys,
        format_func=lambda k: f"{catalog_map.get(k, {}).get('display_name') or os.path.splitext(k)[0]}  ({k})",
        key="selected_field_key_calib",
    )

current_info = catalog_map.get(selected_key, {})
current_name = current_info.get("display_name") or os.path.splitext(selected_key)[0]
img_src = resolve_field_image_src(selected_key, current_info.get("image_b64", ""), FIELDS_DIR)

with ren_col:
    edited_name = st.text_input(
        "Renommer ce terrain (BDD) :",
        value=current_name,
        key=f"edit_name_{selected_key}",
    )
    b1, b2 = st.columns([1, 1])
    with b1:
        if st.button("💾 Renommer", key=f"save_name_{selected_key}"):
            if edited_name.strip():
                rename_field_display_name(selected_key, edited_name.strip())
                st.success(f"Renommé en « {edited_name.strip()} ».")
                st.rerun()
    with b2:
        if st.button("🗑️ Supprimer BDD", key=f"del_field_{selected_key}"):
            delete_field_catalog_item(selected_key)
            st.warning(f"« {current_name} » retiré de la BDD.")
            st.rerun()

# 4. CHARGEMENT DES POSITIONS EXISTANTES POUR CE TERRAIN
fp_df = load_field_positions_df()
fp_row = fp_df[fp_df["field_name"] == selected_key]

base_size_default = float(fp_row["card_size_pct"].iloc[0]) if not fp_row.empty else 13.5
saved_pos = {}
if not fp_row.empty:
    try:
        saved_pos = json.loads(fp_row["pos_json"].iloc[0] or "{}")
    except Exception:
        saved_pos = {}

pos_dict = {}
for slot_id, _, def_x, def_y, def_scale in DEFAULT_SLOTS:
    entry = saved_pos.get(slot_id, {})
    pos_dict[slot_id] = {
        "x": float(entry.get("x", def_x)),
        "y": float(entry.get("y", def_y)),
        "scale": float(entry.get("scale", def_scale)),
    }

# 5. APERÇU GRAND FORMAT PLEINE LARGEUR
active_title = edited_name.strip() or current_name
st.markdown(f"### Aperçu temps réel — **{active_title}**")

card_size_pct = st.slider(
    "Taille de base des cartes (% largeur terrain) :",
    min_value=5.0,
    max_value=26.0,
    value=float(max(5.0, min(26.0, base_size_default))),
    step=0.25,
    key=f"base_size_{selected_key}",
)

# Réglage rapide du poste sélectionné + réticule
slot_labels = {s[0]: s[1] for s in DEFAULT_SLOTS}
ctrl_c1, ctrl_c2, ctrl_c3, ctrl_c4 = st.columns([2, 1, 1, 1])
with ctrl_c1:
    active_slot = st.selectbox(
        "Poste à ajuster :",
        options=[s[0] for s in DEFAULT_SLOTS],
        format_func=lambda sid: slot_labels[sid],
        key=f"active_slot_{selected_key}",
    )
with ctrl_c2:
    new_x = st.slider(
        "Pos X (%)",
        min_value=0.0,
        max_value=100.0,
        value=float(pos_dict[active_slot]["x"]),
        step=0.5,
        key=f"pos_x_{selected_key}_{active_slot}",
    )
with ctrl_c3:
    new_y = st.slider(
        "Pos Y (%)",
        min_value=0.0,
        max_value=100.0,
        value=float(pos_dict[active_slot]["y"]),
        step=0.5,
        key=f"pos_y_{selected_key}_{active_slot}",
    )
with ctrl_c4:
    new_scale = st.slider(
        "Échelle 3D",
        min_value=0.5,
        max_value=1.6,
        value=float(pos_dict[active_slot]["scale"]),
        step=0.02,
        key=f"scale_{selected_key}_{active_slot}",
    )

pos_dict[active_slot]["x"] = new_x
pos_dict[active_slot]["y"] = new_y
pos_dict[active_slot]["scale"] = new_scale

# Génération des marqueurs + réticule sur le poste actif
markers_html = []
for slot_id, label, _, _, _ in DEFAULT_SLOTS:
    d = pos_dict[slot_id]
    w_pct = card_size_pct * d["scale"]
    is_active = slot_id == active_slot
    border_col = "#00f0ff" if is_active else ("#38bdf8" if slot_id.startswith("T1_") else "#f87171")
    z_idx = 20 if is_active else 10
    short_tag = slot_id.replace("T1_", "E1-").replace("T2_", "E2-")

    markers_html.append(
        f"""
        <div style="
            position: absolute;
            left: {d['x']}%;
            top: {d['y']}%;
            width: {w_pct}%;
            aspect-ratio: 3 / 4;
            transform: translate(-50%, -50%);
            border: 2px solid {border_col};
            border-radius: 8px;
            background: rgba(15, 23, 42, 0.72);
            color: #ffffff;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            font-size: 11px;
            font-weight: 700;
            box-shadow: {'0 0 14px rgba(0,240,255,0.65)' if is_active else '0 4px 10px rgba(0,0,0,0.4)'};
            z-index: {z_idx};
            pointer-events: none;
        ">
            <span>{short_tag}</span>
            <span style="font-size: 9px; opacity: 0.8;">{d['scale']:.2f}x</span>
        </div>
        """
    )

    if is_active:
        markers_html.append(
            f"""
            <div style="position:absolute;left:0;right:0;top:{d['y']}%;height:1px;background:rgba(0,240,255,0.45);z-index:15;pointer-events:none;"></div>
            <div style="position:absolute;top:0;bottom:0;left:{d['x']}%;width:1px;background:rgba(0,240,255,0.45);z-index:15;pointer-events:none;"></div>
            """
        )

preview_html = f"""
<div style="
    position: relative;
    width: 100%;
    max-width: 1280px;
    aspect-ratio: 16 / 10;
    min-height: 600px;
    margin: 0.5rem auto 1rem auto;
    border-radius: 14px;
    overflow: hidden;
    background: radial-gradient(circle at center, rgba(255,255,255,0.06), rgba(0,0,0,0.32));
    border: 1px solid rgba(255,255,255,0.16);
">
    <img
        src="{img_src}"
        alt="{active_title}"
        style="
            width: 100%;
            height: 100%;
            object-fit: contain;
            display: block;
            user-select: none;
            pointer-events: none;
        "
    />
    {''.join(markers_html)}
</div>
"""
st.markdown(preview_html, unsafe_allow_html=True)

if st.button("💾 Enregistrer les positions du terrain", type="primary", key=f"save_pos_{selected_key}"):
    save_field_position(selected_key, card_size_pct, pos_dict)
    st.success(f"Positions enregistrées pour « {active_title} ».")
