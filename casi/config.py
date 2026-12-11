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

ROUND_SECONDS = 10               # Time to type each word, same for every threat
IDLE_RETREAT_ROUNDS = 3          # Threat retreats after this many turns in a row with no hits

# Threat tiers. A spawn first rolls a tier (by weight), then picks one of its mobs at random.
# Everything in a tier (spawn weight, color, turns before escape, words) is shared by its mobs.
# Each mob has its own HP and XP rewards; its sprite is assets/<mob_key>.(png|gif|webp),
# or assets/<sprite>.(png|gif|webp) if the mob sets an optional "sprite" key.
# Tiers with no mobs yet are skipped when rolling a random spawn.
THREAT_TIERS = {
    "C": {
        "label": "C-TIER",
        "weight": 47,
        "color": discord.Color.green(),
        "max_rounds": 10,
        "words": [
            "albetri", "sand", "core", "drone", "pulse", "scrap", "vault",
            "nexus", "shard", "spark", "relay", "orbit", "flint", "prism",
            "surge", "breach", "signal", "module", "vector", "cipher",
            "sector", "matrix", "beacon", "static", "circuit", "turbine",
            "salvage", "thermal", "chassis", "scanner", "battery", "conduit",
            "reactor", "antenna", "plating", "dust", "mirage", "quartz",
        ],
        "mobs": {
            "drone": {
                "name": "ROGUE DRONE",
                "hp": 220,
                "consolation_xp": 4,
                "top3_damage_xp": (12, 7, 4),
                "first_hit_xp": 8,
            },
            "sand_mite": {
                "name": "SAND MITE",
                "hp": 190,
                "consolation_xp": 3,
                "top3_damage_xp": (10, 6, 3),
                "first_hit_xp": 7,
                "sprite": "drone",  # TODO(asset): placeholder sprite, add assets/sand_mite.png and remove this line
            },
            "scrap_crawler": {
                "name": "SCRAP CRAWLER",
                "hp": 205,
                "consolation_xp": 4,
                "top3_damage_xp": (11, 6, 4),
                "first_hit_xp": 7,
                "sprite": "drone",  # TODO(asset): placeholder sprite, add assets/scrap_crawler.png and remove this line
            },
            "relay_wisp": {
                "name": "RELAY WISP",
                "hp": 240,
                "consolation_xp": 4,
                "top3_damage_xp": (13, 8, 4),
                "first_hit_xp": 8,
                "sprite": "drone",  # TODO(asset): placeholder sprite, add assets/relay_wisp.png and remove this line
            },
            "rust_sentry": {
                "name": "RUST SENTRY",
                "hp": 260,
                "consolation_xp": 5,
                "top3_damage_xp": (14, 8, 5),
                "first_hit_xp": 9,
                "sprite": "drone",  # TODO(asset): placeholder sprite, add assets/rust_sentry.png and remove this line
            },
        },
    },
    "B": {
        "label": "B-TIER",
        "weight": 32,
        "color": discord.Color.blue(),
        "max_rounds": 12,
        "words": [
            "black sand", "override", "purge core", "sandstorm", "automaton",
            "overload", "firewall", "outer wall", "data vault", "power cell",
            "memory core", "alloy hull", "dune walker", "laser grid",
            "heat sink", "dust cloud", "static field", "signal jam",
            "pulse cannon", "iron spire", "sand viper", "core breach",
            "lockdown", "recalibrate", "subroutine", "telemetry",
            "disruptor", "blackout", "sand drift", "servo lock",
        ],
        "mobs": {
            "stalker": {
                "name": "DUNE STALKER",
                "hp": 380,
                "consolation_xp": 6,
                "top3_damage_xp": (20, 12, 6),
                "first_hit_xp": 14,
            },
            "dust_reaver": {
                "name": "DUST REAVER",
                "hp": 360,
                "consolation_xp": 6,
                "top3_damage_xp": (19, 11, 6),
                "first_hit_xp": 13,
                "sprite": "stalker",  # TODO(asset): placeholder sprite, add assets/dust_reaver.png and remove this line
            },
            "glass_viper": {
                "name": "GLASS VIPER",
                "hp": 400,
                "consolation_xp": 7,
                "top3_damage_xp": (21, 13, 7),
                "first_hit_xp": 15,
                "sprite": "stalker",  # TODO(asset): placeholder sprite, add assets/glass_viper.png and remove this line
            },
            "ironback_hauler": {
                "name": "IRONBACK HAULER",
                "hp": 430,
                "consolation_xp": 7,
                "top3_damage_xp": (23, 14, 7),
                "first_hit_xp": 16,
                "sprite": "stalker",  # TODO(asset): placeholder sprite, add assets/ironback_hauler.png and remove this line
            },
        },
    },
    "A": {
        "label": "A-TIER",
        "weight": 15,
        "color": discord.Color.purple(),
        "max_rounds": 15,
        "words": [
            "terminate protocol", "breach outer wall", "critical overload",
            "albetri mainframe", "black sand anomaly", "emergency shutdown",
            "bypass firewall", "extract memory core", "kinetic discharge",
            "orbital relay link", "stabilize reactor", "corrupted directive",
            "override security", "seismic shockwave", "purge rogue signal",
            "reroute power grid", "containment failure", "neural desync",
            "deploy countermeasures", "thermal cascade",
        ],
        "mobs": {
            "siege": {
                "name": "CORRUPTED SIEGE CORE",
                "hp": 600,
                "consolation_xp": 10,
                "top3_damage_xp": (35, 22, 12),
                "first_hit_xp": 25,
            },
            "storm_harbinger": {
                "name": "STORM HARBINGER",
                "hp": 650,
                "consolation_xp": 11,
                "top3_damage_xp": (38, 24, 13),
                "first_hit_xp": 27,
                "sprite": "siege",  # TODO(asset): placeholder sprite, add assets/storm_harbinger.png and remove this line
            },
            "sand_colossus": {
                "name": "BLACK SAND COLOSSUS",
                "hp": 700,
                "consolation_xp": 12,
                "top3_damage_xp": (40, 25, 14),
                "first_hit_xp": 28,
                "sprite": "siege",  # TODO(asset): placeholder sprite, add assets/sand_colossus.png and remove this line
            },
        },
    },
    "S": {
        "label": "S-TIER",
        "weight": 5,
        "color": discord.Color.orange(),
        "max_rounds": 18,
        "words": [
            "initiate core meltdown", "black sand storm surge",
            "orbital strike incoming", "reactor containment breach",
            "albetri defense grid offline", "rogue swarm convergence",
            "total signal blackout", "override master protocol",
            "seismic fault rupture", "corrupted memory cascade",
            "emergency power reroute", "overcharged pulse array",
            "perimeter walls collapsing", "hostile uplink detected",
            "purge the black sand",
        ],
        "mobs": {
            "mainframe_warden": {
                "name": "MAINFRAME WARDEN",
                "hp": 950,
                "consolation_xp": 16,
                "top3_damage_xp": (55, 35, 20),
                "first_hit_xp": 40,
                "sprite": "siege",  # TODO(asset): placeholder sprite, add assets/mainframe_warden.png and remove this line
            },
            "dune_leviathan": {
                "name": "ABYSSAL DUNE LEVIATHAN",
                "hp": 1050,
                "consolation_xp": 18,
                "top3_damage_xp": (60, 38, 22),
                "first_hit_xp": 45,
                "sprite": "siege",  # TODO(asset): placeholder sprite, add assets/dune_leviathan.png and remove this line
            },
        },
    },
    "GOD": {
        "label": "GOD-TIER",
        "weight": 1,
        "color": discord.Color.red(),
        "max_rounds": 20,
        "words": [
            "the black sand devours albetri", "every core answers to one signal",
            "the outer wall has already fallen", "no operator survives the cascade",
            "initiate final purge sequence now", "the mainframe dreams of extinction",
            "all relays converge on the abyss", "reactor critical across every sector",
            "the dunes remember what we buried", "terminate every rogue directive",
        ],
        "mobs": {
            "sand_sovereign": {
                "name": "THE SAND SOVEREIGN",
                "hp": 1500,
                "consolation_xp": 30,
                "top3_damage_xp": (100, 65, 40),
                "first_hit_xp": 75,
                "sprite": "siege",  # TODO(asset): placeholder sprite, add assets/sand_sovereign.png and remove this line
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
