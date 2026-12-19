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
PUZZLE_CHANNEL_ID = get_env_int("PUZZLE_CHANNEL_ID")

# Live #1 roles, one per leaderboard (ROLE_ALLTIME_APEX is the old name of ROLE_TOP_XP)
ROLE_TOP_XP = get_env_int("ROLE_TOP_XP", "ROLE_ALLTIME_APEX")
ROLE_TOP_MODULES = get_env_int("ROLE_TOP_MODULES", "ROLE_TOP_MODULE")
ROLE_TOP_THREATS = get_env_int("ROLE_TOP_THREATS", "ROLE_TOP_THREAT")

# Opt-in combat ping role & auto-assigned join role
THREAT_ALERTS_ROLE_ID = get_env_int("THREAT_ALERTS")
DEFAULT_ROLE_ID = get_env_int("DEFAULT_ROLE", "DEFAULT_ROLE_ID")

DATA_FILE = os.path.join(BASE_DIR, "combat_data.json")
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

SPAWN_MIN_SECONDS = 2 * 60       # 2 minutes
SPAWN_MAX_SECONDS = 5 * 60       # 5 minutes
DROP_MIN_SECONDS = 60 * 60       # 1 hour
DROP_MAX_SECONDS = 2 * 60 * 60   # 2 hours
REGISTRATION_SECONDS = 45        # Time players have to click Join Fight
TURN_TRANSITION_DELAY = 0.6      # Brief breath between early-finished prompts
AFK_DROP_MISSES = 2              # Drop non-responding unit from wait list after 2 missed prompts

ZERO_WIDTH = "\u200b"

RANKS = [
    (0, "Tier 0 // Little Scrap"),
    (250, "Tier 1 // Trooper"),
    (750, "Tier 2 // Breaker"),
    (1500, "Tier 3 // Sharp Blade"),
    (3000, "Tier 4 // Spectre"),
    (5500, "Tier 5 // Bastion"),
    (9000, "Tier 6 // Reaper"),
    (14000, "Tier 7 // Warlord"),
    (22000, "Tier 8 // Titan"),
    (35000, "Tier 9 // The Honored One"),
]

# Currency earned by defeating threats, spent on chests and paints (XP is only for rank)
CURRENCY_NAME = "Scrap"
CURRENCY_EMOJI = "🔩"


def fmt_money(amount: int) -> str:
    """Formats an amount, e.g. 🔩 120 Scrap."""
    return f"{CURRENCY_EMOJI} {amount:,} {CURRENCY_NAME}"


ROUND_SECONDS = 10               # Time to type each word, same for every threat
IDLE_RETREAT_ROUNDS = 3          # Threat retreats after this many turns in a row with no hits

# Threat tiers. A spawn first rolls a tier (by weight), then picks one of its mobs at random.
# Everything in a tier (spawn weight, color, turns before escape, words) is shared by its mobs.
# Each mob has its own HP, XP rewards (rank only) and Scrap rewards (spent in /chest and /garage); its sprite is assets/<mob_key>.(png|gif|webp),
# or assets/<sprite>.(png|gif|webp) if the mob sets an optional "sprite" key.
# Tiers with no mobs yet are skipped when rolling a random spawn.
THREAT_TIERS = {
    "C": {
        "label": "C-TIER",
        "weight": 52.8,
        "color": discord.Color.green(),
        "max_rounds": 20,
        "words": [
            "albetri", "sand", "core", "drone", "pulse", "scrap", "vault",
            "nexus", "shard", "spark", "relay", "orbit", "flint", "prism",
            "surge", "breach", "signal", "module", "vector", "cipher",
            "sector", "matrix", "beacon", "static", "circuit", "turbine",
            "salvage", "thermal", "chassis", "scanner", "battery", "conduit",
            "reactor", "antenna", "plating", "dust", "mirage", "quartz",
            "memory core", "alloy hull", "dune walker", "laser grid",
            "heat sink", "dust cloud", "static field", "signal jam",
        ],
        "mobs": {
            "drone": {
                "name": "ROGUE DRONE",
                "hp": 330,
                "consolation_xp": 4,
                "top3_damage_xp": (12, 7, 4),
                "last_hit_xp": 8,
                "money": 6,
                "top3_money": (12, 7, 4),
            },
            "sand_mite": {
                "name": "SAND MITE",
                "hp": 300,
                "consolation_xp": 3,
                "top3_damage_xp": (10, 6, 3),
                "last_hit_xp": 7,
                "money": 4,
                "top3_money": (10, 6, 3),
            },
            "scrap_crawler": {
                "name": "SCRAP CRAWLER",
                "hp": 315,
                "consolation_xp": 4,
                "top3_damage_xp": (11, 6, 4),
                "last_hit_xp": 7,
                "money": 6,
                "top3_money": (11, 6, 4),
            },
            "relay_wisp": {
                "name": "RELAY WISP",
                "hp": 345,
                "consolation_xp": 4,
                "top3_damage_xp": (13, 8, 4),
                "last_hit_xp": 8,
                "money": 6,
                "top3_money": (13, 8, 4),
            },
            "rust_sentry": {
                "name": "RUST SENTRY",
                "hp": 360,
                "consolation_xp": 5,
                "top3_damage_xp": (14, 8, 5),
                "last_hit_xp": 9,
                "money": 8,
                "top3_money": (14, 8, 5),
            },
        },
    },
    "B": {
        "label": "B-TIER",
        "weight": 36,
        "color": discord.Color.blue(),
        "max_rounds": 20,
        "words": [
            "black sand", "override", "purge core", "sandstorm", "automaton",
            "overload", "firewall", "outer wall", "data vault", "power cell",
            "memory core", "alloy hull", "dune walker", "laser grid",
            "heat sink", "dust cloud", "static field", "signal jam",
            "pulse cannon", "iron spire", "sand viper", "core breach",
            "lockdown", "recalibrate", "subroutine", "telemetry",
            "disruptor", "blackout", "sand drift", "servo lock",
            "terminate protocol", "breach outer wall", "critical overload",
            "bypass firewall", "extract memory core", "kinetic discharge"
        ],
        "mobs": {
            "stalker": {
                "name": "DUNE STALKER",
                "hp": 545,
                "consolation_xp": 6,
                "top3_damage_xp": (20, 12, 6),
                "last_hit_xp": 14,
                "money": 9,
                "top3_money": (20, 12, 6),
            },
            "dust_reaver": {
                "name": "DUST REAVER",
                "hp": 495,
                "consolation_xp": 6,
                "top3_damage_xp": (19, 11, 6),
                "last_hit_xp": 13,
                "money": 9,
                "top3_money": (19, 11, 6),
            },
            "glass_viper": {
                "name": "GLASS VIPER",
                "hp": 520,
                "consolation_xp": 7,
                "top3_damage_xp": (21, 13, 7),
                "last_hit_xp": 15,
                "money": 10,
                "top3_money": (21, 13, 7),
            },
            "ironback_hauler": {
                "name": "IRONBACK HAULER",
                "hp": 580,
                "consolation_xp": 7,
                "top3_damage_xp": (23, 14, 7),
                "last_hit_xp": 16,
                "money": 10,
                "top3_money": (23, 14, 7),
            },
        },
    },
    "A": {
        "label": "A-TIER",
        "weight": 10,
        "color": discord.Color.purple(),
        "max_rounds": 20,
        "words": [
            "terminate protocol", "breach outer wall", "critical overload",
            "albetri mainframe", "black sand anomaly", "emergency shutdown",
            "bypass firewall", "extract memory core", "kinetic discharge",
            "orbital relay link", "stabilize reactor", "corrupted directive",
            "override security", "seismic shockwave", "purge rogue signal",
            "reroute power grid", "containment failure", "neural desync",
            "deploy countermeasures", "thermal cascade", "initiate core meltdown",
            "corrupted memory cascade", "rogue swarm convergence",
            "seismic fault rupture", "purge the black sand"
        ],
        "mobs": {
            "siege": {
                "name": "CORRUPTED SIEGE CORE",
                "hp": 820,
                "consolation_xp": 10,
                "top3_damage_xp": (35, 22, 12),
                "last_hit_xp": 25,
                "money": 15,
                "top3_money": (35, 22, 12),
            },
            "storm_harbinger": {
                "name": "STORM HARBINGER",
                "hp": 855,
                "consolation_xp": 11,
                "top3_damage_xp": (38, 24, 13),
                "last_hit_xp": 27,
                "money": 16,
                "top3_money": (38, 24, 13),
            },
            "sand_colossus": {
                "name": "BLACK SAND COLOSSUS",
                "hp": 890,
                "consolation_xp": 12,
                "top3_damage_xp": (40, 25, 14),
                "last_hit_xp": 28,
                "money": 18,
                "top3_money": (40, 25, 14),
            },
        },
    },
    "S": {
        "label": "S-TIER",
        "weight": 1,
        "color": discord.Color.orange(),
        "max_rounds": 20,
        "words": [
            "initiate core meltdown", "black sand storm surge",
            "orbital strike incoming", "reactor containment breach",
            "albetri defense grid offline", "rogue swarm convergence",
            "total signal blackout", "override master protocol",
            "seismic fault rupture", "corrupted memory cascade",
            "emergency power reroute", "overcharged pulse array",
            "perimeter walls collapsing", "threat uplink detected",
            "purge the black sand", "ethereal bombing necessary",
            "elite units coming soon", "the natural disaster will not stop",
            "it is too strong to be contained", "threat destruction is vital directive"
        ],
        "mobs": {
            "mainframe_warden": {
                "name": "MAINFRAME WARDEN",
                "hp": 1160,
                "consolation_xp": 16,
                "top3_damage_xp": (55, 35, 20),
                "last_hit_xp": 40,
                "money": 24,
                "top3_money": (55, 35, 20),
            },
            "dune_leviathan": {
                "name": "ABYSSAL DUNE LEVIATHAN",
                "hp": 1220,
                "consolation_xp": 18,
                "top3_damage_xp": (60, 38, 22),
                "last_hit_xp": 45,
                "money": 27,
                "top3_money": (60, 38, 22),
            },
        },
    },
    "GOD": {
        "label": "GOD-TIER",
        "weight": 0.2,
        "color": discord.Color.red(),
        "max_rounds": 35,
        "words": [
            "the black sand devours albetri", "every core answers to one signal",
            "the outer wall has already fallen", "no operator survives the cascade",
            "initiate final purge sequence now", "the mainframe dreams of extinction",
            "all relays converge on the abyss", "reactor critical across every sector",
            "the dunes remember what we buried", "terminate every rogue directive",
            "it will never forgive what they did", "empires will fall under its power",
            "usage of forbidden weapons required", "you can cry but it does not listen",
            "they tried to seal it away", "energetic signature cannot be real",
            "it comes from another realm", "last resources engaged in the fight",
            "we need a miracle to vanquish", "casi will not let this happen",
        ],
        "mobs": {
            "sand_sovereign": {
                "name": "THE SAND SOVEREIGN",
                "hp": 2000,
                "consolation_xp": 30,
                "top3_damage_xp": (100, 65, 40),
                "last_hit_xp": 75,
                "money": 45,
                "top3_money": (100, 65, 40),
            },
        },
    },
}


def find_mob(mob_key: str) -> tuple[str, dict, dict] | None:
    """Returns (tier_key, tier, mob) for a mob key, or None if it doesn't exist."""
    for tier_key, tier in THREAT_TIERS.items():
        if mob_key in tier["mobs"]:
            return tier_key, tier, tier["mobs"][mob_key]
    return None


def get_rank_level(xp: int) -> int:
    """Returns 0-based rank index (0 for Tier 0 up to len(RANKS) - 1)."""
    level = 0
    for idx, (thresh, _) in enumerate(RANKS):
        if xp >= thresh:
            level = idx
        else:
            break
    return level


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
