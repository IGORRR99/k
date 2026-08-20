#!/usr/bin/env python3
"""
twitch_downloader.py

Script que roda 24h por dia monitorando um streamer da Twitch:
  - Quando o streamer entra ao vivo, grava a live automaticamente (via streamlink).
  - A cada X minutos, verifica se há clips novos e baixa os que ainda não foram baixados (via yt-dlp).

Requisitos:
  pip install requests
  streamlink   (para gravar lives)      -> pip install streamlink
  yt-dlp       (para baixar clips)      -> pip install yt-dlp

Você precisa criar um app na Twitch para obter CLIENT_ID e CLIENT_SECRET:
  https://dev.twitch.tv/console/apps

Configure as variáveis abaixo ou use variáveis de ambiente:
  TWITCH_CLIENT_ID
  TWITCH_CLIENT_SECRET
  TWITCH_STREAMER   (login do canal, ex: "gaules")

Uso:
  python3 twitch_downloader.py
"""

import os
import sys
import json
import time
import shutil
import logging
import subprocess
from datetime import datetime, timezone

import requests

# ============================== CONFIGURAÇÕES ==============================

CLIENT_ID = os.environ.get("TWITCH_CLIENT_ID", "SEU_CLIENT_ID_AQUI")
CLIENT_SECRET = os.environ.get("TWITCH_CLIENT_SECRET", "SEU_CLIENT_SECRET_AQUI")
STREAMER_LOGIN = os.environ.get("TWITCH_STREAMER", "nome_do_streamer")

# Pastas de saída
BASE_DIR = os.path.abspath(os.environ.get("TWITCH_DL_DIR", "./twitch_downloads"))
LIVES_DIR = os.path.join(BASE_DIR, "lives")
CLIPS_DIR = os.path.join(BASE_DIR, "clips")
STATE_FILE = os.path.join(BASE_DIR, "clips_baixados.json")
LOG_FILE = os.path.join(BASE_DIR, "twitch_downloader.log")

# Intervalos (em segundos)
CHECK_LIVE_INTERVAL = 60          # checa se está ao vivo a cada 60s (quando offline)
CHECK_CLIPS_INTERVAL = 15 * 60    # checa clips novos a cada 15 minutos
RETRY_ON_ERROR_WAIT = 30          # espera após erro inesperado

# Qualidade da gravação da live (streamlink)
STREAM_QUALITY = "best"

# =============================================================================

os.makedirs(LIVES_DIR, exist_ok=True)
os.makedirs(CLIPS_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("twitch_downloader")


def checar_dependencias():
    for exe in ("streamlink", "yt-dlp"):
        if shutil.which(exe) is None:
            log.error(
                "Dependência '%s' não encontrada no PATH. Instale com: pip install %s",
                exe, exe,
            )
            sys.exit(1)
    if CLIENT_ID == "SEU_CLIENT_ID_AQUI" or CLIENT_SECRET == "SEU_CLIENT_SECRET_AQUI":
        log.error(
            "Configure TWITCH_CLIENT_ID e TWITCH_CLIENT_SECRET "
            "(variáveis de ambiente ou direto no script)."
        )
        sys.exit(1)


# ============================== TWITCH API ==============================

class TwitchAPI:
    TOKEN_URL = "https://id.twitch.tv/oauth2/token"
    HELIX_URL = "https://api.twitch.tv/helix"

    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token = None
        self.token_expira_em = 0
        self._renovar_token()

    def _renovar_token(self):
        resp = requests.post(
            self.TOKEN_URL,
            params={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
            },
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        self.token = data["access_token"]
        self.token_expira_em = time.time() + data.get("expires_in", 3600) - 60
        log.info("Token de acesso da Twitch renovado.")

    def _headers(self):
        if time.time() >= self.token_expira_em:
            self._renovar_token()
        return {
            "Client-ID": self.client_id,
            "Authorization": f"Bearer {self.token}",
        }

    def get_user_id(self, login: str) -> str:
        resp = requests.get(
            f"{self.HELIX_URL}/users",
            headers=self._headers(),
            params={"login": login},
            timeout=15,
        )
        resp.raise_for_status()
        dados = resp.json().get("data", [])
        if not dados:
            raise ValueError(f"Streamer '{login}' não encontrado na Twitch.")
        return dados[0]["id"]

    def stream_esta_ao_vivo(self, login: str) -> bool:
        resp = requests.get(
            f"{self.HELIX_URL}/streams",
            headers=self._headers(),
            params={"user_login": login},
            timeout=15,
        )
        resp.raise_for_status()
        return len(resp.json().get("data", [])) > 0

    def listar_clips_recentes(self, broadcaster_id: str, dias: int = 2):
        """Retorna clips criados nos últimos `dias` dias."""
        from datetime import timedelta

        started_at = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
        resp = requests.get(
            f"{self.HELIX_URL}/clips",
            headers=self._headers(),
            params={
                "broadcaster_id": broadcaster_id,
                "started_at": started_at,
                "first": 100,
            },
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json().get("data", [])


# ============================== ESTADO (clips já baixados) ==============================

def carregar_estado() -> set:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            try:
                return set(json.load(f))
            except json.JSONDecodeError:
                return set()
    return set()


def salvar_estado(ids: set):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(ids), f, ensure_ascii=False, indent=2)


# ============================== AÇÕES ==============================

def gravar_live(login: str):
    """Bloqueia até a live terminar, gravando com streamlink."""
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    saida = os.path.join(LIVES_DIR, f"{login}_{timestamp}.mp4")
    log.info("Streamer '%s' está AO VIVO. Iniciando gravação em: %s", login, saida)

    cmd = [
        "streamlink",
        "--twitch-disable-ads",
        f"https://twitch.tv/{login}",
        STREAM_QUALITY,
        "-o", saida,
    ]
    try:
        subprocess.run(cmd, check=False)
    except Exception as e:
        log.error("Erro ao gravar live: %s", e)
    log.info("Gravação encerrada (live terminou ou streamlink parou): %s", saida)


def baixar_clip(clip_url: str, slug: str):
    destino = os.path.join(CLIPS_DIR, f"{slug}.%(ext)s")
    cmd = ["yt-dlp", "-o", destino, clip_url]
    log.info("Baixando clip: %s", clip_url)
    try:
        subprocess.run(cmd, check=False)
    except Exception as e:
        log.error("Erro ao baixar clip %s: %s", clip_url, e)


def checar_e_baixar_clips_novos(api: TwitchAPI, broadcaster_id: str, ja_baixados: set):
    clips = api.listar_clips_recentes(broadcaster_id)
    novos = [c for c in clips if c["id"] not in ja_baixados]
    if not novos:
        log.info("Nenhum clip novo encontrado.")
        return
    log.info("Encontrados %d clip(s) novo(s).", len(novos))
    for clip in novos:
        baixar_clip(clip["url"], clip["id"])
        ja_baixados.add(clip["id"])
    salvar_estado(ja_baixados)


# ============================== LOOP PRINCIPAL ==============================

def main():
    checar_dependencias()
    log.info("Iniciando monitoramento do canal '%s'.", STREAMER_LOGIN)

    api = TwitchAPI(CLIENT_ID, CLIENT_SECRET)
    broadcaster_id = api.get_user_id(STREAMER_LOGIN)
    ja_baixados = carregar_estado()

    ultima_checagem_clips = 0

    while True:
        try:
            # 1) Checa clips novos periodicamente (independente de estar ao vivo)
            agora = time.time()
            if agora - ultima_checagem_clips >= CHECK_CLIPS_INTERVAL:
                checar_e_baixar_clips_novos(api, broadcaster_id, ja_baixados)
                ultima_checagem_clips = agora

            # 2) Checa se está ao vivo
            if api.stream_esta_ao_vivo(STREAMER_LOGIN):
                gravar_live(STREAMER_LOGIN)  # bloqueia até a live acabar
                # Após a live acabar, geralmente surgem clips novos: força checagem
                checar_e_baixar_clips_novos(api, broadcaster_id, ja_baixados)
                ultima_checagem_clips = time.time()
            else:
                log.info("Streamer offline. Próxima checagem em %ds.", CHECK_LIVE_INTERVAL)
                time.sleep(CHECK_LIVE_INTERVAL)

        except requests.exceptions.RequestException as e:
            log.warning("Erro de rede/API: %s. Tentando novamente em %ds.", e, RETRY_ON_ERROR_WAIT)
            time.sleep(RETRY_ON_ERROR_WAIT)
        except KeyboardInterrupt:
            log.info("Encerrado manualmente pelo usuário.")
            break
        except Exception as e:
            log.exception("Erro inesperado: %s. Continuando em %ds.", e, RETRY_ON_ERROR_WAIT)
            time.sleep(RETRY_ON_ERROR_WAIT)


if __name__ == "__main__":
    main()
