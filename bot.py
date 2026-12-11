import asyncio
import datetime
from datetime import date, timedelta
import json
import os
import random
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()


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

DATA_FILE = "combat_data.json"
LAST_FIGHT_FILE = "last_fight_msgs.json"
ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
SPAWN_MIN_SECONDS = 5 * 60       # 5 minutes
SPAWN_MAX_SECONDS = 10 * 60      # 10 minutes
REGISTRATION_SECONDS = 20        # Time players have to click Join Fight
TURN_TRANSITION_DELAY = 0.6      # Brief breath between early-finished prompts
AFK_DROP_MISSES = 2              # Drop non-responding unit from wait list after 2 missed prompts

ZERO_WIDTH = "\u200b"


# ==========================================
# PERSISTENT ROLE BUTTONS
# ==========================================
class RoleButton(discord.ui.Button):
    def __init__(self, label: str, role_id: int, style: discord.ButtonStyle):
        super().__init__(
            label=label,
            style=style,
            custom_id=f"role_btn:{role_id}",
        )
        self.role_id = role_id

    async def callback(self, interaction: discord.Interaction):
        role = interaction.guild.get_role(self.role_id)
        if not role:
            await interaction.response.send_message("Role not found.", ephemeral=True)
            return

        if role in interaction.user.roles:
            await interaction.user.remove_roles(role)
            await interaction.response.send_message(
                f"➖ Removed **{role.name}**.", ephemeral=True
            )
        else:
            await interaction.user.add_roles(role)
            await interaction.response.send_message(
                f"✅ Added **{role.name}**.", ephemeral=True
            )


class RoleView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for label, (role_id, style) in SELF_ROLES.items():
            self.add_item(RoleButton(label, role_id, style))


# ==========================================
# COMBAT CONFIG, RANKS & WORD BANKS
# ==========================================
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
        "last_hit_xp": 8,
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
        "last_hit_xp": 14,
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
        "code": "CLASS-III // BOSS",
        "weight": 12,
        "hp": 600,
        "round_seconds": 10,
        "max_rounds": 15,
        "idle_retreat_rounds": 3,
        "consolation_xp": 10,
        "top3_damage_xp": (35, 22, 12),
        "last_hit_xp": 25,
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


def make_bar(current: int, maximum: int, length: int = 14) -> str:
    if maximum <= 0:
        return "[" + "░" * length + "]"
    ratio = max(0.0, min(1.0, current / maximum))
    filled = round(ratio * length)
    return "[" + ("█" * filled) + ("░" * (length - filled)) + "]"


def make_hp_bar(current: int, maximum: int, length: int = 12) -> tuple[str, int]:
    """Returns a color-coded visual boss life bar and integer HP percentage."""
    if maximum <= 0 or current <= 0:
        return "⬛" * length, 0
    ratio = max(0.0, min(1.0, current / maximum))
    pct = max(1, round(ratio * 100))
    filled = max(1, round(ratio * length))
    fill_block = "🟩" if pct > 50 else ("🟧" if pct > 25 else "🟥")
    return (fill_block * filled) + ("⬛" * (length - filled)), pct


def obfuscate_word(word: str) -> str:
    """Insert zero-width spaces between characters to block copy-paste."""
    return ZERO_WIDTH.join(word)


def get_boss_sprite(tier_key: str) -> tuple[discord.File | None, str | None]:
    """Load local pixel-art sprite from assets/<tier>.(png|gif|webp) if present."""
    for ext in ("png", "gif", "webp"):
        fname = f"{tier_key}.{ext}"
        path = os.path.join(ASSETS_DIR, fname)
        if os.path.isfile(path):
            return discord.File(path, filename=fname), f"attachment://{fname}"
    return None, None


def get_boss_sprite_url(tier_key: str) -> str | None:
    """Return attachment:// URL if a sprite file exists for this boss tier."""
    for ext in ("png", "gif", "webp"):
        fname = f"{tier_key}.{ext}"
        if os.path.isfile(os.path.join(ASSETS_DIR, fname)):
            return f"attachment://{fname}"
    return None


def build_leaderboard_embed(mode: str, data: dict) -> discord.Embed:
    today = str(date.today())
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}

    if mode == "daily":
        entries = [
            e for e in data.values()
            if e.get("daily_date") == today and e.get("daily_xp", 0) > 0
        ]
        title = f"📅 CASI Daily Leaderboard ({today})"
        footer = "Daily XP resets every day at midnight."
        if not entries:
            desc = "*No threats neutralized today yet. Wait for the next spawn to claim #1!*"
        else:
            ranked = sorted(entries, key=lambda x: x["daily_xp"], reverse=True)[:10]
            desc = "\n".join(
                f"{medals.get(i, f'`#{i:02d}`')} **{e['name']}** — **{e['daily_xp']} XP** "
                f"*(Kills today: {e.get('daily_kills', 0)})*"
                for i, e in enumerate(ranked, start=1)
            )

    elif mode == "damage":
        entries = [e for e in data.values() if e.get("total_damage", 0) > 0]
        title = "💥 CASI Most Damage Leaderboard"
        footer = "Total damage applied across all boss fights."
        if not entries:
            desc = "*No damage records logged yet.*"
        else:
            ranked = sorted(entries, key=lambda x: x["total_damage"], reverse=True)[:10]
            desc = "\n".join(
                f"{medals.get(i, f'`#{i:02d}`')} **{e['name']}** — **{e['total_damage']:,} DMG** "
                f"*(Kills: {e.get('kills', 0)} • Best Hit: {e.get('best_hit', 0)} DMG)*"
                for i, e in enumerate(ranked, start=1)
            )

    else:
        entries = [e for e in data.values() if e.get("xp", 0) > 0]
        title = "🏆 CASI All-Time XP Leaderboard"
        footer = "Earn XP by intercepting threats in this channel."
        if not entries:
            desc = "*No combat records logged yet.*"
        else:
            ranked = sorted(entries, key=lambda x: x["xp"], reverse=True)[:10]
            lines = []
            for i, e in enumerate(ranked, start=1):
                rank_title, _, _, _ = get_rank_info(e["xp"])
                short_rank = rank_title.split("//")[-1].strip()
                lines.append(
                    f"{medals.get(i, f'`#{i:02d}`')} **{e['name']}** — **{e['xp']:,} XP** "
                    f"`[{short_rank}]` *(Kills: {e.get('kills', 0)} • Top DMG: {e.get('mvps', 0)})*"
                )
            desc = "\n".join(lines)

    embed = discord.Embed(title=title, description=desc, color=discord.Color.gold())
    embed.set_footer(text=footer)
    return embed


def build_stats_embed(target: discord.abc.User, data: dict) -> discord.Embed | None:
    uid = str(target.id)
    if uid not in data:
        return None

    p = data[uid]
    xp = p.get("xp", 0)
    rank_title, next_thresh, next_title, cur_thresh = get_rank_info(xp)

    if next_thresh is not None:
        prog_bar = make_bar(xp - cur_thresh, next_thresh - cur_thresh, length=12)
        rank_progress = f"`{prog_bar}` {xp:,} / {next_thresh:,} XP to **{next_title}**"
    else:
        rank_progress = f"`{make_bar(1, 1, length=12)}` **MAX CLEARANCE REACHED** ({xp:,} XP)"

    today = str(date.today())
    daily_xp = p.get("daily_xp", 0) if p.get("daily_date") == today else 0
    daily_kills = p.get("daily_kills", 0) if p.get("daily_date") == today else 0
    cur_streak = effective_streak(p)
    streak_pct = min(25, max(0, (cur_streak - 1) * 5))

    embed = discord.Embed(
        title=f"🤖 Operator Diagnostics — {target.display_name}",
        description=f"**Clearance:** `{rank_title}`\n{rank_progress}",
        color=discord.Color.blurple(),
    )
    embed.set_thumbnail(url=target.display_avatar.url)

    embed.add_field(
        name="✨ Experience & Streak",
        value=(
            f"**All-Time XP:** {xp:,}\n"
            f"**Today:** {daily_xp:,} XP *(Kills: {daily_kills})*\n"
            f"🔥 **Daily Streak:** {cur_streak} day(s) *(Best: {p.get('best_streak', 0)}d • Bonus: +{streak_pct}%)*"
        ),
        inline=False,
    )
    embed.add_field(
        name="⚔️ Combat Metrics",
        value=(
            f"**Bosses Defeated:** {p.get('kills', 0)}\n"
            f"**Total Damage:** {p.get('total_damage', 0):,} DMG\n"
            f"**Strongest Hit:** {p.get('best_hit', 0)} DMG"
        ),
        inline=True,
    )
    embed.add_field(
        name="🏆 Honors",
        value=(
            f"**Top Damage (#1):** {p.get('mvps', 0)}\n"
            f"**Top-3 Damage:** {p.get('top3_hits', 0)}\n"
            f"**Last Hits:** {p.get('last_hits', 0)}"
        ),
        inline=True,
    )

    badges = p.get("badges", [])
    badge_text = " ".join(f"`{b}`" for b in badges) if badges else "*None earned yet*"
    embed.add_field(name="🎖️ Earned Titles", value=badge_text, inline=False)
    return embed


class LeaderboardView(discord.ui.View):
    TABS = [
        ("All-Time XP", "alltime"),
        ("Daily XP", "daily"),
        ("Most Damage", "damage"),
    ]

    def __init__(self, current_mode: str = "alltime"):
        super().__init__(timeout=300)
        self.current_mode = current_mode
        self._build_buttons()

    def _build_buttons(self):
        self.clear_items()
        for label, mode in self.TABS:
            is_active = mode == self.current_mode
            btn = discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.primary if is_active else discord.ButtonStyle.secondary,
                disabled=is_active,
            )

            async def _callback(interaction: discord.Interaction, target_mode=mode):
                self.current_mode = target_mode
                self._build_buttons()
                embed = build_leaderboard_embed(target_mode, load_combat_data())
                await interaction.response.edit_message(embed=embed, view=self)

            btn.callback = _callback
            self.add_item(btn)


class PostFightView(discord.ui.View):
    """Persistent quick-action buttons attached to boss defeat reports."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="My Stats",
        style=discord.ButtonStyle.secondary,
        custom_id="postfight:my_stats",
    )
    async def my_stats_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = build_stats_embed(interaction.user, load_combat_data())
        if not embed:
            await interaction.response.send_message(
                f"**{interaction.user.display_name}** has no combat records yet.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(
        label="Leaderboard",
        style=discord.ButtonStyle.secondary,
        custom_id="postfight:leaderboard",
    )
    async def leaderboard_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = build_leaderboard_embed("alltime", load_combat_data())
        await interaction.response.send_message(
            embed=embed,
            view=LeaderboardView("alltime"),
            ephemeral=True,
        )


# ==========================================
# PERSISTENCE & LEADERBOARD TITLES
# ==========================================
def load_last_fight_msg_ids() -> list[int]:
    try:
        with open(LAST_FIGHT_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
            return [int(mid) for mid in raw] if isinstance(raw, list) else []
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return []


def save_last_fight_msg_ids(msg_ids: list[int]):
    with open(LAST_FIGHT_FILE, "w", encoding="utf-8") as f:
        json.dump(msg_ids, f)


def load_combat_data() -> dict:
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_combat_data(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_player(data: dict, user_id: int, display_name: str) -> dict:
    uid = str(user_id)
    if uid not in data:
        data[uid] = {}

    p = data[uid]
    p["name"] = display_name
    p.setdefault("xp", 0)
    p.setdefault("kills", 0)
    p.setdefault("mvps", 0)
    p.setdefault("last_hits", 0)
    p.setdefault("words_typed", 0)
    p.setdefault("total_damage", 0)
    p.setdefault("best_hit", 0)
    p.setdefault("top3_hits", 0)
    p.setdefault("streak", 0)
    p.setdefault("best_streak", 0)
    p.setdefault("last_kill_date", None)
    p.setdefault("badges", [])

    today = str(date.today())
    if p.get("daily_date") != today:
        p["daily_date"] = today
        p["daily_xp"] = 0
        p["daily_kills"] = 0

    return p


def update_streak_on_kill(player: dict) -> tuple[bool, int]:
    """Updates daily streak on mob kill. Returns (is_first_kill_today, current_streak)."""
    today = date.today()
    today_str = str(today)
    yesterday_str = str(today - timedelta(days=1))

    last_date = player.get("last_kill_date")
    if last_date == today_str:
        return False, player.get("streak", 1)

    if last_date == yesterday_str:
        player["streak"] = player.get("streak", 0) + 1
    else:
        player["streak"] = 1

    player["best_streak"] = max(player.get("best_streak", 0), player["streak"])
    player["last_kill_date"] = today_str
    return True, player["streak"]


def effective_streak(player: dict) -> int:
    """Returns active streak (0 if missed yesterday and today)."""
    today = date.today()
    last_date = player.get("last_kill_date")
    if last_date in (str(today), str(today - timedelta(days=1))):
        return player.get("streak", 0)
    return 0


async def sync_server_titles(guild: discord.Guild):
    data = load_combat_data()
    if not data:
        return

    today = str(date.today())

    todays_players = [
        (uid, p) for uid, p in data.items()
        if p.get("daily_date") == today and p.get("daily_xp", 0) > 0
    ]
    daily_winner_id = (
        max(todays_players, key=lambda x: x[1]["daily_xp"])[0]
        if todays_players else None
    )

    alltime_players = [(uid, p) for uid, p in data.items() if p.get("xp", 0) > 0]
    alltime_winner_id = (
        max(alltime_players, key=lambda x: x[1]["xp"])[0]
        if alltime_players else None
    )

    damage_players = [(uid, p) for uid, p in data.items() if p.get("total_damage", 0) > 0]
    damage_winner_id = (
        max(damage_players, key=lambda x: x[1]["total_damage"])[0]
        if damage_players else None
    )

    async def assign_unique_role(role_id: int | None, winner_uid: str | None, badge_key: str):
        if not role_id:
            return
        role = guild.get_role(role_id)
        if not role:
            return
        winner_int = int(winner_uid) if winner_uid else None

        for member in role.members:
            if member.id != winner_int:
                try:
                    await member.remove_roles(role, reason="CASI title transferred")
                except discord.Forbidden:
                    pass

        if winner_int:
            member = guild.get_member(winner_int)
            if member and role not in member.roles:
                try:
                    await member.add_roles(role, reason="CASI record achieved")
                except discord.Forbidden:
                    pass
            if winner_uid in data:
                badges = data[winner_uid].setdefault("badges", [])
                if badge_key not in badges:
                    badges.append(badge_key)

    await assign_unique_role(ROLE_DAILY_APEX, daily_winner_id, "[DAILY APEX]")
    await assign_unique_role(ROLE_ALLTIME_APEX, alltime_winner_id, "[ALBETRI PRIME]")
    await assign_unique_role(ROLE_TOP_DAMAGE, damage_winner_id, "[HEAVY HITTER]")
    save_combat_data(data)


# ==========================================
# MOB ENCOUNTER ENGINE
# ==========================================
class RegistrationView(discord.ui.View):
    def __init__(self, encounter: "MobEncounter", end_ts: int):
        super().__init__(timeout=REGISTRATION_SECONDS + 5)
        self.encounter = encounter
        self.end_ts = end_ts

    def disable_all(self):
        for item in self.children:
            item.disabled = True

    @discord.ui.button(label="Join Fight", style=discord.ButtonStyle.success)
    async def join_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.encounter.registration_open:
            await interaction.response.send_message(
                "Registration window has closed.", ephemeral=True
            )
            return

        uid = interaction.user.id
        if uid in self.encounter.registered_units:
            await interaction.response.send_message(
                "You are already locked in for this interception.", ephemeral=True
            )
            return

        self.encounter.registered_units[uid] = interaction.user.display_name
        await interaction.response.edit_message(
            embed=self.encounter.build_registration_embed(self.end_ts),
            view=self,
        )


class MobEncounter:
    def __init__(self, channel: discord.TextChannel, tier_key: str):
        self.channel = channel
        self.tier_key = tier_key
        self.cfg = MOB_TIERS[tier_key]

        self.max_hp: int = self.cfg["hp"]
        self.hp: int = self.max_hp
        self.round_num: int = 0
        self.idle_rounds: int = 0
        self.active: bool = True
        self.registration_open: bool = False
        self.accepting_input: bool = False

        # Registered active squad: uid -> display_name
        self.registered_units: dict[int, str] = {}
        self.consecutive_misses: dict[int, int] = {}

        self.current_word: str = ""
        self.used_words: set[str] = set()
        self.round_start_ts: float = 0.0
        self.round_end_unix: int = 0
        self.round_hits: list[dict] = []
        self.round_submitted_ids: set[int] = set()
        self.encounter_msg_ids: list[int] = []
        self.round_completed_early: bool = False
        self.last_turn_damage: int = 0
        self.paste_blocked_count: int = 0
        self.prev_summary: str | None = None
        self.active_msg: discord.Message | None = None

        # Per-player fight stats: uid -> dict
        self.participants: dict[int, dict] = {}
        self.last_hitter_id: int | None = None
        self.round_done_event = asyncio.Event()
        self.input_lock = asyncio.Lock()

    def _track_msg(self, message: discord.Message):
        if message.id not in self.encounter_msg_ids:
            self.encounter_msg_ids.append(message.id)
            save_last_fight_msg_ids(self.encounter_msg_ids)

    @staticmethod
    async def _react_safe(message: discord.Message, emoji: str):
        try:
            await message.add_reaction(emoji)
        except (discord.HTTPException, discord.Forbidden):
            pass

    async def _refresh_active_embed_safe(self):
        msg = self.active_msg
        if msg is None or not self.accepting_input or self.round_done_event.is_set():
            return
        try:
            await msg.edit(embed=self.build_round_embed(self.prev_summary))
        except discord.HTTPException:
            pass

    def apply_squad_scaling(self):
        squad_size = max(1, len(self.registered_units))
        if squad_size > 1:
            self.max_hp = round(self.cfg["hp"] * (1.0 + 0.45 * (squad_size - 1)))
            self.hp = self.max_hp

    def pick_word(self) -> str:
        pool = [w for w in self.cfg["words"] if w not in self.used_words]
        if not pool:
            self.used_words.clear()
            pool = list(self.cfg["words"])
        choice = random.choice(pool)
        self.used_words.add(choice)
        return choice

    async def handle_message(self, message: discord.Message):
        if not self.active:
            return
        if message.author.bot or message.channel.id != self.channel.id:
            return

        # Keep player messages visible during/after this fight, and clear them when the next boss spawns
        self._track_msg(message)

        if not self.accepting_input:
            return

        # Anti-copy-paste check
        if ZERO_WIDTH in message.content:
            self.paste_blocked_count += 1
            asyncio.create_task(self._react_safe(message, "🚫"))
            return

        cleaned = " ".join(message.content.strip().lower().split())
        if cleaned != self.current_word.lower():
            return

        async with self.input_lock:
            if not self.active or not self.accepting_input or self.hp <= 0:
                return
            uid = message.author.id
            if uid in self.round_submitted_ids:
                return

            self.round_submitted_ids.add(uid)
            # Instant visual feedback so players immediately know their hit landed
            asyncio.create_task(self._react_safe(message, "✅"))

            # Auto-enroll late-joining operators so subsequent prompts track them too
            self.registered_units[uid] = message.author.display_name
            self.consecutive_misses[uid] = 0

            elapsed = max(0.25, time.monotonic() - self.round_start_ts)
            chars_per_min_words = (len(self.current_word) / 5.0) / (elapsed / 60.0)
            speed_score = min(round(chars_per_min_words), 160)

            rank_in_round = len(self.round_hits) + 1

            # Speed-scaled damage: faster typing -> higher damage
            damage = max(15, round(18 + speed_score * 0.55))

            self.hp = max(0, self.hp - damage)

            pstat = self.participants.setdefault(
                uid,
                {
                    "name": message.author.display_name,
                    "words": 0,
                    "damage": 0,
                    "best_hit": 0,
                },
            )
            pstat["name"] = message.author.display_name
            pstat["words"] += 1
            pstat["damage"] += damage
            if damage > pstat["best_hit"]:
                pstat["best_hit"] = damage

            self.round_hits.append(
                {
                    "uid": uid,
                    "name": message.author.display_name,
                    "rank": rank_in_round,
                    "elapsed": elapsed,
                    "damage": damage,
                }
            )

            if self.hp <= 0:
                self.last_hitter_id = uid
                self.accepting_input = False
                self.round_done_event.set()
            elif self.registered_units and set(self.registered_units.keys()).issubset(
                self.round_submitted_ids
            ):
                # All active registered units finished typing — advance immediately
                self.round_completed_early = True
                self.accepting_input = False
                self.round_done_event.set()
            elif len(self.registered_units) > 1:
                # Update live Ready X/Y counter & standings while waiting on teammates
                asyncio.create_task(self._refresh_active_embed_safe())

    def build_registration_embed(self, end_ts: int, closed: bool = False) -> discord.Embed:
        count = len(self.registered_units)
        if count > 0:
            names = ", ".join(f"**{n}**" for n in list(self.registered_units.values())[:15])
            if count > 15:
                names += f" *(+{count - 15} more)*"
            squad_text = f"👥 **Registered Units ({count}):** {names}"
        else:
            squad_text = "👥 **Registered Units (0):** *Awaiting operators...*"

        status_line = (
            "⚔️ Registration closed — combat engaged."
            if closed
            else f"⏳ Click **Join Fight** to deploy. Combat starts <t:{end_ts}:R> (`{REGISTRATION_SECONDS}s` window)."
        )
        hp_bar, pct = make_hp_bar(self.hp, self.max_hp)

        embed = discord.Embed(
            title=f"🚨 [THREAT DETECTED] {self.cfg['name']} ({self.cfg['code']})",
            description=(
                f"Hostile boss approaching Albetri perimeter.\n"
                f"{status_line}\n\n"
                f"**Boss HP**\n"
                f"{hp_bar} **{self.hp}/{self.max_hp}** `({pct}%)`\n\n"
                f"{squad_text}"
            ),
            color=self.cfg["color"],
        )
        sprite_url = get_boss_sprite_url(self.tier_key)
        if sprite_url:
            embed.set_thumbnail(url=sprite_url)
        embed.set_footer(
            text="Next target word appears immediately once all registered units type it (or when the timer expires)."
        )
        return embed

    def format_live_standings(self) -> str | None:
        if not self.participants:
            return None
        ranked = sorted(
            self.participants.values(),
            key=lambda p: (p["damage"], p["words"]),
            reverse=True,
        )[:3]
        parts = [f"#{i} {p['name']} ({p['damage']})" for i, p in enumerate(ranked, start=1)]
        return "-# Damage Leaders: " + " • ".join(parts)

    def build_round_embed(self, prev_summary: str | None) -> discord.Embed:
        hp_bar, pct = make_hp_bar(self.hp, self.max_hp)
        if pct <= 25:
            color = discord.Color.red()
        elif pct <= 50:
            color = discord.Color.orange()
        else:
            color = self.cfg["color"]

        hp_line = f"{hp_bar} **{self.hp}/{self.max_hp} HP** `({pct}%)`"
        if self.last_turn_damage > 0:
            hp_line += f" `(-{self.last_turn_damage})`"

        timer_line = (
            f"Expires <t:{self.round_end_unix}:R>"
            if self.round_end_unix > 0
            else f"Max {self.cfg['round_seconds']}s"
        )
        squad_count = len(self.registered_units)
        ready_count = len(set(self.registered_units.keys()) & self.round_submitted_ids)
        status_meta = (
            f"{timer_line} • Ready: `{ready_count}/{squad_count}`"
            if squad_count > 1
            else timer_line
        )

        # Put Boss HP + HUGE highlighted target word first so your eyes lock onto it immediately
        desc_parts = [
            f"{hp_line}",
            f"**TYPE NOW** — {status_meta}\n> # {obfuscate_word(self.current_word)}",
        ]

        if prev_summary:
            desc_parts.append(prev_summary)

        standings = self.format_live_standings()
        if standings:
            desc_parts.append(standings)

        embed = discord.Embed(
            title=f"[{self.cfg['code']}] {self.cfg['name']}",
            description="\n\n".join(desc_parts),
            color=color,
        )
        sprite_url = get_boss_sprite_url(self.tier_key)
        if sprite_url:
            embed.set_thumbnail(url=sprite_url)
        embed.set_footer(
            text=(
                f"Active Squad: {squad_count} • "
                "Next word drops as soon as everyone types"
            )
        )
        return embed

    def format_round_summary(self) -> str:
        # ANSI terminal-styled combat log (clean monospace with color accents)
        if not self.round_hits:
            lines = ["\u001b[0;37m[LOG] No valid hits landed.\u001b[0m"]
            if self.paste_blocked_count > 0:
                lines.append(
                    f"\u001b[1;31m[SECURITY] {self.paste_blocked_count} copy-paste attempt(s) rejected.\u001b[0m"
                )
            return "```ansi\n" + "\n".join(lines) + "\n```"

        total_dmg = sum(h["damage"] for h in self.round_hits)
        lines = [f"\u001b[1;36mLAST STRIKE  -{total_dmg} HP\u001b[0m"]
        rank_colors = {1: "\u001b[1;33m", 2: "\u001b[1;37m", 3: "\u001b[0;36m"}
        for hit in self.round_hits[:3]:
            tag = {1: "1ST", 2: "2ND", 3: "3RD"}[hit["rank"]]
            c = rank_colors[hit["rank"]]
            lines.append(
                f"{c}[{tag}]\u001b[0m {hit['name']}  "
                f"\u001b[1;32m-{hit['damage']} HP\u001b[0m  "
                f"\u001b[0;37m({hit['elapsed']:.2f}s)\u001b[0m"
            )
        extra = len(self.round_hits) - 3
        if extra > 0:
            extra_dmg = sum(h["damage"] for h in self.round_hits[3:])
            lines.append(
                f"\u001b[0;37m[+] {extra} other unit(s) dealt -{extra_dmg} HP\u001b[0m"
            )
        if self.paste_blocked_count > 0:
            lines.append(
                f"\u001b[1;31m[SECURITY] {self.paste_blocked_count} copy-paste attempt(s) blocked\u001b[0m"
            )
        return "```ansi\n" + "\n".join(lines) + "\n```"

    async def _send_with_sprite(self, **kwargs) -> discord.Message:
        sprite_file, _ = get_boss_sprite(self.tier_key)
        if sprite_file is not None:
            kwargs["file"] = sprite_file
        msg = await self.channel.send(**kwargs)
        self._track_msg(msg)
        return msg

    async def run(
        self,
        skip_countdown: bool = False,
        initiator: discord.Member | None = None,
    ):
        try:
            ping_content = f"<@&{THREAT_ALERTS_ROLE_ID}>" if THREAT_ALERTS_ROLE_ID else None
            status_msg: discord.Message | None = None

            # 1. 20-second registration window (unless skipped by admin test)
            if skip_countdown:
                if initiator:
                    self.registered_units[initiator.id] = initiator.display_name
            else:
                end_ts = int(time.time()) + REGISTRATION_SECONDS
                self.registration_open = True
                reg_view = RegistrationView(self, end_ts)
                status_msg = await self._send_with_sprite(
                    content=ping_content,
                    embed=self.build_registration_embed(end_ts),
                    view=reg_view,
                    allowed_mentions=discord.AllowedMentions(roles=True),
                )
                await asyncio.sleep(REGISTRATION_SECONDS)
                self.registration_open = False
                reg_view.disable_all()
                reg_view.stop()

                if not self.registered_units:
                    await self.finish_retreat(
                        status_msg,
                        reason=f"No units registered during the {REGISTRATION_SECONDS}s interception window.",
                        clear_view=reg_view,
                    )
                    return

                self.apply_squad_scaling()
                try:
                    await status_msg.edit(
                        embed=self.build_registration_embed(end_ts, closed=True),
                        view=reg_view,
                    )
                except discord.HTTPException:
                    pass

            self.prev_summary = None
            last_round_had_hits = True

            # 2. Active boss combat prompts
            while self.round_num < self.cfg["max_rounds"] and self.hp > 0:
                self.round_num += 1
                self.current_word = self.pick_word()
                self.round_hits = []
                self.round_submitted_ids = set()
                self.round_completed_early = False
                self.paste_blocked_count = 0
                self.round_done_event.clear()
                self.round_start_ts = time.monotonic()
                self.round_end_unix = int(time.time()) + self.cfg["round_seconds"]
                self.accepting_input = True

                embed = self.build_round_embed(self.prev_summary)
                if status_msg is None or last_round_had_hits:
                    send_ping = ping_content if (status_msg is None and skip_countdown) else None
                    status_msg = await self._send_with_sprite(
                        content=send_ping,
                        embed=embed,
                        allowed_mentions=discord.AllowedMentions(roles=True),
                    )
                    self.active_msg = status_msg
                else:
                    # Quiet channel: edit in-place instead of posting a new embed
                    try:
                        await status_msg.edit(embed=embed)
                        self.active_msg = status_msg
                    except discord.HTTPException:
                        status_msg = await self._send_with_sprite(embed=embed)
                        self.active_msg = status_msg

                try:
                    await asyncio.wait_for(
                        self.round_done_event.wait(),
                        timeout=self.cfg["round_seconds"],
                    )
                except asyncio.TimeoutError:
                    pass

                self.accepting_input = False

                if self.hp <= 0:
                    await self.finish_victory()
                    return

                # Drop AFK units after 2 consecutive missed prompts so active players aren't stalled
                for uid in list(self.registered_units.keys()):
                    if uid not in self.round_submitted_ids:
                        self.consecutive_misses[uid] = self.consecutive_misses.get(uid, 0) + 1
                        if (
                            self.consecutive_misses[uid] >= AFK_DROP_MISSES
                            and len(self.registered_units) > 1
                        ):
                            self.registered_units.pop(uid, None)

                self.last_turn_damage = sum(h["damage"] for h in self.round_hits)
                self.prev_summary = self.format_round_summary()
                if self.round_hits:
                    self.idle_rounds = 0
                    last_round_had_hits = True
                    if self.round_completed_early:
                        await asyncio.sleep(TURN_TRANSITION_DELAY)
                else:
                    self.idle_rounds += 1
                    last_round_had_hits = False
                    if self.idle_rounds >= self.cfg["idle_retreat_rounds"]:
                        await self.finish_retreat(
                            status_msg,
                            reason="No operator response.",
                        )
                        return

            # Boss escaped after hitting max turns
            await self.finish_retreat(status_msg, reason="Boss escaped past the outer perimeter.")
        finally:
            self.active = False
            self.registration_open = False
            self.accepting_input = False
            self.active_msg = None

    async def finish_retreat(
        self,
        status_msg: discord.Message | None,
        reason: str,
        clear_view: discord.ui.View | None = None,
    ):
        hp_bar, pct = make_hp_bar(self.hp, self.max_hp)
        embed = discord.Embed(
            title=f"💨 [BOSS ESCAPED] {self.cfg['name']}",
            description=(
                f"{reason}\n\n"
                f"**Remaining HP**\n"
                f"{hp_bar} **{self.hp}/{self.max_hp} HP** `({pct}%)`\n\n"
                "No bounty XP awarded."
            ),
            color=discord.Color.dark_grey(),
        )
        sprite_url = get_boss_sprite_url(self.tier_key)
        if sprite_url:
            embed.set_thumbnail(url=sprite_url)
        embed.set_footer(text="CASI sensors returning to standby • Cleared on next boss spawn.")

        if status_msg and not self.participants:
            try:
                await status_msg.edit(embed=embed, view=clear_view)
                return
            except discord.HTTPException:
                pass
        await self._send_with_sprite(embed=embed)

    async def finish_victory(self):
        data = load_combat_data()

        # Rank participants by total damage dealt (tiebreak by hit count)
        ranked_by_dmg = sorted(
            self.participants.items(),
            key=lambda item: (item[1]["damage"], item[1]["words"]),
            reverse=True,
        )
        top3_xp_table = self.cfg["top3_damage_xp"]
        top3_rank_by_uid: dict[int, int] = {}
        top3_bonus_by_uid: dict[int, int] = {}
        for idx, (uid, _) in enumerate(ranked_by_dmg[:3]):
            top3_rank_by_uid[uid] = idx + 1
            top3_bonus_by_uid[uid] = top3_xp_table[idx]

        consolation_xp = self.cfg["consolation_xp"]
        last_hit_xp = self.cfg["last_hit_xp"]

        payout_rows = []
        rank_ups = []

        for uid, fstat in self.participants.items():
            player = get_player(data, uid, fstat["name"])
            old_rank, _, _, _ = get_rank_info(player["xp"])

            is_first_today, streak = update_streak_on_kill(player)
            dmg_rank = top3_rank_by_uid.get(uid)
            dmg_bonus_xp = top3_bonus_by_uid.get(uid, 0)
            is_finisher = uid == self.last_hitter_id

            raw_xp = consolation_xp + dmg_bonus_xp
            if is_finisher:
                raw_xp += last_hit_xp

            # Streak multiplier: +5% per day up to +25% (starts at day 2)
            streak_bonus_pct = min(25, max(0, (streak - 1) * 5))
            first_hit_pct = 50 if is_first_today else 0
            total_mult = 1.0 + (streak_bonus_pct + first_hit_pct) / 100.0
            final_xp = round(raw_xp * total_mult)

            player["xp"] += final_xp
            player["daily_xp"] += final_xp
            player["kills"] += 1
            player["daily_kills"] += 1
            player["words_typed"] += fstat["words"]
            player["total_damage"] += fstat["damage"]
            player["best_hit"] = max(player["best_hit"], fstat["best_hit"])
            if dmg_rank == 1:
                player["mvps"] += 1
            if dmg_rank is not None:
                player["top3_hits"] += 1
            if is_finisher:
                player["last_hits"] += 1

            new_rank, _, _, _ = get_rank_info(player["xp"])
            if new_rank != old_rank:
                rank_ups.append(f"**{fstat['name']}** promoted to `{new_rank}`")

            tags = []
            if dmg_rank is not None:
                tags.append(f"#{dmg_rank} DMG")
            if is_finisher:
                tags.append("LAST HIT")
            if is_first_today:
                tags.append("1ST HIT +50%")
            if streak_bonus_pct > 0:
                tags.append(f"STREAK {streak}D +{streak_bonus_pct}%")

            payout_rows.append(
                {
                    "name": fstat["name"],
                    "xp": final_xp,
                    "words": fstat["words"],
                    "damage": fstat["damage"],
                    "best_hit": fstat["best_hit"],
                    "tags": tags,
                }
            )

        save_combat_data(data)

        if self.channel.guild:
            await sync_server_titles(self.channel.guild)

        payout_rows.sort(key=lambda r: (r["damage"], r["xp"]), reverse=True)

        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        top3_parts = [
            f"{medals[idx]} {p['name']} (`{p['damage']} DMG` • `+{top3_xp_table[idx - 1]} XP`)"
            for idx, (_, p) in enumerate(ranked_by_dmg[:3], start=1)
        ]
        top_damage_text = " • ".join(top3_parts)

        finisher_name = (
            self.participants[self.last_hitter_id]["name"]
            if self.last_hitter_id in self.participants
            else "Unknown"
        )

        lines = []
        for idx, row in enumerate(payout_rows[:10], start=1):
            prefix = medals.get(idx, "•")
            tag_str = f" `[{ ' | '.join(row['tags']) }]`" if row["tags"] else ""
            lines.append(
                f"{prefix} **{row['name']}** — **+{row['xp']} XP** "
                f"(**{row['damage']} DMG** • {row['words']} hit(s) • best {row['best_hit']} DMG){tag_str}"
            )
        if len(payout_rows) > 10:
            lines.append(f"*...and {len(payout_rows) - 10} more player(s) received participation XP.*")

        empty_bar, _ = make_hp_bar(0, self.max_hp)
        embed = discord.Embed(
            title=f"💀 [BOSS DEFEATED] {self.cfg['name']}",
            description=(
                f"**Boss HP**\n"
                f"{empty_bar} **0/{self.max_hp} HP** `(0%)`\n\n"
                f"🏆 **Most Damage:** {top_damage_text}\n"
                f"⚡ **Last Hit:** {finisher_name} (`+{last_hit_xp} XP`)\n"
                f"🎁 **Participation Base:** `+{consolation_xp} XP`"
            ),
            color=discord.Color.green(),
        )
        embed.add_field(name="📊 Combat Payouts", value="\n".join(lines), inline=False)

        if rank_ups:
            embed.add_field(
                name="⬆️ Rank Promotions",
                value="\n".join(rank_ups),
                inline=False,
            )

        sprite_url = get_boss_sprite_url(self.tier_key)
        if sprite_url:
            embed.set_thumbnail(url=sprite_url)

        embed.set_footer(text="Click below to inspect your stats or switch leaderboards privately.")
        await self._send_with_sprite(embed=embed, view=PostFightView())


def pick_random_tier() -> str:
    keys = list(MOB_TIERS.keys())
    weights = [MOB_TIERS[k]["weight"] for k in keys]
    return random.choices(keys, weights=weights, k=1)[0]


# ==========================================
# BOT SETUP
# ==========================================
class GameBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True  # Required to read typed words in the game channel
        super().__init__(command_prefix="!", intents=intents)

        self.active_encounter: MobEncounter | None = None
        self.encounter_lock = asyncio.Lock()
        self.spawner_task: asyncio.Task | None = None
        self.previous_fight_msg_ids: list[int] = load_last_fight_msg_ids()

    @staticmethod
    async def _clear_fight_messages(channel: discord.TextChannel, msg_ids: list[int]):
        if not msg_ids:
            return
        # Deduplicate while preserving order
        unique_ids = list(dict.fromkeys(msg_ids))
        for i in range(0, len(unique_ids), 100):
            chunk = unique_ids[i : i + 100]
            if len(chunk) >= 2:
                try:
                    await channel.delete_messages([discord.Object(id=mid) for mid in chunk])
                    continue
                except (discord.HTTPException, discord.Forbidden, AttributeError):
                    pass
            for mid in chunk:
                try:
                    await channel.get_partial_message(mid).delete()
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass

    async def setup_hook(self):
        self.add_view(RoleView())
        self.add_view(PostFightView())
        if not daily_title_reset.is_running():
            daily_title_reset.start()
        if self.spawner_task is None or self.spawner_task.done():
            self.spawner_task = asyncio.create_task(self.auto_spawn_loop())
        await self.tree.sync()

    async def on_ready(self):
        print(f"Logged in as {self.user} (ID: {self.user.id})")

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        enc = self.active_encounter
        if enc and enc.active and message.channel.id == enc.channel.id:
            await enc.handle_message(message)

    async def start_encounter(
        self,
        channel: discord.TextChannel,
        tier_key: str | None = None,
        skip_countdown: bool = False,
        initiator: discord.Member | None = None,
    ) -> tuple[bool, str]:
        async with self.encounter_lock:
            if self.active_encounter and self.active_encounter.active:
                return False, "A threat encounter is already active in this channel."

            # Clear the entire previous fight right as a new boss spawns
            old_ids = list(self.previous_fight_msg_ids)
            self.previous_fight_msg_ids = []
            save_last_fight_msg_ids([])

            chosen_tier = tier_key or pick_random_tier()
            encounter = MobEncounter(channel, chosen_tier)
            self.active_encounter = encounter
            self.previous_fight_msg_ids = encounter.encounter_msg_ids

        async def _runner():
            try:
                if old_ids:
                    await self._clear_fight_messages(channel, old_ids)
                await encounter.run(skip_countdown=skip_countdown, initiator=initiator)
            finally:
                if self.active_encounter is encounter:
                    self.active_encounter = None

        asyncio.create_task(_runner())
        return True, chosen_tier

    async def auto_spawn_loop(self):
        await self.wait_until_ready()
        while not self.is_closed():
            wait_seconds = random.randint(SPAWN_MIN_SECONDS, SPAWN_MAX_SECONDS)
            await asyncio.sleep(wait_seconds)
            if not PUZZLE_CHANNEL_ID:
                continue
            channel = self.get_channel(PUZZLE_CHANNEL_ID)
            if isinstance(channel, discord.TextChannel):
                await self.start_encounter(channel)


bot = GameBot()


@tasks.loop(time=datetime.time(hour=0, minute=1))  # Runs daily at 00:01
async def daily_title_reset():
    for guild in bot.guilds:
        await sync_server_titles(guild)


# ==========================================
# 1. CUSTOM WELCOME MESSAGE
# ==========================================
@bot.event
async def on_member_join(member: discord.Member):
    if not WELCOME_CHANNEL_ID:
        return
    channel = member.guild.get_channel(WELCOME_CHANNEL_ID)
    if not channel:
        return

    embed = discord.Embed(
        title=f"👋 Welcome to {member.guild.name}",
        description=(
            f"Hey {member.mention}, glad you made it.\n\n"
            "📜 Check out the rules channel to get oriented.\n"
            "🔔 Grab your ping roles so you don't miss devlogs, playtests, or threat alerts."
        ),
        color=discord.Color.blurple(),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=f"Member #{member.guild.member_count}")

    await channel.send(embed=embed)


# ==========================================
# 2. STYLED RULES EMBED COMMAND
# ==========================================
@bot.tree.command(name="post_rules", description="Post the styled server rules embed")
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def post_rules(interaction: discord.Interaction):
    if interaction.channel_id != RULES_CHANNEL_ID:
        await interaction.response.send_message(
            f"This command can only be used in <#{RULES_CHANNEL_ID}>.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title="📜 Server Rules",
        description="Welcome to the community. Follow these to keep things fun for everyone:",
        color=discord.Color.gold(),
    )
    embed.add_field(
        name="1. 🤝 Be Respectful",
        value="No harassment, hate speech, or personal attacks.",
        inline=False,
    )
    embed.add_field(
        name="2. 📌 Keep Channels On-Topic",
        value="Post bug reports and suggestions in their dedicated channels.",
        inline=False,
    )
    embed.add_field(
        name="3. 🚫 No Spam or Self-Promo",
        value="Don't drop unsolicited links or Discord invites.",
        inline=False,
    )
    embed.set_footer(text="Follow Discord's Terms of Service and Community Guidelines.")

    await interaction.channel.send(embed=embed)
    await interaction.response.send_message("Rules posted!", ephemeral=True)


# ==========================================
# 3. BUTTON-BASED ROLE MENU COMMAND
# ==========================================
@bot.tree.command(name="post_roles", description="Post the self-assignable role menu")
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def post_roles(interaction: discord.Interaction):
    if interaction.channel_id != RULES_CHANNEL_ID:
        await interaction.response.send_message(
            f"This command can only be used in <#{RULES_CHANNEL_ID}>.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title="🔔 Choose Your Roles",
        description="Click a button below to toggle your notification roles.",
        color=discord.Color.teal(),
    )
    await interaction.channel.send(embed=embed, view=RoleView())
    await interaction.response.send_message("Role menu posted!", ephemeral=True)


# ==========================================
# 4. THREAT INTERCEPTION COMMANDS
# ==========================================
@bot.tree.command(name="spawn_mob", description="[Admin] Spawn a threat encounter immediately for testing")
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(
    tier="Mob tier to spawn (leave empty for random)",
    skip_countdown="Skip the 20s Join Fight registration window and start combat solo immediately",
)
@app_commands.choices(
    tier=[
        app_commands.Choice(name="Random", value="random"),
        app_commands.Choice(name="Class-I: Rogue Drone", value="drone"),
        app_commands.Choice(name="Class-II: Dune Stalker", value="stalker"),
        app_commands.Choice(name="Class-III: Corrupted Siege Core (Boss)", value="siege"),
    ]
)
async def spawn_mob(
    interaction: discord.Interaction,
    tier: app_commands.Choice[str] | None = None,
    skip_countdown: bool = False,
):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"Threats can only be spawned in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    tier_key = None if (tier is None or tier.value == "random") else tier.value
    started, info = await bot.start_encounter(
        interaction.channel,
        tier_key=tier_key,
        skip_countdown=skip_countdown,
        initiator=interaction.user,
    )
    if not started:
        await interaction.response.send_message(info, ephemeral=True)
        return

    mob_name = MOB_TIERS[info]["name"]
    await interaction.response.send_message(
        f"🚨 Spawn initiated: **{mob_name}** (`{info}`).", ephemeral=True
    )


@bot.tree.command(name="leaderboard", description="View top Albetri operators by XP or total damage")
@app_commands.describe(scope="Choose which ranking to view")
@app_commands.choices(
    scope=[
        app_commands.Choice(name="All-Time XP", value="alltime"),
        app_commands.Choice(name="Daily XP", value="daily"),
        app_commands.Choice(name="Most Damage", value="damage"),
    ]
)
async def leaderboard(
    interaction: discord.Interaction,
    scope: app_commands.Choice[str] | None = None,
):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"The leaderboard can only be viewed in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    mode = scope.value if scope else "alltime"
    embed = build_leaderboard_embed(mode, load_combat_data())
    await interaction.response.send_message(embed=embed, view=LeaderboardView(mode))


@bot.tree.command(name="stats", description="Inspect an operator's XP, rank, streak, and combat records")
@app_commands.describe(player="The operator to inspect (leave empty for your own stats)")
async def stats(interaction: discord.Interaction, player: discord.Member | None = None):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"Operator stats can only be checked in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    target = player or interaction.user
    embed = build_stats_embed(target, load_combat_data())
    if not embed:
        await interaction.response.send_message(
            f"**{target.display_name}** has no combat records yet.", ephemeral=True
        )
        return

    await interaction.response.send_message(embed=embed)


# ==========================================
# 5. GAME GUIDE & HELP COMMANDS
# ==========================================
def build_game_guide_embed() -> discord.Embed:
    embed = discord.Embed(
        title="How to Play — Boss Typing Game",
        description=(
            "A boss spawns randomly in this channel every **5–10 minutes**. "
            "Work together to drop its HP bar to `0` by typing the shown words — and race for bonus XP."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="How a Fight Works",
        value=(
            f"1. **Join the Fight ({REGISTRATION_SECONDS}s):** Click **Join Fight** before the countdown ends (boss HP scales with squad size).\n"
            "2. **Type the Word:** Type the displayed word or phrase in chat to damage the boss and drain its life bar.\n"
            "3. **Type Faster, Deal More Damage:** The faster you type, the more damage you deal.\n"
            "4. **Instant Next Word:** A new word appears right away once every registered player has typed it (or when the timer runs out) — solo players flow continuously.\n"
            "5. **No Copy-Paste:** Copy-pasted words are automatically rejected."
        ),
        inline=False,
    )
    embed.add_field(
        name="Rewards & XP",
        value=(
            "• **Participation XP:** Everyone who lands at least 1 valid word gets base XP when the boss is defeated.\n"
            "• **Top Damage & Last Hit:** Bonus XP for the 3 players dealing the most damage and for the one landing the killing blow.\n"
            "• **Daily Bonuses:** **+50% XP** on your first hit each day, plus up to **+25% XP** for playing on consecutive days.\n"
            "• **Ranks & Live Roles:** Earn XP to rank up and compete for live roles (**Daily XP #1**, **All-Time XP #1**, **Most Damage #1**)."
        ),
        inline=False,
    )
    embed.add_field(
        name="Commands",
        value=(
            "• **`/leaderboard [scope]`** — View All-Time XP, Daily XP, or Most Damage rankings.\n"
            "• **`/stats [player]`** — Check XP, rank, daily streak, and personal records.\n"
            "• **`/help`** — Show this guide."
        ),
        inline=False,
    )
    embed.set_footer(text="Want a ping when a boss spawns? Grab the Threat Alerts role in the rules channel.")
    return embed


@bot.tree.command(name="post_guide", description="[Admin] Post the pinned Threat Interception guide")
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def post_guide(interaction: discord.Interaction):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"This command can only be used in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    await interaction.channel.send(embed=build_game_guide_embed())
    await interaction.response.send_message("Game guide posted! Remember to pin it.", ephemeral=True)


@bot.tree.command(name="help", description="View the Threat Interception rules and commands")
async def help_command(interaction: discord.Interaction):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"Game commands can only be used in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    await interaction.response.send_message(embed=build_game_guide_embed(), ephemeral=True)


@bot.tree.command(name="clear", description="Bulk-delete recent messages in this channel (max 100)")
@app_commands.describe(amount="Number of recent messages to delete (1–100)")
@app_commands.checks.has_permissions(manage_messages=True)
async def clear(interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100] = 100):
    await interaction.response.defer(ephemeral=True)
    # Skips pinned messages (like your field manual) and ignores messages >14 days old
    deleted = await interaction.channel.purge(limit=amount, check=lambda m: not m.pinned, bulk=True)
    await interaction.followup.send(f"🧹 Cleared **{len(deleted)}** messages (pinned messages kept).", ephemeral=True)

bot.run(BOT_TOKEN)
