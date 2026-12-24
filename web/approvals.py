"""Owner review of shared member accounts."""

import os
from hashlib import sha256
from html import escape
from urllib.parse import urlsplit

import httpx


class MailUnavailable(Exception):
    pass


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def send_approval(name: str, login_id: str, token: str) -> None:
    origin = os.getenv("KAGOPITA_PUBLIC_URL", "").strip().rstrip("/")
    recipient = os.getenv("KAGOPITA_APPROVAL_EMAIL", "").strip()
    sender = os.getenv("KAGOPITA_EMAIL_FROM", "").strip()
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    # Never build a privileged link from client-supplied Host headers.
    if not all((recipient, sender, api_key)) or not origin.startswith("https://"):
        raise MailUnavailable
    url = urlsplit(origin)
    if not url.hostname or url.username or url.path or url.query or url.fragment:
        raise MailUnavailable

    link = f"{origin}/#approve={token}"
    try:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "from": sender, "to": [recipient],
                "subject": f"カゴピタ 会員登録の承認依頼 ({login_id})",
                "html": (
                    f"<p>ログインID：<strong>{login_id}</strong><br>申請者：{escape(name)}</p>"
                    f'<p><a href="{escape(link)}">登録申請を確認する</a></p>'
                    "<p>リンクは24時間有効です。心当たりがない場合は破棄してください。</p>"
                ),
            },
            timeout=8,
        )
        response.raise_for_status()
        if not response.json().get("id"):
            raise MailUnavailable
    except (httpx.HTTPError, ValueError, AttributeError):
        raise MailUnavailable from None
