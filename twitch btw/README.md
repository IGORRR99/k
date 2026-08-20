# Twitch Live & Clips Downloader

Script Python que roda continuamente (24h/dia) monitorando um canal da Twitch:

- **Lives:** quando o streamer entra ao vivo, a gravação começa automaticamente (via `streamlink`) e só termina quando a live acaba.
- **Clips:** a cada 15 minutos (configurável), o script verifica se há clips novos do canal e baixa os que ainda não foram baixados (via `yt-dlp`), evitando duplicatas.

## 1. Instalação

```bash
pip install -r requirements.txt
```

Isso instala `requests`, `streamlink` e `yt-dlp`. Se preferir, instale-os separadamente com o gerenciador de pacotes do seu sistema.

## 2. Credenciais da Twitch

1. Acesse https://dev.twitch.tv/console/apps e crie um app (tipo "Application").
2. Anote o **Client ID** e gere um **Client Secret**.
3. Configure as variáveis de ambiente (recomendado, evita deixar segredos no código):

```bash
export TWITCH_CLIENT_ID="seu_client_id"
export TWITCH_CLIENT_SECRET="seu_client_secret"
export TWITCH_STREAMER="login_do_canal"   # ex: "gaules" (não o nome de exibição, o login da URL)
```

Alternativamente, edite as constantes no topo do arquivo `twitch_downloader.py`.

## 3. Executar

```bash
python3 twitch_downloader.py
```

Os arquivos vão para:
- `./twitch_downloads/lives/` — gravações das lives (.mp4)
- `./twitch_downloads/clips/` — clips baixados
- `./twitch_downloads/clips_baixados.json` — controle do que já foi baixado (não apagar, evita re-download)
- `./twitch_downloads/twitch_downloader.log` — log de execução

Pode customizar a pasta base com `TWITCH_DL_DIR`.

## 4. Rodar 24h por dia de verdade

O script já roda em loop infinito, mas para sobreviver a reinícios do servidor/queda de energia, rode-o como serviço.

### Opção A — systemd (Linux)

Crie `/etc/systemd/system/twitch-downloader.service`:

```ini
[Unit]
Description=Twitch Live & Clips Downloader
After=network-online.target

[Service]
Type=simple
Environment=TWITCH_CLIENT_ID=seu_client_id
Environment=TWITCH_CLIENT_SECRET=seu_client_secret
Environment=TWITCH_STREAMER=login_do_canal
WorkingDirectory=/caminho/para/o/script
ExecStart=/usr/bin/python3 /caminho/para/o/script/twitch_downloader.py
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
```

Depois:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now twitch-downloader
sudo systemctl status twitch-downloader
journalctl -u twitch-downloader -f   # ver logs em tempo real
```

### Opção B — tmux/screen (mais simples, menos robusto)

```bash
tmux new -s twitch
python3 twitch_downloader.py
# Ctrl+B, D para sair sem matar o processo
```

### Opção C — Docker

Se preferir, empacote em um container com `restart: unless-stopped` no `docker-compose.yml` para reiniciar automaticamente em caso de falha.

## 5. Observações importantes

- **Espaço em disco:** gravações de live em boa qualidade consomem bastante espaço (facilmente vários GB por sessão). Monitore o disco ou adicione uma rotina de limpeza dos arquivos mais antigos.
- **Termos de uso:** baixar e redistribuir conteúdo de terceiros pode violar os Termos de Serviço da Twitch e direitos autorais do streamer. Use isso apenas para conteúdo seu, com permissão explícita do streamer, ou para backup pessoal dentro do que os Termos da Twitch permitem.
- **Rate limits:** a API Helix da Twitch tem limites de requisição; os intervalos padrão (60s para checar live, 15min para clips) são conservadores o suficiente para uso normal.
- **Qualidade da gravação:** ajuste `STREAM_QUALITY` no script (ex: `"720p"`, `"480p"`) se quiser economizar espaço/banda.
