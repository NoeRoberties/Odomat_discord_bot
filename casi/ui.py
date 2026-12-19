import os

import discord

from casi import config
from casi.emojis import tier_emoji
from casi.avatar import (
    MODULES,
    ChestView,
    build_chest_menu_embed,
    format_tokens_line,
    format_unit_stats_line,
    get_chest_tokens,
    get_equipped,
    get_equipped_colors,
    get_owned_modules,
    get_player_combat_stats,
    render_avatar_file,
)
from casi.rankings import ranked_players, threats_vanquished, total_threats
from casi.storage import get_money, load_combat_data


def make_bar(current: int, maximum: int, length: int = 14) -> str:
    if maximum <= 0:
        return "[" + "░" * length + "]"
    ratio = max(0.0, min(1.0, current / maximum))
    filled = round(ratio * length)
    return "[" + ("█" * filled) + ("░" * (length - filled)) + "]"


def make_hp_bar(current: int, maximum: int, length: int = 12) -> tuple[str, int]:
    """Returns a color-coded visual threat life bar and integer HP percentage."""
    if maximum <= 0 or current <= 0:
        return "⬛" * length, 0
    ratio = max(0.0, min(1.0, current / maximum))
    pct = max(1, round(ratio * 100))
    filled = max(1, round(ratio * length))
    fill_block = "🟩" if pct > 50 else ("🟧" if pct > 25 else "🟥")
    return (fill_block * filled) + ("⬛" * (length - filled)), pct


def obfuscate_word(word: str) -> str:
    """Insert zero-width spaces between characters to block copy-paste."""
    return config.ZERO_WIDTH.join(word)


def get_threat_sprite(mob_key: str) -> tuple[discord.File | None, str | None]:
    """Load local pixel-art sprite from assets/<mob_key>.(png|gif|webp) if present."""
    for ext in ("png", "gif", "webp"):
        fname = f"{mob_key}.{ext}"
        path = os.path.join(config.ASSETS_DIR, fname)
        if os.path.isfile(path):
            return discord.File(path, filename=fname), f"attachment://{fname}"
    return None, None


def get_threat_sprite_url(mob_key: str) -> str | None:
    """Return attachment:// URL if a sprite file exists for this threat."""
    for ext in ("png", "gif", "webp"):
        fname = f"{mob_key}.{ext}"
        if os.path.isfile(os.path.join(config.ASSETS_DIR, fname)):
            return f"attachment://{fname}"
    return None


def get_tier_icon(tier_key: str) -> tuple[discord.File | None, str | None]:
    """Load geometric tier badge from assets/tiers/tier_<tier>.png if present."""
    fname = f"tier_{tier_key.lower()}.png"
    path = os.path.join(config.ASSETS_DIR, "tiers", fname)
    if os.path.isfile(path):
        return discord.File(path, filename=fname), f"attachment://{fname}"
    return None, None


def get_tier_icon_url(tier_key: str) -> str | None:
    """Return attachment:// URL if a tier icon exists for this tier."""
    fname = f"tier_{tier_key.lower()}.png"
    path = os.path.join(config.ASSETS_DIR, "tiers", fname)
    if os.path.isfile(path):
        return f"attachment://{fname}"
    return None


# ==========================================
# EMBED BUILDERS & INTERACTIVE VIEWS
# ==========================================
def build_leaderboard_embed(mode: str, data: dict) -> discord.Embed:
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    ranked = ranked_players(data, mode)[:10]

    if mode == "modules":
        title = "📦 Modules Leaderboard"
        empty = "*Nobody has opened a chest yet.*"
        total = len(MODULES)
        line = lambda p, score: f"**{score}/{total}** modules" + (" ✅" if score == total else "")
    elif mode == "threats":
        title = "🗂️ Threats Leaderboard"
        empty = "*No threat defeated yet.*"
        total = total_threats()
        line = lambda p, score: f"**{score}/{total}** threats" + (" ✅" if score == total else "")
    else:
        mode = "xp"
        title = "🏆 XP Leaderboard"
        empty = "*No combat records logged yet.*"
        line = lambda p, score: (
            f"`{config.get_rank_info(score)[0].replace(' // ', ' · ')}` • **{score:,} XP**"
        )

    if ranked:
        desc = "\n".join(
            f"{medals.get(i, f'`#{i:02d}`')} **{p['name']}** — {line(p, score)}"
            for i, (_, p, score) in enumerate(ranked, start=1)
        )
    else:
        desc = empty

    return discord.Embed(title=title, description=desc, color=discord.Color.gold())


def build_index_embed(target: discord.abc.User, data: dict) -> discord.Embed:
    """Every threat by tier: the ones this player has helped defeat, the rest hidden.
    Built as one description so the tier icons (custom emojis) render."""
    p = data.get(str(target.id), {})
    defeated = p.get("threats_defeated", {})
    blocks = [f"**{threats_vanquished(p)}/{total_threats()}** threats vanquished"]
    for tier_key, tier in config.THREAT_TIERS.items():
        if not tier["mobs"]:
            continue
        found = sum(1 for k in tier["mobs"] if k in defeated)
        lines = [f"{tier_emoji(tier_key)} **{tier['label']}** ({found}/{len(tier['mobs'])})"]
        lines += [
            f"✅ {mob['name']} `×{defeated[mob_key]}`" if mob_key in defeated else "🔒 `???`"
            for mob_key, mob in tier["mobs"].items()
        ]
        blocks.append("\n".join(lines))
    return discord.Embed(
        title=f"🗂️ Threat Index — {target.display_name}",
        description="\n\n".join(blocks),
        color=discord.Color.dark_teal(),
    )


def build_stats_embed(
    target: discord.abc.User,
    data: dict,
) -> tuple[discord.Embed, discord.File] | None:
    uid = str(target.id)
    if uid not in data:
        return None

    p = data[uid]
    xp = p.get("xp", 0)
    money = get_money(p)
    owned_count = len(get_owned_modules(p))
    equipped = get_equipped(p)
    colors = get_equipped_colors(p)
    rank_title, next_thresh, next_title, cur_thresh = config.get_rank_info(xp)

    if next_thresh is not None:
        prog_bar = make_bar(xp - cur_thresh, next_thresh - cur_thresh, length=12)
        rank_progress = f"`{prog_bar}` {xp:,} / {next_thresh:,} XP to **{next_title}**"
    else:
        rank_progress = f"`{make_bar(1, 1, length=12)}` **MAX CLEARANCE REACHED** ({xp:,} XP)"

    avatar_file, avatar_url = render_avatar_file(equipped, colors, prefix="stats")

    embed = discord.Embed(
        title=f"🤖 Operator Diagnostics — {target.display_name}",
        description=f"**Clearance:** `{rank_title}`\n{rank_progress}",
        color=discord.Color.blurple(),
    )
    embed.set_thumbnail(url=avatar_url)

    tokens = get_chest_tokens(p)
    token_line = (
        f"\n🎁 **Free Tokens:** {format_tokens_line(tokens)}"
        if (tokens["supply"] > 0 or tokens["vault"] > 0)
        else ""
    )

    embed.add_field(
        name=config.ZERO_WIDTH,  # Invisible title: Discord requires every field to have one
        value=(
            f"{config.CURRENCY_EMOJI} **{config.CURRENCY_NAME}:** {money:,}{token_line}\n"
            f"📦 **Modules Unlocked:** {owned_count}/{len(MODULES)}\n"
            f"🗂️ **Threats Vanquished:** {threats_vanquished(p)}/{total_threats()}\n"
            f"⚡ **Unit Stats:** {format_unit_stats_line(get_player_combat_stats(p))}"
        ),
        inline=False,
    )
    embed.add_field(
        name="⚔️ Combat Metrics",
        value=(
            f"**Threats Defeated:** {p.get('kills', 0)}\n"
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
    return embed, avatar_file


def build_game_guide_embed() -> discord.Embed:
    spawn_min = config.SPAWN_MIN_SECONDS // 60
    spawn_max = config.SPAWN_MAX_SECONDS // 60
    drop_min_h = config.DROP_MIN_SECONDS // 3600
    drop_max_h = config.DROP_MAX_SECONDS // 7200
    tiers_line = " · ".join(
        f"{tier_emoji(key)} **{key}**" for key in config.THREAT_TIERS
    )
    money = f"{config.CURRENCY_EMOJI} **{config.CURRENCY_NAME}**"

    embed = discord.Embed(
        title="⚔️ THREAT INTERCEPTION",
        description=(
            f"Threats spawn **{spawn_min}–{spawn_max} min** after each fight.\n"
            "**Type fast. Upgrade your unit. Claim drops.**"
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="🎯 Combat",
        value=(
            f"**1.** 🚨 Threat spotted → hit **Join Fight** within **{config.REGISTRATION_SECONDS}s**\n"
            "**2.** ⌨️ Type the word on screen. Faster = more damage\n"
            "**3.** 💀 Drop its HP to 0 before it escapes\n"
            "-# Copy-paste is blocked. Only registered players can hit."
        ),
        inline=False,
    )
    embed.add_field(
        name="⚠️ Threats",
        value=(
            f"{tiers_line}\n"
            "Higher tier = tougher threat, bigger XP & Scrap.\n"
            "-# Threat identity stays hidden until registration closes."
        ),
        inline=False,
    )
    embed.add_field(
        name="💰 Loot, Drops & Chests",
        value=(
            f"✨ **XP** → ranks up your unit · {money} → chests & paints\n"
            f"🪂 **Airdrops** spawn every **{drop_min_h}–{drop_max_h}h** — first to click wins Scrap or a **Free Chest Token**\n"
            "🎟️ **Chest Tokens** stack and are used automatically before Scrap in `/chest`\n"
            "👑 **#1** in XP (**Veteran**), Modules (**Collector**) & Threats (**Berserker**) holds a live role"
        ),
        inline=False,
    )
    embed.add_field(
        name="⚡ Unit Progression & Stats",
        value=(
            "**Leveling up** boosts **⚔️ Damage**, **💥 Crit Chance** (`1.5×`), and **🔩 Earning** (XP & Scrap).\n"
            "Equipping **Modules** in `/garage` adds stat bonuses scaled by rarity (`Common` → `Legendary`)."
        ),
        inline=False,
    )
    embed.add_field(
        name="🛠️ Commands",
        value=(
            "`/daily` once-a-day Scrap & rare Chest Token drop\n"
            f"`/chest` open module chests with free tokens or {config.CURRENCY_NAME}\n"
            "`/garage` equip modules (stats) & customize paint colors\n"
            "`/avatar` flex your robot & stats (any channel)\n"
            "`/index` · `/stats` · `/leaderboard` · `/help`"
        ),
        inline=False,
    )
    return embed


class LeaderboardView(discord.ui.View):
    TABS = [
        ("XP", "xp"),
        ("Modules", "modules"),
        ("Threats", "threats"),
    ]

    def __init__(self, current_mode: str = "xp"):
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
    """Persistent quick-action buttons attached to threat defeat reports."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="My Stats",
        style=discord.ButtonStyle.secondary,
        custom_id="postfight:my_stats",
    )
    async def my_stats_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        result = build_stats_embed(interaction.user, load_combat_data())
        if not result:
            await interaction.response.send_message(
                f"**{interaction.user.display_name}** has no combat records yet.",
                ephemeral=True,
            )
            return
        embed, avatar_file = result
        await interaction.response.send_message(embed=embed, file=avatar_file, ephemeral=True)

    @discord.ui.button(
        label="Leaderboard",
        style=discord.ButtonStyle.secondary,
        custom_id="postfight:leaderboard",
    )
    async def leaderboard_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = build_leaderboard_embed("xp", load_combat_data())
        await interaction.response.send_message(
            embed=embed,
            view=LeaderboardView("xp"),
            ephemeral=True,
        )

    @discord.ui.button(
        label="Open Chest",
        style=discord.ButtonStyle.primary,
        custom_id="postfight:chest",
    )
    async def chest_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = load_combat_data()
        player = data.get(str(interaction.user.id))
        embed = build_chest_menu_embed(interaction.user, player)
        view = ChestView(interaction.user.id, interaction.user.display_name)
        await interaction.response.send_message(embed=embed, view=view)
