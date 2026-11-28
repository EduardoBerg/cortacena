"""Envio para o YouTube (Data API v3). Requer client_secret.json (OAuth Desktop) na pasta do projeto.

O login é feito por você no navegador na primeira vez; o token fica em token.json (não compartilhe).
Por padrão os vídeos são enviados como PRIVADOS.
"""
from pathlib import Path

BASE = Path(__file__).parent
SECRET = BASE / "client_secret.json"
TOKEN = BASE / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not SECRET.is_file():
        raise FileNotFoundError("client_secret.json não encontrado na pasta do projeto.")
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES) if TOKEN.is_file() else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            creds = InstalledAppFlow.from_client_secrets_file(str(SECRET), SCOPES).run_local_server(port=0)
        TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def upload(path, title, description="", tags=None, privacy="private", progress=None):
    """Envia o vídeo e retorna a URL. privacy: private | unlisted | public."""
    from googleapiclient.http import MediaFileUpload
    if privacy not in ("private", "unlisted", "public"):
        raise ValueError("Visibilidade inválida.")
    yt = _service()
    body = {"snippet": {"title": title[:100], "description": description[:5000],
                        "tags": tags or [], "categoryId": "23"},  # 23 = Comédia
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(path), chunksize=4 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        st, resp = req.next_chunk()
        if st and progress:
            progress(st.progress())
    return f"https://www.youtube.com/watch?v={resp['id']}"
