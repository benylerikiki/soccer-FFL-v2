import os
import re
import sqlite3
import time
import pandas as pd
import streamlit as st
from github import Github, GithubException

DB_FILE = "soccer_ffl.db"

DATA_EXCEL = "database_joueurs_v2.xlsx"
JOKERS_EXCEL = "database_jokers.xlsx"
HISTORY_EXCEL = "database_historique.xlsx"
CARDS_CFG_EXCEL = "database_cartes_config.xlsx"

DEFAULT_PHOTO_SIZE_PCT = 82.0
DEFAULT_PHOTO_X_PCT = 50.0
DEFAULT_PHOTO_Y_PCT = 35.0

DEFAULT_INJURIES_STATES = [
    {"libelle": "Mal de tête / Pas frais", "delta_att": -1, "delta_def": 0, "delta_gk": 0, "delta_col": -1},
    {"libelle": "Fatigué", "delta_att": -1, "delta_def": -1, "delta_gk": 0, "delta_col": -1},
    {"libelle": "Gêne musculaire", "delta_att": -2, "delta_def": -1, "delta_gk": 0, "delta_col": 0},
    {"libelle": "Gueule de bois", "delta_att": -2, "delta_def": -1, "delta_gk": -1, "delta_col": -2},
    {"libelle": "Boost / En forme", "delta_att": 1, "delta_def": 1, "delta_gk": 0, "delta_col": 1},
]


def text_to_score(val) -> int:
    if pd.isna(val):
        return 5
    match = re.search(r"-?\d+", str(val))
    if match:
        return max(1, min(10, int(match.group())))
    return 5


def _safe_int(val, default_val: int = 0, min_val: int = -10, max_val: int = 10) -> int:
    if val is None or pd.isna(val):
        return default_val
    try:
        n = int(float(str(val).replace(",", ".").strip()))
        return max(min_val, min(max_val, n))
    except Exception:
        return default_val


def _safe_float(val, default_val: float) -> float:
    if val is None or pd.isna(val):
        return float(default_val)
    try:
        s = str(val).replace("%", "").replace(",", ".").strip()
        if not s:
            return float(default_val)
        return float(s)
    except Exception:
        return float(default_val)


def _pick_col(df: pd.DataFrame, candidates: list):
    lower_map = {str(c).strip().lower(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    return None


def push_db_to_github(commit_message: str = "Mise à jour soccer_ffl.db [via Soccer FFL]", max_retries: int = 3) -> bool:
    token = st.secrets.get("GITHUB_TOKEN")
    repo_name = st.secrets.get("GITHUB_REPO")
    branch = st.secrets.get("GITHUB_BRANCH", "main")

    if not token or not repo_name or not os.path.exists(DB_FILE):
        return False

    try:
        with open(DB_FILE, "rb") as f:
            content_bytes = f.read()

        g = Github(token)
        repo = g.get_repo(repo_name)

        for attempt in range(1, max_retries + 1):
            try:
                file_content = repo.get_contents(DB_FILE, ref=branch)
                repo.update_file(
                    path=file_content.path,
                    message=commit_message,
                    content=content_bytes,
                    sha=file_content.sha,
                    branch=branch,
                )
                return True
            except GithubException as ge:
                if ge.status == 404:
                    repo.create_file(
                        path=DB_FILE,
                        message=commit_message,
                        content=content_bytes,
                        branch=branch,
                    )
                    return True
                if ge.status == 409 and attempt < max_retries:
                    time.sleep(0.5 * attempt)
                    continue
                raise ge

        return False
    except Exception as e:
        st.error(f"❌ Erreur synchronisation GitHub ({DB_FILE}) : {e}")
        return False


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS joueurs (
            nom_joueur TEXT PRIMARY KEY,
            attaque INTEGER NOT NULL DEFAULT 5,
            defense INTEGER NOT NULL DEFAULT 5,
            gardien INTEGER NOT NULL DEFAULT 1,
            collectif INTEGER NOT NULL DEFAULT 5,
            surnoms TEXT NOT NULL DEFAULT '',
            photo TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jokers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom_joker TEXT NOT NULL,
            joueur_rattache TEXT NOT NULL DEFAULT 'Aucun',
            note_globale INTEGER NOT NULL DEFAULT 5,
            attaque INTEGER NOT NULL DEFAULT 5,
            defense INTEGER NOT NULL DEFAULT 5,
            gardien INTEGER NOT NULL DEFAULT 1,
            collectif INTEGER NOT NULL DEFAULT 5,
            photo TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS historique (
            id_match TEXT PRIMARY KEY,
            date_match TEXT NOT NULL,
            t1_joueurs TEXT NOT NULL,
            t1_att INTEGER NOT NULL DEFAULT 0,
            t1_def INTEGER NOT NULL DEFAULT 0,
            t1_gk INTEGER NOT NULL DEFAULT 0,
            t1_col INTEGER NOT NULL DEFAULT 0,
            t2_joueurs TEXT NOT NULL,
            t2_att INTEGER NOT NULL DEFAULT 0,
            t2_def INTEGER NOT NULL DEFAULT 0,
            t2_gk INTEGER NOT NULL DEFAULT 0,
            t2_col INTEGER NOT NULL DEFAULT 0,
            team1_json TEXT NOT NULL,
            team2_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cartes_config (
            carte TEXT PRIMARY KEY,
            taille_pct REAL NOT NULL DEFAULT 82.0,
            pos_x_pct REAL NOT NULL DEFAULT 50.0,
            pos_y_pct REAL NOT NULL DEFAULT 35.0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS generation_config (
            generation TEXT PRIMARY KEY,
            taille_pct REAL NOT NULL DEFAULT 82.0,
            pos_x_pct REAL NOT NULL DEFAULT 50.0,
            pos_y_pct REAL NOT NULL DEFAULT 35.0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS etats_blessures (
            libelle TEXT PRIMARY KEY,
            delta_att INTEGER NOT NULL DEFAULT 0,
            delta_def INTEGER NOT NULL DEFAULT 0,
            delta_gk INTEGER NOT NULL DEFAULT 0,
            delta_col INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    cnt_states = conn.execute("SELECT COUNT(*) FROM etats_blessures").fetchone()[0]
    if cnt_states == 0:
        for st_item in DEFAULT_INJURIES_STATES:
            conn.execute(
                """
                INSERT OR IGNORE INTO etats_blessures (libelle, delta_att, delta_def, delta_gk, delta_col)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    st_item["libelle"],
                    st_item["delta_att"],
                    st_item["delta_def"],
                    st_item["delta_gk"],
                    st_item["delta_col"],
                ),
            )

    conn.commit()
    return conn


def import_generations_config_excel(force_overwrite: bool = False) -> dict:
    info = {
        "exists": os.path.exists(CARDS_CFG_EXCEL),
        "path": os.path.abspath(CARDS_CFG_EXCEL),
        "imported": 0,
        "columns": [],
        "error": None,
    }
    if not info["exists"]:
        info["error"] = f"Fichier `{CARDS_CFG_EXCEL}` introuvable dans `{os.getcwd()}`."
        return info

    conn = get_connection()
    cnt_g = conn.execute("SELECT COUNT(*) FROM generation_config").fetchone()[0]
    if cnt_g > 0 and not force_overwrite:
        conn.close()
        return info

    try:
        excel_data = pd.read_excel(CARDS_CFG_EXCEL, sheet_name=None)
        if isinstance(excel_data, dict):
            df_g = None
            for _, sheet_df in excel_data.items():
                if sheet_df is not None and not sheet_df.empty:
                    df_g = sheet_df
                    break
            if df_g is None:
                df_g = pd.DataFrame()
        else:
            df_g = excel_data

        info["columns"] = [str(c) for c in df_g.columns]

        col_gen = _pick_col(
            df_g,
            ["Génération", "Generation", "génération", "generation", "Série", "Serie", "Carte"],
        )
        col_taille = _pick_col(
            df_g,
            ["Taille (%)", "Taille", "taille_pct", "Size (%)", "Size"],
        )
        col_x = _pick_col(
            df_g,
            ["Pos_X (%)", "Pos_X", "Pos X (%)", "Pos X", "pos_x_pct", "X (%)", "X"],
        )
        col_y = _pick_col(
            df_g,
            ["Pos_Y (%)", "Pos_Y", "Pos Y (%)", "Pos Y", "pos_y_pct", "Y (%)", "Y"],
        )

        if not col_gen and not df_g.empty:
            col_gen = df_g.columns[0]

        if not col_gen:
            info["error"] = "Impossible d'identifier la colonne Génération."
            conn.close()
            return info

        if force_overwrite:
            conn.execute("DELETE FROM generation_config")

        imported_count = 0
        for _, r in df_g.iterrows():
            raw_gen = r.get(col_gen)
            if raw_gen is None or pd.isna(raw_gen):
                continue
            gen_name = str(raw_gen).strip().lower()
            if not gen_name or gen_name == "nan":
                continue

            taille = _safe_float(r.get(col_taille), DEFAULT_PHOTO_SIZE_PCT) if col_taille else DEFAULT_PHOTO_SIZE_PCT
            pos_x = _safe_float(r.get(col_x), DEFAULT_PHOTO_X_PCT) if col_x else DEFAULT_PHOTO_X_PCT
            pos_y = _safe_float(r.get(col_y), DEFAULT_PHOTO_Y_PCT) if col_y else DEFAULT_PHOTO_Y_PCT

            conn.execute(
                """
                INSERT OR REPLACE INTO generation_config (generation, taille_pct, pos_x_pct, pos_y_pct)
                VALUES (?, ?, ?, ?)
                """,
                (gen_name, taille, pos_x, pos_y),
            )
            imported_count += 1

        conn.commit()
        info["imported"] = imported_count
    except Exception as e:
        info["error"] = str(e)

    conn.close()
    if info["imported"] > 0:
        push_db_to_github(f"Import {info['imported']} générations depuis Excel [via Soccer FFL]")
    return info


def _import_excel_if_empty(conn: sqlite3.Connection) -> bool:
    imported_any = False

    cnt_j = conn.execute("SELECT COUNT(*) FROM joueurs").fetchone()[0]
    if cnt_j == 0 and os.path.exists(DATA_EXCEL):
        try:
            df_j = pd.read_excel(DATA_EXCEL)
            for _, r in df_j.iterrows():
                nom = str(r.get("Nom du Joueur", "")).strip()
                if not nom:
                    continue
                conn.execute(
                    """
                    INSERT OR REPLACE INTO joueurs
                    (nom_joueur, attaque, defense, gardien, collectif, surnoms, photo)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        nom,
                        text_to_score(r.get("Attaque", 5)),
                        text_to_score(r.get("Défense", 5)),
                        text_to_score(r.get("Gardien", 1)),
                        text_to_score(r.get("Collectif", 5)),
                        "" if pd.isna(r.get("Surnoms")) else str(r.get("Surnoms")),
                        "" if pd.isna(r.get("Photo")) else str(r.get("Photo")),
                    ),
                )
            imported_any = True
        except Exception:
            pass

    cnt_jk = conn.execute("SELECT COUNT(*) FROM jokers").fetchone()[0]
    if cnt_jk == 0 and os.path.exists(JOKERS_EXCEL):
        try:
            df_jk = pd.read_excel(JOKERS_EXCEL)
            for _, r in df_jk.iterrows():
                nom_jk = str(r.get("Nom Joker", "")).strip()
                if not nom_jk:
                    continue
                conn.execute(
                    """
                    INSERT INTO jokers
                    (nom_joker, joueur_rattache, note_globale, attaque, defense, gardien, collectif, photo)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        nom_jk,
                        "Aucun" if pd.isna(r.get("Joueur Rattaché")) else str(r.get("Joueur Rattaché")),
                        text_to_score(r.get("Note Globale", 5)),
                        text_to_score(r.get("Attaque", 5)),
                        text_to_score(r.get("Défense", 5)),
                        text_to_score(r.get("Gardien", 1)),
                        text_to_score(r.get("Collectif", 5)),
                        "" if pd.isna(r.get("Photo")) else str(r.get("Photo")),
                    ),
                )
            imported_any = True
        except Exception:
            pass

    cnt_h = conn.execute("SELECT COUNT(*) FROM historique").fetchone()[0]
    if cnt_h == 0 and os.path.exists(HISTORY_EXCEL):
        try:
            df_h = pd.read_excel(HISTORY_EXCEL)
            for _, r in df_h.iterrows():
                mid = str(r.get("ID Match", "")).strip()
                if not mid:
                    continue
                conn.execute(
                    """
                    INSERT OR REPLACE INTO historique
                    (id_match, date_match, t1_joueurs, t1_att, t1_def, t1_gk, t1_col,
                     t2_joueurs, t2_att, t2_def, t2_gk, t2_col, team1_json, team2_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mid,
                        str(r.get("Date", "")),
                        str(r.get("T1_Joueurs", "")),
                        int(r.get("T1_Att", 0) or 0),
                        int(r.get("T1_Def", 0) or 0),
                        int(r.get("T1_Gk", 0) or 0),
                        int(r.get("T1_Col", 0) or 0),
                        str(r.get("T2_Joueurs", "")),
                        int(r.get("T2_Att", 0) or 0),
                        int(r.get("T2_Def", 0) or 0),
                        int(r.get("T2_Gk", 0) or 0),
                        int(r.get("T2_Col", 0) or 0),
                        str(r.get("Team1_JSON", "[]")),
                        str(r.get("Team2_JSON", "[]")),
                    ),
                )
            imported_any = True
        except Exception:
            pass

    if imported_any:
        conn.commit()

    if import_generations_config_excel(force_overwrite=False)["imported"] > 0:
        imported_any = True

    return imported_any


def init_database():
    existed_before = os.path.exists(DB_FILE)
    conn = get_connection()
    imported = _import_excel_if_empty(conn)
    conn.close()
    if imported and not existed_before:
        push_db_to_github("Initialisation soccer_ffl.db depuis Excel [via Soccer FFL]")
    elif imported:
        push_db_to_github("Migration automatique Excel -> soccer_ffl.db [via Soccer FFL]")


def load_players_df() -> pd.DataFrame:
    conn = get_connection()
    rows = conn.execute(
        "SELECT nom_joueur, attaque, defense, gardien, collectif, surnoms, photo FROM joueurs ORDER BY nom_joueur"
    ).fetchall()
    conn.close()

    if rows:
        return pd.DataFrame(
            rows,
            columns=["Nom du Joueur", "Attaque", "Défense", "Gardien", "Collectif", "Surnoms", "Photo"],
        )

    return pd.DataFrame({
        "Nom du Joueur": ["Antho", "Cyril V", "Apou", "Benoit", "Nico P", "Mouyss", "Cédric", "Nico M", "David", "Cyril L"],
        "Attaque": [9, 5, 7, 9, 5, 7, 3, 7, 5, 3],
        "Défense": [5, 9, 5, 3, 9, 3, 9, 5, 7, 7],
        "Gardien": [1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
        "Collectif": [7, 9, 7, 5, 7, 5, 7, 5, 5, 5],
        "Surnoms": ["", "Cyril", "", "beny", "nicop, nico", "mouys", "", "nicom, nico", "Dav, dimeh", "Cyril"],
        "Photo": ["", "", "", "", "", "", "", "", "", ""],
    })


def save_players_df(df: pd.DataFrame):
    conn = get_connection()
    conn.execute("DELETE FROM joueurs")
    for _, r in df.iterrows():
        nom = str(r.get("Nom du Joueur", "")).strip()
        if not nom:
            continue
        conn.execute(
            """
            INSERT INTO joueurs (nom_joueur, attaque, defense, gardien, collectif, surnoms, photo)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                nom,
                text_to_score(r.get("Attaque", 5)),
                text_to_score(r.get("Défense", 5)),
                text_to_score(r.get("Gardien", 1)),
                text_to_score(r.get("Collectif", 5)),
                "" if pd.isna(r.get("Surnoms")) else str(r.get("Surnoms")),
                "" if pd.isna(r.get("Photo")) else str(r.get("Photo")),
            ),
        )
    conn.commit()
    conn.close()
    push_db_to_github("Mise à jour table joueurs [via Soccer FFL]")


def load_jokers_df() -> pd.DataFrame:
    conn = get_connection()
    rows = conn.execute(
        "SELECT nom_joker, joueur_rattache, note_globale, attaque, defense, gardien, collectif, photo FROM jokers ORDER BY id"
    ).fetchall()
    conn.close()
    return pd.DataFrame(
        rows,
        columns=["Nom Joker", "Joueur Rattaché", "Note Globale", "Attaque", "Défense", "Gardien", "Collectif", "Photo"],
    )


def save_jokers_df(df: pd.DataFrame):
    conn = get_connection()
    conn.execute("DELETE FROM jokers")
    for _, r in df.iterrows():
        nom_jk = str(r.get("Nom Joker", "")).strip()
        if not nom_jk:
            continue
        conn.execute(
            """
            INSERT INTO jokers
            (nom_joker, joueur_rattache, note_globale, attaque, defense, gardien, collectif, photo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                nom_jk,
                "Aucun" if pd.isna(r.get("Joueur Rattaché")) else str(r.get("Joueur Rattaché")),
                text_to_score(r.get("Note Globale", 5)),
                text_to_score(r.get("Attaque", 5)),
                text_to_score(r.get("Défense", 5)),
                text_to_score(r.get("Gardien", 1)),
                text_to_score(r.get("Collectif", 5)),
                "" if pd.isna(r.get("Photo")) else str(r.get("Photo")),
            ),
        )
    conn.commit()
    conn.close()
    push_db_to_github("Mise à jour table jokers [via Soccer FFL]")


def load_history_df() -> pd.DataFrame:
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT id_match, date_match, t1_joueurs, t1_att, t1_def, t1_gk, t1_col,
               t2_joueurs, t2_att, t2_def, t2_gk, t2_col, team1_json, team2_json
        FROM historique
        ORDER BY date_match DESC
        LIMIT 100
        """
    ).fetchall()
    conn.close()
    return pd.DataFrame(
        rows,
        columns=[
            "ID Match", "Date",
            "T1_Joueurs", "T1_Att", "T1_Def", "T1_Gk", "T1_Col",
            "T2_Joueurs", "T2_Att", "T2_Def", "T2_Gk", "T2_Col",
            "Team1_JSON", "Team2_JSON",
        ],
    )


def insert_history_match(
    match_id: str,
    now_str: str,
    t1_names: str,
    t1_stats: tuple,
    t2_names: str,
    t2_stats: tuple,
    team1_json: str,
    team2_json: str,
):
    conn = get_connection()
    conn.execute(
        """
        INSERT OR REPLACE INTO historique
        (id_match, date_match, t1_joueurs, t1_att, t1_def, t1_gk, t1_col,
         t2_joueurs, t2_att, t2_def, t2_gk, t2_col, team1_json, team2_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            match_id,
            now_str,
            t1_names,
            t1_stats[0], t1_stats[1], t1_stats[2], t1_stats[3],
            t2_names,
            t2_stats[0], t2_stats[1], t2_stats[2], t2_stats[3],
            team1_json,
            team2_json,
        ),
    )
    conn.execute(
        """
        DELETE FROM historique
        WHERE id_match NOT IN (
            SELECT id_match FROM historique ORDER BY date_match DESC LIMIT 100
        )
        """
    )
    conn.commit()
    conn.close()
    push_db_to_github(f"Ajout composition {now_str} à l'historique [via Soccer FFL]")


def load_cards_config_df() -> pd.DataFrame:
    conn = get_connection()
    rows = conn.execute(
        "SELECT carte, taille_pct, pos_x_pct, pos_y_pct FROM cartes_config ORDER BY carte"
    ).fetchall()
    conn.close()
    return pd.DataFrame(rows, columns=["Carte", "Taille (%)", "Pos_X (%)", "Pos_Y (%)"])


def save_cards_config_df(df: pd.DataFrame):
    conn = get_connection()
    conn.execute("DELETE FROM cartes_config")
    for _, r in df.iterrows():
        carte = os.path.basename(str(r.get("Carte", "")).strip())
        if not carte:
            continue
        conn.execute(
            """
            INSERT INTO cartes_config (carte, taille_pct, pos_x_pct, pos_y_pct)
            VALUES (?, ?, ?, ?)
            """,
            (
                carte,
                _safe_float(r.get("Taille (%)"), DEFAULT_PHOTO_SIZE_PCT),
                _safe_float(r.get("Pos_X (%)"), DEFAULT_PHOTO_X_PCT),
                _safe_float(r.get("Pos_Y (%)"), DEFAULT_PHOTO_Y_PCT),
            ),
        )
    conn.commit()
    conn.close()
    push_db_to_github("Mise à jour calibrage cartes individuelles [via Soccer FFL]")


def load_generations_config_df() -> pd.DataFrame:
    conn = get_connection()
    rows = conn.execute(
        "SELECT generation, taille_pct, pos_x_pct, pos_y_pct FROM generation_config ORDER BY generation"
    ).fetchall()
    conn.close()
    return pd.DataFrame(rows, columns=["Génération", "Taille (%)", "Pos_X (%)", "Pos_Y (%)"])


def save_generations_config_df(df: pd.DataFrame):
    conn = get_connection()
    conn.execute("DELETE FROM generation_config")
    for _, r in df.iterrows():
        gen = str(r.get("Génération", "")).strip().lower()
        if not gen:
            continue
        conn.execute(
            """
            INSERT INTO generation_config (generation, taille_pct, pos_x_pct, pos_y_pct)
            VALUES (?, ?, ?, ?)
            """,
            (
                gen,
                _safe_float(r.get("Taille (%)"), DEFAULT_PHOTO_SIZE_PCT),
                _safe_float(r.get("Pos_X (%)"), DEFAULT_PHOTO_X_PCT),
                _safe_float(r.get("Pos_Y (%)"), DEFAULT_PHOTO_Y_PCT),
            ),
        )
    conn.commit()
    conn.close()
    push_db_to_github("Mise à jour calibrage par génération [via Soccer FFL]")


def load_injuries_states_df() -> pd.DataFrame:
    conn = get_connection()
    rows = conn.execute(
        "SELECT libelle, delta_att, delta_def, delta_gk, delta_col FROM etats_blessures ORDER BY libelle"
    ).fetchall()
    conn.close()
    return pd.DataFrame(
        rows,
        columns=["État / Blessure", "Modif Attaque", "Modif Défense", "Modif Gardien", "Modif Collectif"],
    )


def save_injuries_states_df(df: pd.DataFrame):
    conn = get_connection()
    conn.execute("DELETE FROM etats_blessures")
    for _, r in df.iterrows():
        lib = str(r.get("État / Blessure", "")).strip()
        if not lib:
            continue
        conn.execute(
            """
            INSERT INTO etats_blessures (libelle, delta_att, delta_def, delta_gk, delta_col)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                lib,
                _safe_int(r.get("Modif Attaque"), 0),
                _safe_int(r.get("Modif Défense"), 0),
                _safe_int(r.get("Modif Gardien"), 0),
                _safe_int(r.get("Modif Collectif"), 0),
            ),
        )
    conn.commit()
    conn.close()
    push_db_to_github("Mise à jour états et blessures [via Soccer FFL]")
