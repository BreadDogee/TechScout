from asyncio import Lock
from typing import Annotated

from fastapi import Depends, Request

from techscout.adapters.broker import Broker
from techscout.adapters.openrouter import ProfileInterpreter
from techscout.config import Settings
from techscout.ports.repository import Repository
from techscout.services.catalog_research import CatalogResearch
from techscout.services.selection import SelectionService


async def get_repository(request: Request) -> Repository:
    return request.app.state.repository


async def get_parser(request: Request) -> ProfileInterpreter:
    return request.app.state.parser


async def get_api_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_admin_hash(request: Request) -> str:
    return request.app.state.admin_hash


async def get_catalog_research(request: Request) -> CatalogResearch:
    return request.app.state.catalog_research


async def get_research_lock(request: Request) -> Lock:
    return request.app.state.research_lock


async def get_selection_service(
    request: Request, repo: Annotated[Repository, Depends(get_repository)]
) -> SelectionService:
    return SelectionService(repo, web_check=request.app.state.live_check)


async def get_import_broker(request: Request) -> Broker | None:
    return getattr(request.app.state, "broker", None)
