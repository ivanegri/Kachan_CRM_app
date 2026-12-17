from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx

from app.core.config import Settings


@dataclass
class MetaSendResult:
    success: bool
    meta_message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    dry_run: bool = False


class MetaCloudClient:
    """Cliente assíncrono para WhatsApp Cloud API (Graph API v21.0+)."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            base_url=f"https://graph.facebook.com/{settings.meta_api_version}",
            timeout=httpx.Timeout(15.0, connect=5.0),
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.meta_access_token}",
            "Content-Type": "application/json",
        }

    def _dry_run_templates(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "dryrun_hello_world",
                "name": "hello_world",
                "language": "en_US",
                "category": "UTILITY",
                "status": "APPROVED",
                "components": [
                    {"type": "HEADER", "format": "TEXT", "text": "Welcome and congratulations!!"},
                    {
                        "type": "BODY",
                        "text": "This message demonstrates your ability to send a WhatsApp message notification from the Cloud API, hosted by Meta.",
                    },
                    {"type": "FOOTER", "text": "WhatsApp Business Platform sample message"},
                ],
            },
            {
                "id": "dryrun_atualizacao_demanda",
                "name": "atualizacao_demanda_gabinete",
                "language": "pt_BR",
                "category": "UTILITY",
                "status": "APPROVED",
                "components": [
                    {"type": "HEADER", "format": "TEXT", "text": "Gabinete em Jundiaí"},
                    {
                        "type": "BODY",
                        "text": "Olá! Passando para informar uma atualização sobre o atendimento da sua solicitação no bairro. Caso não deseje mais receber nossos avisos, toque no botão abaixo.",
                    },
                    {"type": "FOOTER", "text": "Mandato Participativo • Jundiaí/SP"},
                    {
                        "type": "BUTTONS",
                        "buttons": [
                            {"type": "QUICK_REPLY", "text": "Sair", "payload": "OPT_OUT"},
                        ],
                    },
                ],
            },
            {
                "id": "dryrun_convite_audiencia",
                "name": "convite_audiencia_publica",
                "language": "pt_BR",
                "category": "MARKETING",
                "status": "APPROVED",
                "components": [
                    {"type": "HEADER", "format": "TEXT", "text": "Convite: Audiência Pública"},
                    {
                        "type": "BODY",
                        "text": "Convidamos você para participar da nossa reunião comunitária nesta semana em Jundiaí. Sua presença fortalece as melhorias da região!",
                    },
                    {"type": "FOOTER", "text": "Envie SAIR para descadastrar"},
                    {
                        "type": "BUTTONS",
                        "buttons": [
                            {"type": "QUICK_REPLY", "text": "Confirmar presença"},
                            {"type": "QUICK_REPLY", "text": "Sair", "payload": "OPT_OUT"},
                        ],
                    },
                ],
            },
        ]

    async def sync_templates(self) -> tuple[list[dict[str, Any]], bool]:
        """
        Busca todos os templates da WABA na Meta.
        Retorna (templates, is_dry_run_fallback).
        """
        has_creds = bool(self.settings.meta_waba_id and self.settings.meta_access_token)
        if not has_creds:
            if self.settings.dry_run_mode:
                return self._dry_run_templates(), True
            raise RuntimeError(
                "META_WABA_ID e META_ACCESS_TOKEN são obrigatórios quando DRY_RUN_MODE=false."
            )

        templates: list[dict[str, Any]] = []
        next_url: str | None = (
            f"/{self.settings.meta_waba_id}/message_templates?limit=100"
        )

        while next_url:
            resp = await self._client.get(next_url, headers=self._auth_headers())
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Erro Meta Graph API ({resp.status_code}): {resp.text}"
                )
            payload = resp.json()
            templates.extend(payload.get("data", []))
            next_url = (payload.get("paging") or {}).get("next")

        return templates, False

    async def send_template_message(
        self,
        phone_e164: str,
        template_name: str,
        language: str = "pt_BR",
        components: list[dict[str, Any]] | None = None,
    ) -> MetaSendResult:
        if self.settings.dry_run_mode:
            return MetaSendResult(
                success=True,
                meta_message_id=f"wamid.DRYRUN.{uuid4().hex}",
                dry_run=True,
            )

        if not self.settings.meta_phone_number_id or not self.settings.meta_access_token:
            return MetaSendResult(
                success=False,
                error_code="CONFIG_MISSING",
                error_message="META_PHONE_NUMBER_ID ou META_ACCESS_TOKEN não configurados.",
            )

        body: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "to": phone_e164,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language},
            },
        }
        if components:
            body["template"]["components"] = components

        try:
            resp = await self._client.post(
                f"/{self.settings.meta_phone_number_id}/messages",
                headers=self._auth_headers(),
                json=body,
            )
            data = resp.json()
        except Exception as exc:
            return MetaSendResult(
                success=False,
                error_code="HTTP_ERROR",
                error_message=str(exc),
            )

        if resp.status_code >= 400 or "error" in data:
            err = data.get("error") or {}
            return MetaSendResult(
                success=False,
                error_code=str(err.get("code") or resp.status_code),
                error_message=err.get("message") or resp.text,
            )

        messages = data.get("messages") or []
        wamid = messages[0].get("id") if messages else None
        return MetaSendResult(success=True, meta_message_id=wamid)

    async def send_text_message(self, phone_e164: str, text: str) -> MetaSendResult:
        if self.settings.dry_run_mode:
            return MetaSendResult(
                success=True,
                meta_message_id=f"wamid.DRYRUN.AUTO.{uuid4().hex}",
                dry_run=True,
            )

        if not self.settings.meta_phone_number_id or not self.settings.meta_access_token:
            return MetaSendResult(
                success=False,
                error_code="CONFIG_MISSING",
                error_message="META_PHONE_NUMBER_ID ou META_ACCESS_TOKEN não configurados.",
            )

        body = {
            "messaging_product": "whatsapp",
            "to": phone_e164,
            "type": "text",
            "text": {"preview_url": False, "body": text},
        }
        try:
            resp = await self._client.post(
                f"/{self.settings.meta_phone_number_id}/messages",
                headers=self._auth_headers(),
                json=body,
            )
            data = resp.json()
        except Exception as exc:
            return MetaSendResult(
                success=False,
                error_code="HTTP_ERROR",
                error_message=str(exc),
            )

        if resp.status_code >= 400 or "error" in data:
            err = data.get("error") or {}
            return MetaSendResult(
                success=False,
                error_code=str(err.get("code") or resp.status_code),
                error_message=err.get("message") or resp.text,
            )

        messages = data.get("messages") or []
        wamid = messages[0].get("id") if messages else None
        return MetaSendResult(success=True, meta_message_id=wamid)
