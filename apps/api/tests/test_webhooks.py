import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services.webhook_processor import (
    STATUS_RANK,
    extract_webhook_events,
    verify_meta_signature,
)


def test_signature_verification():
    secret = "super-secret"
    body = b'{"hello":"world"}'
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_meta_signature(body, sig, secret) is True
    assert verify_meta_signature(body, "sha256=deadbeef", secret) is False
    assert verify_meta_signature(body, None, secret) is False


def test_extract_webhook_events_opt_out_and_statuses():
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "statuses": [
                                {"id": "wamid.1", "status": "read", "timestamp": "1730000000"},
                                {"id": "wamid.1", "status": "delivered", "timestamp": "1729999990"},
                            ],
                            "messages": [
                                {
                                    "from": "5511999991111",
                                    "type": "button",
                                    "timestamp": "1730000010",
                                    "button": {"text": "Sair", "payload": "OPT_OUT"},
                                },
                                {
                                    "from": "5511999992222",
                                    "type": "text",
                                    "timestamp": "1730000015",
                                    "text": {"body": "  parar "},
                                },
                            ],
                        }
                    }
                ]
            }
        ]
    }
    statuses, inbound = extract_webhook_events(payload)
    assert len(statuses) == 2
    assert STATUS_RANK["read"] > STATUS_RANK["delivered"]
    assert len(inbound) == 2
    assert inbound[0]["is_opt_out"] is True
    assert inbound[0]["interaction_type"] == "opt_out_button"
    assert inbound[1]["is_opt_out"] is True
    assert inbound[1]["interaction_type"] == "opt_out_keyword"


def test_webhook_challenge_and_invalid_signature_http():
    cfg = get_settings()
    with TestClient(app) as client:
        ok_resp = client.get(
            "/webhooks/meta",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": cfg.meta_webhook_verify_token,
                "hub.challenge": "998877",
            },
        )
        assert ok_resp.status_code == 200
        assert ok_resp.text == "998877"

        bad_resp = client.post(
            "/webhooks/meta",
            content=json.dumps({"entry": []}),
            headers={"X-Hub-Signature-256": "sha256=invalido"},
        )
        assert bad_resp.status_code == 403
