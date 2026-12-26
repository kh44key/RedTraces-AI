"""PostgreSQL integration smoke test: all commands run under a rollback-only outer transaction."""
import asyncio
import uuid
from unittest.mock import patch
from fastapi import FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from api import triage
from api.main import append_apt_audit
from common.db import engine
from common.models import AptAuditEvent,AptUser,CollectedMessage,SignalDecision

async def verify():
    app=FastAPI()
    async def actor():
        raise AssertionError("No network or login required")
    triage.register(app,actor,append_apt_audit)
    decide=next(r.endpoint for r in app.routes if getattr(r,"name","")=="decide")
    async with engine.connect() as conn:
        outer=await conn.begin()
        try:
            session=async_sessionmaker(bind=conn,expire_on_commit=False,join_transaction_mode="create_savepoint")
            async with session() as db:
                analyst=AptUser(username="qa"+uuid.uuid4().hex,password_hash="disabled",active=False,role="analyst")
                reviewer=AptUser(username="qa"+uuid.uuid4().hex,password_hash="disabled",active=False,role="reviewer")
                row=CollectedMessage(platform="reddit",source="isolated.invalid",raw_text="Offline fixture; rollback only.")
                db.add_all([analyst,reviewer,row])
                await db.commit()
            key=row.id
            async def fixture():
                return {str(key):dict(points={},links=[],score=0,techniques=[],observables=["evidence.invalid"])},None
            with patch.object(triage,"snapshot",fixture),patch.object(triage,"AsyncSessionFactory",session):
                async def post(who,previous,state):
                    return await decide(key,triage.Decision(previous=previous,state=state,reason="Reviewed offline fixture",
                                                          observable="evidence.invalid"),who)
                first=await post(analyst,0,"investigate")
                try:
                    await post(analyst,0,"dismiss")
                except HTTPException as e:
                    assert e.status_code==409
                else:
                    raise AssertionError("Stale update allowed")
                draft=await post(analyst,first["version"],"propose")
                accepted=await post(reviewer,draft["version"],"approve")
                assert draft["sha256"]==accepted["sha256"]
                async with session() as db:
                    events=(await db.scalars(select(AptAuditEvent).where(
                        AptAuditEvent.actor_id.in_([analyst.id,reviewer.id])).order_by(AptAuditEvent.created_at))).all()
                    assert len(events)==3 and all(b.previous_hash==a.event_hash for a,b in zip(events,events[1:]))
        finally:
            await outer.rollback()
        assert not await conn.scalar(select(SignalDecision.id).where(SignalDecision.signal_id==key))
        assert not await conn.scalar(select(CollectedMessage.id).where(CollectedMessage.id==key))
    await engine.dispose()
    print("PASS: review, stale-write rejection, proposal, separate reviewer, linked audit and rollback verified.")

if __name__=="__main__": asyncio.run(verify())
