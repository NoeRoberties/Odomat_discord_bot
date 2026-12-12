from datetime import date
import os

import discord

from casi import config
from casi.avatar import (
    MODULES,
    ChestView,
    available_xp,
    build_chest_menu_embed,
    get_equipped,
    get_equipped_colors,
    get_owned_modules,
    render_avatar_file,
)
from casi.storage import effective_streak, load_combat_data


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
        for label, (role_id, style) in config.SELF_ROLES.items():
            self.add_item(RoleButton(label, role_id, style))


# ==========================================
# EMBED BUILDERS & INTERACTIVE VIEWS
# ==========================================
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
        footer = "Total damage applied across all threat fights."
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
                rank_title, _, _, _ = config.get_rank_info(e["xp"])
                short_rank = rank_title.split("//")[-1].strip()
                lines.append(
                    f"{medals.get(i, f'`#{i:02d}`')} **{e['name']}** — **{e['xp']:,} XP** "
                    f"`[{short_rank}]` *(Kills: {e.get('kills', 0)} • Top DMG: {e.get('mvps', 0)})*"
                )
            desc = "\n".join(lines)

    embed = discord.Embed(title=title, description=desc, color=discord.Color.gold())
    embed.set_footer(text=footer)
    return embed


def build_stats_embed(
    target: discord.abc.User,
    data: dict,
) -> tuple[discord.Embed, discord.File] | None:
    uid = str(target.id)
    if uid not in data:
        return None

    p = data[uid]
    xp = p.get("xp", 0)
    avail = available_xp(p)
    owned_count = len(get_owned_modules(p))
    equipped = get_equipped(p)
    colors = get_equipped_colors(p)
    rank_title, next_thresh, next_title, cur_thresh = config.get_rank_info(xp)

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

    avatar_file, avatar_url = render_avatar_file(equipped, colors, prefix="stats")

    embed = discord.Embed(
        title=f"🤖 Operator Diagnostics — {target.display_name}",
        description=f"**Clearance:** `{rank_title}`\n{rank_progress}",
        color=discord.Color.blurple(),
    )
    embed.set_thumbnail(url=avatar_url)

    embed.add_field(
        name="✨ Experience & Streak",
        value=(
            f"**All-Time XP:** {xp:,} *(Available for Chests: {avail:,} XP)*\n"
            f"**Today:** {daily_xp:,} XP *(Kills: {daily_kills})*\n"
            f"🔥 **Daily Streak:** {cur_streak} day(s) *(Best: {p.get('best_streak', 0)}d • Bonus: +{streak_pct}%)*\n"
            f"📦 **Modules Unlocked:** {owned_count}/{len(MODULES)}"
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
            f"**First Hits:** {p.get('first_hits', 0)}"
        ),
        inline=True,
    )

    badges = p.get("badges", [])
    badge_text = " ".join(f"`{b}`" for b in badges) if badges else "*None earned yet*"
    embed.add_field(name="🎖️ Earned Titles", value=badge_text, inline=False)
    return embed, avatar_file


def build_game_guide_embed() -> discord.Embed:
    embed = discord.Embed(
        title="How to Play — Threat Interception",
        description=(
            "A threat spawns randomly in this channel every **5–10 minutes**. "
            "Work together to drop its HP bar to `0` by typing the shown words — and race for bonus XP."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="How a Fight Works",
        value=(
            f"1. **Join the Fight ({config.REGISTRATION_SECONDS}s):** Click **Join Fight** before the countdown ends (threat HP scales with squad size).\n"
            "2. **Type the Word:** Type the displayed word or phrase in chat to damage the threat and drain its life bar.\n"
            "3. **Type Faster, Deal More Damage:** The faster you type, the more damage you deal.\n"
            "4. **Instant Next Word:** A new word appears right away once every registered player has typed it (or when the timer runs out) — solo players flow continuously.\n"
            "5. **No Copy-Paste:** Copy-pasted words are automatically rejected."
        ),
        inline=False,
    )
    embed.add_field(
        name="Rewards & Custom Avatars",
        value=(
            "• **Participation XP:** Everyone who lands at least 1 valid word gets base XP when the threat is defeated.\n"
            "• **Top Damage & First Hit:** Bonus XP for the 3 players dealing the most damage and for the one landing the first hit.\n"
            "• **Daily Bonuses:** **+50% XP** on your first fight each day, plus up to **+25% XP** for playing on consecutive days.\n"
            "• **Module Chests, Paint & Avatar:** Spend earned XP on `/chest` to unlock robot parts and in `/garage` (**Paint Shop**) to buy pastel body paints and custom energy/visor colors (spending never lowers your leaderboard rank!). Flex your custom robot in any channel with `/avatar`.\n"
            "• **Ranks & Live Roles:** Earn XP to rank up and compete for live roles (**Daily XP #1**, **All-Time XP #1**, **Most Damage #1**)."
        ),
        inline=False,
    )
    embed.add_field(
        name="Commands",
        value=(
            "• **`/avatar [player]`** — Show off your custom robot avatar in **any channel**.\n"
            "• **`/chest`** — Spend earned XP to open module chests.\n"
            "• **`/garage`** — Equip unlocked modules and buy/equip custom body & energy colors.\n"
            "• **`/leaderboard [scope]`** — View All-Time XP, Daily XP, or Most Damage rankings.\n"
            "• **`/stats [player]`** — Check XP, rank, daily streak, and personal records.\n"
            "• **`/help`** — Show this guide."
        ),
        inline=False,
    )
    embed.set_footer(text="Want a ping when a threat spawns? Grab the Threat Alerts role in the rules channel.")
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
        embed = build_leaderboard_embed("alltime", load_combat_data())
        await interaction.response.send_message(
            embed=embed,
            view=LeaderboardView("alltime"),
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
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
