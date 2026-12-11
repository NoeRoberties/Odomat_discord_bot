import os

import discord
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def get_env_int(*keys: str) -> int | None:
    for key in keys:
        raw = os.getenv(key)
        if raw and raw.strip():
            return int(raw.strip())
    return None


BOT_TOKEN = os.getenv("BOT_TOKEN")
WELCOME_CHANNEL_ID = get_env_int("WELCOME_CHANNEL_ID")
RULES_CHANNEL_ID = get_env_int("RULES_CHANNEL_ID")
PUZZLE_CHANNEL_ID = get_env_int("PUZZLE_CHANNEL_ID")

# Live #1 title roles (supports renamed keys or legacy keys)
ROLE_DAILY_APEX = get_env_int("ROLE_DAILY_APEX", "ROLE_DAILY_CHAMP")
ROLE_ALLTIME_APEX = get_env_int("ROLE_ALLTIME_APEX", "ROLE_ALLTIME_SCRAP")
ROLE_TOP_DAMAGE = get_env_int("ROLE_TOP_DAMAGE", "ROLE_FASTEST_WPM", "ROLE_DEEPEST_KM")

# Opt-in combat ping role
THREAT_ALERTS_ROLE_ID = get_env_int("THREAT_ALERTS")

SELF_ROLES: dict[str, tuple[int, discord.ButtonStyle]] = {}
for _label, _env_key, _style in [
    ("Official News", "OFFICIAL_NEWS", discord.ButtonStyle.primary),
    ("Patch Notes", "PATCH_NOTES", discord.ButtonStyle.success),
    ("Playtest Alerts", "PLAYTEST_ALERTS", discord.ButtonStyle.danger),
    ("Threat Alerts", "THREAT_ALERTS", discord.ButtonStyle.secondary),
]:
    _role_id = get_env_int(_env_key)
    if _role_id:
        SELF_ROLES[_label] = (_role_id, _style)

DATA_FILE = os.path.join(BASE_DIR, "combat_data.json")
LAST_FIGHT_FILE = os.path.join(BASE_DIR, "last_fight_msgs.json")
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

SPAWN_MIN_SECONDS = 5 * 60       # 5 minutes
SPAWN_MAX_SECONDS = 10 * 60      # 10 minutes
REGISTRATION_SECONDS = 20        # Time players have to click Join Fight
TURN_TRANSITION_DELAY = 0.6      # Brief breath between early-finished prompts
AFK_DROP_MISSES = 2              # Drop non-responding unit from wait list after 2 missed prompts

ZERO_WIDTH = "\u200b"

RANKS = [
    (0, "Tier 0 // Ejected Unit"),
    (250, "Tier 1 // Scrapper"),
    (750, "Tier 2 // Scout"),
    (1500, "Tier 3 // Pathfinder"),
    (3000, "Tier 4 // Interceptor"),
    (5500, "Tier 5 // Enforcer"),
    (9000, "Tier 6 // Vanguard"),
    (14000, "Tier 7 // Sentinel"),
    (22000, "Tier 8 // Warden"),
    (35000, "Tier 9 // Apex Unit"),
]

MOB_TIERS = {
    "drone": {
        "name": "ROGUE DRONE",
        "code": "CLASS-I",
        "weight": 55,
        "hp": 220,
        "round_seconds": 10,
        "max_rounds": 10,
        "idle_retreat_rounds": 3,
        "consolation_xp": 4,
        "top3_damage_xp": (12, 7, 4),
        "first_hit_xp": 8,
        "color": discord.Color.orange(),
        "words": [
            "albetri", "sand", "core", "drone", "pulse", "scrap", "vault",
            "nexus", "shard", "spark", "relay", "orbit", "flint", "prism",
            "surge", "breach", "signal", "module", "vector", "cipher",
            "sector", "matrix", "beacon", "static", "circuit", "turbine",
            "salvage", "thermal", "chassis", "scanner", "battery", "conduit",
            "reactor", "antenna", "plating", "dust", "mirage", "quartz",
        ],
    },
    "stalker": {
        "name": "DUNE STALKER",
        "code": "CLASS-II",
        "weight": 33,
        "hp": 380,
        "round_seconds": 10,
        "max_rounds": 12,
        "idle_retreat_rounds": 3,
        "consolation_xp": 6,
        "top3_damage_xp": (20, 12, 6),
        "first_hit_xp": 14,
        "color": discord.Color.red(),
        "words": [
            "black sand", "override", "purge core", "sandstorm", "automaton",
            "overload", "firewall", "outer wall", "data vault", "power cell",
            "memory core", "alloy hull", "dune walker", "laser grid",
            "heat sink", "dust cloud", "static field", "signal jam",
            "pulse cannon", "iron spire", "sand viper", "core breach",
            "lockdown", "recalibrate", "subroutine", "telemetry",
            "disruptor", "blackout", "sand drift", "servo lock",
        ],
    },
    "siege": {
        "name": "CORRUPTED SIEGE CORE",
        "code": "CLASS-III // APEX",
        "weight": 12,
        "hp": 600,
        "round_seconds": 10,
        "max_rounds": 15,
        "idle_retreat_rounds": 3,
        "consolation_xp": 10,
        "top3_damage_xp": (35, 22, 12),
        "first_hit_xp": 25,
        "color": discord.Color.dark_purple(),
        "words": [
            "terminate protocol", "breach outer wall", "critical overload",
            "albetri mainframe", "black sand anomaly", "emergency shutdown",
            "bypass firewall", "extract memory core", "kinetic discharge",
            "orbital relay link", "stabilize reactor", "corrupted directive",
            "override security", "seismic shockwave", "purge rogue signal",
            "reroute power grid", "containment failure", "neural desync",
            "deploy countermeasures", "thermal cascade",
        ],
    },
}


def get_rank_info(xp: int) -> tuple[str, int | None, str | None, int]:
    """Returns (current_rank_title, next_threshold, next_rank_title, current_threshold)."""
    current_thresh, current_title = RANKS[0]
    next_thresh: int | None = None
    next_title: str | None = None
    for idx, (thresh, title) in enumerate(RANKS):
        if xp >= thresh:
            current_thresh, current_title = thresh, title
            if idx + 1 < len(RANKS):
                next_thresh, next_title = RANKS[idx + 1]
            else:
                next_thresh, next_title = None, None
        else:
            break
    return current_title, next_thresh, next_title, current_thresh
