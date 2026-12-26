"""Shared inference endpoints. Authentication is enforced by the containing application."""
import asyncio
from typing import Any
from fastapi import APIRouter, Body, HTTPException
from common.relevance_ai import classify_relevance, classify_social, model_status, social_status

from common.social_review import classify_review, review_status, v4_status

router = APIRouter()


@router.get("/api/ai/status")
async def ai_status() -> dict[str, Any]:
    """Describe the local CTI relevance model and its measured limits."""
    return {**model_status(), "social": await asyncio.to_thread(social_status),
            "review": await asyncio.to_thread(review_status),
            "v4": await asyncio.to_thread(v4_status)}


@router.post("/api/ai/classify")
async def ai_classify(payload: dict[str, str] = Body(...)) -> dict[str, Any]:
    """Run one local English relevance triage prediction; no text is stored."""
    text = payload.get("text", "")
    if len(text) > 20_000:
        raise HTTPException(status_code=413, detail="Text exceeds the 20,000 character limit")
    language = payload.get("language", "en").lower()
    profile = payload.get("profile", "report")
    if profile == "v4":
        return await asyncio.to_thread(classify_review, text, language, True)
    if profile == "review":
        return await asyncio.to_thread(classify_review, text, language)
    if profile == "social":
        return await asyncio.to_thread(classify_social, text, language)
    if profile != "report":
        raise HTTPException(status_code=422, detail="Unknown relevance profile")
    return await asyncio.to_thread(classify_relevance, text, language)
