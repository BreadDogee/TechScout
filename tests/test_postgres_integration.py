import os
import pytest
from datetime import date, timedelta
from uuid import uuid4
from techscout.services.selection import SelectionService
from techscout.domain.models import Profile


@pytest.mark.integration
@pytest.mark.asyncio
async def test_postgres_import_and_selection():
    url=os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires dedicated PostgreSQL database with Alembic migrations applied')
    import asyncpg
    from techscout.adapters.postgres import PostgresRepository
    pool=await asyncpg.create_pool(url,command_timeout=5)
    try:
        repo=PostgresRepository(pool)
        ident=str(uuid4())
        model,offer,sku=map(str,(uuid4(),uuid4(),uuid4()))
        content = (
            'model_id,offer_id,name,sku,storage_gb,ram_gb,region,price_rub,delivery_rub,os,esim,screen_inches,wired_watts\n'
            f'{model},{offer},Test,{sku},128,8,global,100,10,android,false,6.82,65\n'
            f'{model},{uuid4()},Test,{uuid4()},1024,16,global,200,10,android,false,6.82,65\n'
        )
        await repo.create_import(ident,'catalog',content,'test.csv','test@example.test')
        result=await repo.process_import(ident)
        assert result.accepted_count == 2
        assert await repo.process_import(ident) == result
        profile = Profile.model_validate({"budget_rub": 110, "confirmed": True, "filters": {
            "ios": {"mode": "exclude"},
            "esim": {"mode": "exclude"},
            "screen_extra_large": {"mode": "require"},
            "wired_watts": {"mode": "require", "value": 65},
        }})
        result, _ = await SelectionService(repo).create(profile, str(uuid4()))
        assert result.status == 'found'
        assert any(item.candidate.model_id == model for item in result.items)
        assert all(item.candidate.specs.esim is False for item in result.items)
        candidate = next(item.candidate for item in result.items if item.candidate.model_id == model)
        assert [(option.ram_gb, option.storage_gb) for option in candidate.configurations] == [(8, 128), (16, 1024)]
        assert await repo.selection(result.id) == result
        today = date.today()
        cutoff = today - timedelta(days=7)
        assert await repo.claim_price_check(candidate, today, cutoff)
        assert not await repo.claim_price_check(candidate, today, cutoff)
        checked = candidate.model_copy(update={"price_rub": 150, "price_checked_on": today,
                                              "price_reference": "ozon_listing"})
        assert await repo.save_market_price(checked, ("12345",))
        restarted = PostgresRepository(pool)
        assert (await restarted.price_checks())[offer] == (("12345",), today)
        persisted = next(row for row in await restarted.candidates() if row.offer_id == offer)
        assert (persisted.price_rub, persisted.price_reference, persisted.price_checked_on) == (
            150, "ozon_listing", today,
        )
        assert (await restarted.selection(result.id)) == result
    finally:
        await pool.close()
