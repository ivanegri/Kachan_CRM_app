import pytest

from app.core.config import Settings
from app.schemas import SegmentFilter
from app.services.campaigns import build_segment_where
from app.services.meta_client import MetaCloudClient


def test_segment_where_always_enforces_active_for_campaigns():
    seg = SegmentFilter(
        bairros=["Centro", "Eloy Chaves"],
        tags=["saude"],
        status="opted_out",  # Mesmo tentando forçar status, campanha deve ignorar não-ativos
    )
    where_sql, params = build_segment_where(seg, force_active_only=True)
    assert "status = 'active'" in where_sql
    assert "opted_out" not in params
    assert ["Centro", "Eloy Chaves"] in params
    assert ["saude"] in params


@pytest.mark.asyncio
async def test_meta_client_dry_run_mode_does_not_call_network():
    cfg = Settings(dry_run_mode=True, meta_access_token="", meta_phone_number_id="")
    client = MetaCloudClient(cfg)
    try:
        res = await client.send_template_message("5511999998888", "hello_world", "en_US")
        assert res.success is True
        assert res.dry_run is True
        assert res.meta_message_id and res.meta_message_id.startswith("wamid.DRYRUN.")

        templates, is_fallback = await client.sync_templates()
        assert is_fallback is True
        assert any(t["name"] == "hello_world" for t in templates)
    finally:
        await client.close()
