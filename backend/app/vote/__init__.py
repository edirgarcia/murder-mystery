"""Vote: host-driven rating of a series of items (used for the sake tasting)."""

from ..shared.registry import GameRegistration
from .config import API_PREFIX, MAX_PLAYERS, SLUG
from .game_state import store
from .info import build_game_info
from .routes import router

GAME = GameRegistration(
    slug=SLUG,
    api_prefix=API_PREFIX,
    store=store,
    max_players=MAX_PLAYERS,
    info_builder=build_game_info,
    router=router,
)
