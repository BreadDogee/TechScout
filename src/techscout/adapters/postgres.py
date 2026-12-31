import json
from structlog.contextvars import get_contextvars
from uuid import UUID, NAMESPACE_URL, uuid5
from techscout.domain.models import Candidate, ImportReport, ImportRow, Profile, Selection, SelectionItem
from techscout.domain.errors import IdempotencyConflict
from techscout.domain.filters import PhoneSpecs
from techscout.services.imports import parse_rows


def uid(value):
    try:
        return UUID(str(value))
    except ValueError:
        return uuid5(NAMESPACE_URL, "techscout:" + str(value))


CATALOG = '''SELECT m.id::text AS model_id,o.id::text AS offer_id,m.name,md.sku,md.storage_gb,md.ram_gb,md.region,
md.nfc_payment,m.updates_until,o.price_rub,o.delivery_rub,o.in_stock,o.warranty,o.is_demo,m.is_active,o.price_checked_on,
CASE s.code WHEN 'ozon-reference' THEN 'ozon' WHEN 'ozon-listing' THEN 'ozon_listing' WHEN 'market-listing' THEN 'market_listing'
    WHEN 'unverified' THEN 'unverified' END AS price_reference,
m.updates_source_url AS source_url,m.updates_checked_on AS checked_on,
(SELECT value_num::int FROM characteristics WHERE model_id=m.id AND code='camera') AS camera,
(SELECT value_num::int FROM characteristics WHERE model_id=m.id AND code='battery') AS battery,
(SELECT value_num::int FROM characteristics WHERE model_id=m.id AND code='performance') AS performance,
COALESCE(specs.details, '{}'::jsonb) AS specs,
COALESCE(memory.configurations, '[]'::jsonb) AS configurations
FROM phone_models m JOIN modifications md ON md.model_id=m.id JOIN offers o ON o.modification_id=md.id
JOIN stores s ON s.id=o.store_id
LEFT JOIN LATERAL (
    SELECT jsonb_object_agg(code, COALESCE(to_jsonb(value_num), to_jsonb(value_text))) AS details
    FROM characteristics WHERE model_id=m.id AND code=ANY($1::text[])
) specs ON true
LEFT JOIN LATERAL (
    SELECT jsonb_agg(config ORDER BY config.storage_gb, config.ram_gb) AS configurations
    FROM (SELECT DISTINCT storage_gb, ram_gb FROM modifications
          WHERE model_id=m.id AND region=md.region) config
) memory ON true
WHERE lower(trim(md.region)) <> 'kr'
'''


async def consume_quota(pool, operation, source):
    """Update a one-minute window atomically, using the database clock on every replica."""
    return await pool.fetchrow("""
        INSERT INTO request_quotas AS q(operation,subject,started_at,hits)
        VALUES($1,$2,now(),1)
        ON CONFLICT (operation,subject) DO UPDATE SET
          hits=CASE WHEN q.started_at<=now()-interval '1 minute' THEN 1 ELSE q.hits+1 END,
          started_at=CASE WHEN q.started_at<=now()-interval '1 minute' THEN now() ELSE q.started_at END
        RETURNING hits, greatest(1,ceil(extract(epoch FROM started_at + interval '1 minute' - now())))::int
    """, operation, uid(source))


async def _audit(conn, actor_id, action, target):
    await conn.execute("""INSERT INTO audit_events(actor_id,action,target_id,request_id)
        VALUES ($1,$2,$3,$4)""", actor_id, action, uid(target), get_contextvars().get("request_id", "internal"))


class PostgresRepository:
    def __init__(self, pool):
        self.pool = pool

    async def ready(self):
        return await self.pool.fetchval("SELECT to_regclass('public.selections') IS NOT NULL")

    async def candidates(self):
        return [Candidate.model_validate({**dict(row), "specs": json.loads(row["specs"]),
                                          "configurations": json.loads(row["configurations"])})
                for row in await self.pool.fetch(CATALOG, list(PhoneSpecs.model_fields))]

    async def price_checks(self):
        return {str(row["id"]): (tuple(row["price_listing_ids"]), row["price_attempted_on"])
                for row in await self.pool.fetch("""SELECT id, price_listing_ids, price_attempted_on FROM offers
                    WHERE price_attempted_on IS NOT NULL OR cardinality(price_listing_ids) > 0""")}

    async def remember_price_sources(self, sources):
        await self.pool.executemany("""UPDATE offers SET price_listing_ids=$2, price_attempted_on=NULL
            WHERE id=$1 AND cardinality(price_listing_ids)=0""",
            [(uid(offer_id), ids) for offer_id, ids in sources.items()])

    async def backfill_catalog_facts(self, facts):
        async with self.pool.acquire() as conn, conn.transaction():
            await conn.executemany("""INSERT INTO characteristics(id,model_id,code,value_text,source_url,checked_on)
                SELECT $1,id,$3,$4,$5,$6 FROM phone_models WHERE id=$2 ON CONFLICT(model_id,code) DO NOTHING""",
                [(uid(str(uid(model_id)) + code), uid(model_id), code, value, url, checked_on)
                 for model_id, code, value, url, checked_on in facts])

    async def save_verified_policy(self, model_id, name, region, fields, end, today):
        ident = uid(model_id)
        url = fields["support_policy_url"]
        async with self.pool.acquire() as conn, conn.transaction():
            saved = await conn.fetchval("""UPDATE phone_models m SET
                updates_until=COALESCE($4, m.updates_until), updated_at=now()
                WHERE m.id=$1 AND m.name=$2 AND m.is_active AND EXISTS (
                    SELECT 1 FROM modifications md WHERE md.model_id=m.id AND md.region=$3
                ) AND NOT EXISTS (
                    SELECT 1 FROM modifications md WHERE md.model_id=m.id AND md.region<>$3
                ) RETURNING true""", ident, name, region, end)
            if not saved:
                return False
            await conn.executemany("""INSERT INTO characteristics
                (id, model_id, code, value_num, value_text, source_url, checked_on)
                VALUES ($1,$2,$3,$4,$5,$6,$7)
                ON CONFLICT(model_id, code) DO UPDATE SET value_num=EXCLUDED.value_num,
                value_text=EXCLUDED.value_text, source_url=EXCLUDED.source_url, checked_on=EXCLUDED.checked_on,
                updated_at=now()
                WHERE characteristics.checked_on IS NULL OR characteristics.checked_on <= EXCLUDED.checked_on""",
                [(uid(str(ident) + key), ident, key, value if isinstance(value, int) else None,
                  value if isinstance(value, str) else None, url, today) for key, value in fields.items()])
            return True

    async def claim_price_check(self, row, today, cutoff):
        return await self.pool.fetchval("""UPDATE offers o SET price_attempted_on=$2
            FROM modifications md, phone_models m WHERE o.id=$1 AND md.id=o.modification_id
            AND m.id=md.model_id AND m.is_active AND md.region=$4 AND md.storage_gb=$5
            AND md.ram_gb IS NOT DISTINCT FROM $6
            AND (o.price_attempted_on IS NULL OR o.price_attempted_on <= $3)
            AND (o.price_checked_on IS NOT DISTINCT FROM $7 OR o.price_checked_on <= $3)
            RETURNING true""", uid(row.offer_id), today, cutoff, row.region,
            row.storage_gb, row.ram_gb, row.price_checked_on) or False

    async def save_market_price(self, row, ids, *, historical=False):
        code = {"ozon": "ozon-reference", "ozon_listing": "ozon-listing", "market_listing": "market-listing"}[row.price_reference]
        store_id = uid(code)
        async with self.pool.acquire() as conn, conn.transaction():
            await conn.execute("""INSERT INTO stores(id,code,name,is_demo) VALUES($1,$2,$3,false)
                ON CONFLICT(id) DO NOTHING""", store_id, code, "Рыночное предложение" if code == "market-listing" else "Ozon")
            return await conn.fetchval("""UPDATE offers o SET store_id=$2, price_rub=$3, price_checked_on=$4,
                price_listing_ids=$5, is_demo=false, in_stock=true, delivery_rub=0, updated_at=now()
                FROM modifications md, phone_models m WHERE o.id=$1 AND md.id=o.modification_id
                AND m.id=md.model_id AND m.is_active AND md.region=$6 AND md.storage_gb=$7
                AND md.ram_gb IS NOT DISTINCT FROM $8 AND (
                    ($9 AND o.is_demo) OR (NOT $9 AND o.price_attempted_on=$4
                     AND (o.price_checked_on IS NULL OR o.price_checked_on <= $4))
                ) RETURNING true""",
                uid(row.offer_id), store_id, row.price_rub, row.price_checked_on, ids,
                row.region, row.storage_gb, row.ram_gb, historical) or False

    async def _read_selection(self, conn, selection_id):
        row = await conn.fetchrow('SELECT * FROM selections WHERE id=$1', uid(selection_id))
        if row is None:
            return None
        items = await conn.fetch('SELECT * FROM selection_items WHERE selection_id=$1 ORDER BY rank', row['id'])
        snapshots = []
        for item in items:
            details = json.loads(item["explanation"])
            if isinstance(details, list):
                details = {"explanation": details}
            snapshots.append(SelectionItem(rank=item["rank"], score=int(item["score"]),
                                           candidate=Candidate.model_validate_json(item["candidate_snapshot"]),
                                           **details))
        return Selection(id=str(row['id']), profile=Profile.model_validate_json(row['profile']), status=row['status'],
                         relax_hint=row['relax_hint'], items=snapshots)

    async def selection(self, selection_id):
        async with self.pool.acquire() as conn:
            return await self._read_selection(conn, selection_id)

    async def save_selection(self, selection, key, fingerprint):
        async with self.pool.acquire() as conn, conn.transaction():
            if key:
                # Serialize requests with the same key; UNIQUE remains final protection.
                await conn.execute('SELECT pg_advisory_xact_lock(hashtextextended($1, 0))', key)
                existing = await conn.fetchrow('SELECT * FROM selection_keys WHERE key=$1', key)
                if existing:
                    if existing['fingerprint'] != fingerprint:
                        raise IdempotencyConflict('Ключ уже использован для других условий')
                    return await self._read_selection(conn, existing['selection_id']), False
            await conn.execute('''INSERT INTO selections(id,input_mode,profile,profile_source,status,relax_hint)
            VALUES($1,'form',$2::jsonb,'form',$3,$4)''', uid(selection.id), selection.profile.model_dump_json(),
            selection.status, selection.relax_hint)
            for i in selection.items:
                await conn.execute('''INSERT INTO selection_items(selection_id,rank,model_id,offer_id,score,explanation,candidate_snapshot)
                VALUES($1,$2,$3,$4,$5,$6::jsonb,$7::jsonb)''', uid(selection.id), i.rank, uid(i.candidate.model_id),
                    uid(i.candidate.offer_id), i.score,
                    i.model_dump_json(include={"explanation", "request_matches", "tradeoffs", "editions"}),
                    i.candidate.model_dump_json())
            if key:
                await conn.execute('INSERT INTO selection_keys(key,fingerprint,selection_id) VALUES($1,$2,$3)', key, fingerprint, uid(selection.id))
            return selection, True

    async def import_stats(self):
        return await self.pool.fetchrow("""
            SELECT COALESCE(extract(epoch FROM now()-min(created_at)
                       FILTER (WHERE status IN ('uploaded','processing'))),0)::float8 AS oldest,
                   count(*) FILTER (WHERE eligible AND good) AS timely,
                   count(*) FILTER (WHERE eligible AND NOT good) AS missed
            FROM (
                SELECT created_at, status,
                       created_at >= now()-interval '30 days' AND created_at <= now()-interval '60 seconds' AS eligible,
                       status='completed' AND coalesce(finished_at <= created_at+interval '60 seconds',false) AS good
                FROM imports WHERE created_at >= now()-interval '30 days' OR status IN ('uploaded','processing')
            ) jobs
        """)

    async def exclude(self, model_id, *, actor):
        async with self.pool.acquire() as conn, conn.transaction():
            changed = await conn.execute(
                'UPDATE phone_models SET is_active=false,updated_at=now() WHERE id=$1', uid(model_id)
            )
            if changed == 'UPDATE 1':
                await _audit(conn, uid(actor), "model_excluded", model_id)
                return True
            return False

    async def create_import(self, import_id, kind, content, file_name, actor):
        async with self.pool.acquire() as conn, conn.transaction():
            # Authentication is currently environment-backed; DB identity is an audit reference.
            await conn.execute("INSERT INTO admins(id,email,password_hash) VALUES($1,$2,'environment-auth') ON CONFLICT(email) DO NOTHING", uid(actor), actor)
            actor_id = await conn.fetchval('SELECT id FROM admins WHERE email=$1',actor)
            await conn.execute('INSERT INTO imports(id,kind,file_name,file_content,uploaded_by) VALUES($1,$2,$3,$4,$5)', uid(import_id),kind,file_name,content,actor_id)
            await _audit(conn, actor_id, "import_created", import_id)

    async def report(self, import_id):
        async with self.pool.acquire() as conn:
            return await self._report(conn, import_id)

    async def _report(self, conn, import_id):
        row = await conn.fetchrow('SELECT * FROM imports WHERE id=$1',uid(import_id))
        if row is None:
            return None
        rows = await conn.fetch('SELECT row_number,status,reason FROM import_rows WHERE import_id=$1 ORDER BY row_number',uid(import_id))
        return ImportReport(id=str(row['id']),status=row['status'],accepted_count=row['accepted_count'],rejected_count=row['rejected_count'],rows=[ImportRow(**dict(r)) for r in rows])

    async def pending(self):
        return [str(r['id']) for r in await self.pool.fetch("SELECT id FROM imports WHERE status='uploaded' ORDER BY created_at LIMIT 50")]

    async def mark_import_failed(self, import_id):
        # A concurrent delivery may have committed successfully after our rollback.
        result = await self.pool.execute(
            "UPDATE imports SET status='failed', finished_at=now() WHERE id=$1 AND status='uploaded'",
            uid(import_id),
        )
        return result == "UPDATE 1"

    async def process_import(self, import_id):
        ident = uid(import_id)
        async with self.pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow('SELECT * FROM imports WHERE id=$1 FOR UPDATE',ident)
            if not row:
                return None
            if row['status'] in {'completed', 'failed'}:
                return await self._report(conn,ident)
            await conn.execute("UPDATE imports SET status='processing' WHERE id=$1",ident)
            candidates, reports = parse_rows(row['file_content'])
            good = iter(candidates)
            final = []
            for report in reports:
                if report.status == 'accepted':
                    c = next(good)
                    try:
                        # Savepoint isolates a conflicting row without losing other valid rows.
                        async with conn.transaction():
                            await self._upsert(conn,c,ident)
                    except Exception as exc:
                        # Only deterministic DB constraint errors should reject a row.
                        if not (getattr(exc,'sqlstate',None) or '').startswith('23'):
                            raise
                        report = ImportRow(row_number=report.row_number,status='rejected',reason='Нарушена целостность идентификаторов')
                await conn.execute('INSERT INTO import_rows(import_id,row_number,status,reason) VALUES($1,$2,$3,$4)',ident,report.row_number,report.status,report.reason)
                final.append(report)
            accepted = sum(r.status == 'accepted' for r in final)
            await conn.execute("UPDATE imports SET status='completed',accepted_count=$2,rejected_count=$3,finished_at=now() WHERE id=$1",ident,accepted,len(final)-accepted)
            return await self._report(conn,ident)

    async def _upsert(self, conn, c, ident):
        mid, oid, sku_id = uid(c.model_id), uid(c.offer_id), uid('sku:' + c.sku)
        await conn.execute('''INSERT INTO phone_models(id,slug,brand,name,updates_until,updates_source_url,updates_checked_on,is_active,import_id)
        VALUES($1,$2,'Учебный каталог',$3,$4,$5,$6,$7,$8) ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name,
        updates_until=EXCLUDED.updates_until,updates_source_url=EXCLUDED.updates_source_url,updates_checked_on=EXCLUDED.updates_checked_on,
        is_active=EXCLUDED.is_active,import_id=EXCLUDED.import_id,updated_at=now()''',mid,str(mid),c.name,c.updates_until,c.source_url,c.checked_on,c.is_active,ident)
        await conn.execute('''INSERT INTO modifications(id,model_id,sku,storage_gb,ram_gb,region,nfc_payment,import_id)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT(id) DO UPDATE SET storage_gb=EXCLUDED.storage_gb,ram_gb=EXCLUDED.ram_gb,
        region=EXCLUDED.region,nfc_payment=EXCLUDED.nfc_payment,import_id=EXCLUDED.import_id''',
        sku_id,mid,c.sku,c.storage_gb,c.ram_gb,c.region,c.nfc_payment,ident)
        actual_model = await conn.fetchval('SELECT model_id FROM modifications WHERE id=$1',sku_id)
        if actual_model != mid:
            # A SKU must never be reassigned to a different model.
            import asyncpg
            raise asyncpg.UniqueViolationError('SKU belongs to another model')
        store_code, store_name = {
            "ozon": ("ozon-reference", "Ориентир Ozon"),
            "ozon_listing": ("ozon-listing", "Предложение Ozon"),
            "market_listing": ("market-listing", "Рыночное предложение"),
            "unverified": ("unverified", "Без ценового ориентира"),
        }.get(c.price_reference, ("demo", "Учебный магазин"))
        store_id = uid('demo-store' if store_code == 'demo' else store_code)
        await conn.execute('INSERT INTO stores(id,code,name,is_demo) VALUES($1,$2,$3,$4) ON CONFLICT(id) DO NOTHING',
                           store_id,store_code,store_name,c.is_demo)
        await conn.execute('''INSERT INTO offers(id,modification_id,store_id,price_rub,delivery_rub,in_stock,warranty,is_demo,price_checked_on,import_id)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) ON CONFLICT(id) DO UPDATE SET price_rub=EXCLUDED.price_rub,
        delivery_rub=EXCLUDED.delivery_rub,in_stock=EXCLUDED.in_stock,warranty=EXCLUDED.warranty,price_checked_on=EXCLUDED.price_checked_on,
        store_id=EXCLUDED.store_id,is_demo=EXCLUDED.is_demo,import_id=EXCLUDED.import_id,updated_at=now()''',
        oid,sku_id,store_id,c.price_rub,c.delivery_rub,c.in_stock,c.warranty,c.is_demo,c.price_checked_on or c.checked_on,ident)
        if await conn.fetchval('SELECT modification_id FROM offers WHERE id=$1',oid) != sku_id:
            import asyncpg
            raise asyncpg.UniqueViolationError('Offer belongs to another SKU')
        characteristics = dict(camera=c.camera, battery=c.battery, performance=c.performance)
        characteristics.update(c.specs.model_dump(exclude_none=True))
        rows = []
        for code, value in characteristics.items():
            if isinstance(value, bool):
                value = str(value).lower()
            number, text = (None, value) if isinstance(value, str) else (value, None)
            rows.append((uid(str(mid)+code), mid, code, number, text, c.source_url, c.checked_on, ident))
        await conn.executemany('''INSERT INTO characteristics(id,model_id,code,value_num,value_text,source_url,checked_on,import_id)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT(model_id,code) DO UPDATE SET value_num=EXCLUDED.value_num,
        value_text=EXCLUDED.value_text,source_url=EXCLUDED.source_url,checked_on=EXCLUDED.checked_on,
        import_id=EXCLUDED.import_id,updated_at=now()''', rows)
