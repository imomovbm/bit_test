"""aiohttp ilovasida saqlanadigan obyektlar uchun kalitlar."""
from aiohttp import web

from .assets import AssetStore
from .db import Database
from .hub import DuelHub
from .octagon import OctagonHub
from .silkroad import SilkRoadHub
from .ops import Lifecycle

DB = web.AppKey("db", Database)
HUB = web.AppKey("hub", DuelHub)
OCTAGON = web.AppKey("octagon", OctagonHub)
SILKROAD = web.AppKey("silkroad", SilkRoadHub)
SOCKETS = web.AppKey("sockets", set)
ASSETS = web.AppKey("assets", AssetStore)
LIFECYCLE = web.AppKey("lifecycle", Lifecycle)
CSP = web.AppKey("csp", str)  # index.html uchun Content-Security-Policy (ichki skript xeshi bilan)

# aiohttp 3.14+ so'rov ma'lumotlari uchun RequestKey'ni tavsiya qiladi; eski versiyalarda oddiy satr.
_RequestKey = getattr(web, "RequestKey", None)
USER = _RequestKey("user", dict) if _RequestKey else "user"
