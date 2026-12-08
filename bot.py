import discord
from discord import app_commands
from discord.ext import commands
import json
import random
import time
import os
from dotenv import load_dotenv
from datetime import date

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
WELCOME_CHANNEL_ID = int(os.getenv("WELCOME_CHANNEL_ID"))
RULES_CHANNEL_ID = int(os.getenv("RULES_CHANNEL_ID"))
PUZZLE_CHANNEL_ID = int(os.getenv("PUZZLE_CHANNEL_ID"))

SELF_ROLES = {
    "Official News": (int(os.getenv("OFFICIAL_NEWS")), discord.ButtonStyle.primary, "📢"),
    "Patch Notes": (int(os.getenv("PATCH_NOTES")), discord.ButtonStyle.success, "🛠️"),
    "Polls": (int(os.getenv("POLLS")), discord.ButtonStyle.secondary, "📊"),
    "Playtest Alerts": (int(os.getenv("PLAYTEST_ALERTS")), discord.ButtonStyle.danger, "🎮"),
}

DATA_FILE = "dive_data.json"
COOLDOWN_SECONDS = 3600  # 1 hour
# Set to False once you finish testing so players only get 1 expedition per hour
TEST_MODE = True


# ==========================================
# PERSISTENT ROLE BUTTONS
# ==========================================
class RoleButton(discord.ui.Button):
    def __init__(self, label: str, role_id: int, style: discord.ButtonStyle, emoji: str):
        super().__init__(
            label=label,
            style=style,
            emoji=emoji,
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
                f"Removed **{role.name}**.", ephemeral=True
            )
        else:
            await interaction.user.add_roles(role)
            await interaction.response.send_message(
                f"Added **{role.name}**!", ephemeral=True
            )


class RoleView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for label, (role_id, style, emoji) in SELF_ROLES.items():
            self.add_item(RoleButton(label, role_id, style, emoji))


# ==========================================
# BOT SETUP
# ==========================================
class GameBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        self.add_view(RoleView())
        await self.tree.sync()

    async def on_ready(self):
        print(f"Logged in as {self.user} (ID: {self.user.id})")


bot = GameBot()


# ==========================================
# 1. CUSTOM WELCOME MESSAGE
# ==========================================
@bot.event
async def on_member_join(member: discord.Member):
    channel = member.guild.get_channel(WELCOME_CHANNEL_ID)
    if not channel:
        return

    embed = discord.Embed(
        title=f"Welcome to {member.guild.name}!",
        description=(
            f"Hey {member.mention}, glad you made it.\n\n"
            "• Check out the rules channel to get oriented.\n"
            "• Grab your ping roles so you don't miss devlogs or playtests."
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
        name="1. Be Respectful",
        value="No harassment, hate speech, or personal attacks.",
        inline=False,
    )
    embed.add_field(
        name="2. Keep Channels On-Topic",
        value="Post bug reports and suggestions in their dedicated channels.",
        inline=False,
    )
    embed.add_field(
        name="3. No Spam or Self-Promo",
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
@app_commands.checks.has_permissions(administrator=True)
async def post_roles(interaction: discord.Interaction):
    if interaction.channel_id != RULES_CHANNEL_ID:
        await interaction.response.send_message(
            f"This command can only be used in <#{RULES_CHANNEL_ID}>.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title="🎭 Choose Your Roles",
        description="Click a button below to toggle your notification roles.",
        color=discord.Color.teal(),
    )
    await interaction.channel.send(embed=embed, view=RoleView())
    await interaction.response.send_message("Role menu posted!", ephemeral=True)


# ==========================================
# 4. BLACK SAND EXPEDITION & WORKSHOP
# ==========================================
UPGRADES = {
    "battery": {
        "name": "Power Cell",
        "desc": "+20 Max Battery per level",
        "base_cost": 200,
        "max_level": 6,
    },
    "chassis": {
        "name": "Reinforced Chassis",
        "desc": "-8% Battery drain per level",
        "base_cost": 250,
        "max_level": 6,
    },
    "scanner": {
        "name": "Optical Scanner",
        "desc": "-4% Hazard chance per level",
        "base_cost": 250,
        "max_level": 5,
    },
    "cargo": {
        "name": "Cargo Bay",
        "desc": "+25% Scrap yield per level",
        "base_cost": 200,
        "max_level": 6,
    },
}


def get_upgrade_cost(key: str, current_level: int) -> int:
    base = UPGRADES[key]["base_cost"]
    return round((base * (2.2 ** current_level)) / 10) * 10


def load_dive_data() -> dict:
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_dive_data(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_player(data: dict, user_id: int, display_name: str) -> dict:
    uid = str(user_id)
    if uid not in data:
        data[uid] = {}

    p = data[uid]
    p["name"] = display_name
    old_scrap = p.pop("total_scrap", 0)
    old_depth = p.pop("best_depth", 0)

    p.setdefault("scrap", old_scrap)             # Persistent spendable wallet
    p.setdefault("lifetime_scrap", old_scrap)    # All-time stat
    p.setdefault("best_distance", old_depth)     # All-time furthest km
    p.setdefault("last_explore_ts", 0)           # Unix timestamp for 1h cooldown
    p.setdefault("upgrades", {"battery": 0, "chassis": 0, "scanner": 0, "cargo": 0})

    # Auto-reset daily stats when a new day starts
    today = str(date.today())
    if p.get("daily_date") != today:
        p["daily_date"] = today
        p["daily_scrap"] = 0
        p["daily_best_distance"] = 0

    return p

class DesertExploreView(discord.ui.View):
    def __init__(self, user: discord.Member, upgrades: dict):
        super().__init__(timeout=180)
        self.user_id = user.id
        self.user_name = user.display_name

        # Apply workshop upgrades
        self.max_battery = 100 + (upgrades["battery"] * 20)
        self.drain_mult = 1.0 - (upgrades["chassis"] * 0.08)
        self.hazard_reduction = upgrades["scanner"] * 4
        self.scrap_mult = 1.0 + (upgrades["cargo"] * 0.25)

        self.distance = 1
        self.battery = self.max_battery
        self.scrap = 0
        self.last_outcome = "start"  # "start", "loot", "hazard"
        self.last_gain = 0
        self.last_drain = 0
        self.last_event = "Unit deployed beyond Albetri's outer wall. Black sand scanners online."

    def build_embed(self, status: str = "active") -> discord.Embed:
        if status == "returned":
            color = discord.Color.green()
            title = "Return Successful — Back Inside Albetri"
            headline = f"### ✅ BANKED +{self.scrap} SCRAP"
        elif status == "destroyed":
            color = discord.Color.red()
            title = "💀 Signal Lost — Unit Shut Down in the Black Sand"
            headline = "### 💥 UNIT DESTROYED — LOOT LOST"
        elif self.last_outcome == "loot":
            color = discord.Color.gold()
            title = f"Black Sand Expedition — {self.distance} km"
            headline = f"### ✨ SALVAGE FOUND: +{self.last_gain} SCRAP!"
        elif self.last_outcome == "hazard":
            color = discord.Color.orange()
            title = f"Black Sand Expedition — {self.distance} km"
            headline = f"### ⚠️ HAZARD HIT: -{self.last_drain} BATTERY!"
        else:
            color = discord.Color.purple()
            title = f"Black Sand Expedition — {self.distance} km"
            headline = "### 🛰️ EXPEDITION INITIALIZED"

        pct = (self.battery / self.max_battery) * 100
        bars = max(0, round((self.battery / self.max_battery) * 10))
        battery_color = "🟩" if pct > 60 else ("🟧" if pct > 30 else "🟥")
        battery_bar = battery_color * bars + "⬛" * (10 - bars)

        scrap_text = f"**{self.scrap}**"
        if status == "active" and self.last_outcome == "loot":
            scrap_text += f"  `(+{self.last_gain})`"

        battery_text = f"{battery_bar} **{self.battery}/{self.max_battery}**"
        if status == "active" and self.last_drain > 0:
            battery_text += f"  `(-{self.last_drain})`"

        embed = discord.Embed(
            title=title,
            description=f"{headline}\n{self.last_event}",
            color=color,
        )
        embed.add_field(name="🔋 Battery", value=battery_text, inline=False)
        embed.add_field(name="🔩 Unbanked Scrap", value=scrap_text, inline=True)
        embed.add_field(name="Distance", value=f"**{self.distance} km**", inline=True)
        embed.set_footer(text=f"Operator: {self.user_name} • Further into the desert = higher scrap, deadlier hazards")
        return embed

    def disable_all(self):
        for item in self.children:
            item.disabled = True

    @discord.ui.button(label="Push Further", style=discord.ButtonStyle.primary, emoji="⬇️")
    async def push_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This isn't your expedition! Run `/explore` to start your own.", ephemeral=True
            )
            return

        self.distance += 1
        roll = random.randint(1, 100)
        base_hazard = min(24 + (self.distance * 5), 68)
        hazard_chance = max(10, base_hazard - self.hazard_reduction)

        if roll <= hazard_chance:
            raw_damage = random.randint(16, 30) + (self.distance * 2)
            damage = max(5, round(raw_damage * self.drain_mult))
            self.battery = max(0, self.battery - damage)
            self.last_outcome = "hazard"
            self.last_gain = 0
            self.last_drain = damage
            hazards = [
                "A hostile desert creature ambushed your unit!",
                "A black-sand static storm tore across the dunes.",
                "Ruined masonry collapsed onto your chassis.",
                "A rogue Albetri automaton opened fire!",
            ]
            self.last_event = random.choice(hazards)
        else:
            raw_drain = random.randint(6, 12)
            drain = max(3, round(raw_drain * self.drain_mult))
            raw_found = random.randint(18, 36) * self.distance
            found = round(raw_found * self.scrap_mult)

            self.battery = max(0, self.battery - drain)
            self.scrap += found
            self.last_outcome = "loot"
            self.last_gain = found
            self.last_drain = drain
            finds = [
                "Salvaged an intact memory core from the ruins.",
                "Looted a dormant automaton's module bay.",
                "Uncovered an old Albetri supply cache buried in the sand.",
                "Recovered high-grade alloys from a wrecked transport.",
            ]
            self.last_event = random.choice(finds)

        if self.battery <= 0:
            self.scrap = 0
            self.last_event += "\n**All unbanked scrap was lost in the desert.**"
            self.disable_all()
            await interaction.response.edit_message(embed=self.build_embed("destroyed"), view=self)
            self.stop()
            return

        await interaction.response.edit_message(embed=self.build_embed("active"), view=self)

    @discord.ui.button(label="Return to Albetri", style=discord.ButtonStyle.success, emoji="📡")
    async def return_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your expedition!", ephemeral=True)
            return

        data = load_dive_data()
        player = get_player(data, self.user_id, self.user_name)
        player["scrap"] += self.scrap
        player["lifetime_scrap"] += self.scrap
        player["daily_scrap"] += self.scrap
        player["best_distance"] = max(player["best_distance"], self.distance)
        player["daily_best_distance"] = max(player["daily_best_distance"], self.distance)
        save_dive_data(data)

        self.last_event = (
            f"Today's Scrap: **{player['daily_scrap']}** • Wallet: **{player['scrap']} Scrap**.\n"
            "Use `/workshop` to upgrade your unit's modules."
        )
        self.disable_all()
        await interaction.response.edit_message(embed=self.build_embed("returned"), view=self)
        self.stop()


class WorkshopView(discord.ui.View):
    def __init__(self, user: discord.Member):
        super().__init__(timeout=180)
        self.user_id = user.id
        self.user_name = user.display_name
        self.refresh_buttons()

    def build_embed(self) -> discord.Embed:
        data = load_dive_data()
        player = get_player(data, self.user_id, self.user_name)
        upgrades = player["upgrades"]

        embed = discord.Embed(
            title="🛠️ Albetri Module Workshop",
            description=(
                f"Spendable Scrap: **🔩 {player['scrap']}**\n"
                f"Lifetime Scrap: **{player['lifetime_scrap']}** • Best Distance: **{player['best_distance']} km**"
            ),
            color=discord.Color.teal(),
        )

        for key, info in UPGRADES.items():
            lvl = upgrades[key]
            max_lvl = info["max_level"]
            if lvl >= max_lvl:
                cost_str = "**MAXED**"
            else:
                cost = get_upgrade_cost(key, lvl)
                cost_str = f"Next: **{cost} Scrap**"

            embed.add_field(
                name=f"{info['name']} (Lv {lvl}/{max_lvl})",
                value=f"{info['desc']}\n{cost_str}",
                inline=True,
            )

        embed.set_footer(text="Spending scrap does not lower your /leaderboard rank.")
        return embed

    def refresh_buttons(self):
        self.clear_items()
        data = load_dive_data()
        player = get_player(data, self.user_id, self.user_name)
        upgrades = player["upgrades"]

        for key, info in UPGRADES.items():
            lvl = upgrades[key]
            max_lvl = info["max_level"]
            is_maxed = lvl >= max_lvl
            cost = 0 if is_maxed else get_upgrade_cost(key, lvl)
            can_afford = (not is_maxed) and (player["scrap"] >= cost)

            label = f"{info['name']} (MAX)" if is_maxed else f"Upgrade {info['name']} ({cost})"
            btn = discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.success if can_afford else discord.ButtonStyle.secondary,
                disabled=not can_afford,
            )

            async def make_callback(interaction: discord.Interaction, module_key=key):
                if interaction.user.id != self.user_id:
                    await interaction.response.send_message(
                        "Open your own workshop with `/workshop`.", ephemeral=True
                    )
                    return

                d = load_dive_data()
                p = get_player(d, self.user_id, self.user_name)
                cur_lvl = p["upgrades"][module_key]
                if cur_lvl >= UPGRADES[module_key]["max_level"]:
                    await interaction.response.send_message("Module already maxed.", ephemeral=True)
                    return

                price = get_upgrade_cost(module_key, cur_lvl)
                if p["scrap"] < price:
                    await interaction.response.send_message("Not enough scrap!", ephemeral=True)
                    return

                p["scrap"] -= price
                p["upgrades"][module_key] += 1
                save_dive_data(d)

                self.refresh_buttons()
                await interaction.response.edit_message(embed=self.build_embed(), view=self)

            btn.callback = make_callback
            self.add_item(btn)


@bot.tree.command(name="explore", description="Launch an hourly expedition into the Black Sand")
async def explore(interaction: discord.Interaction):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"Expeditions can only be launched in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    now = time.time()
    data = load_dive_data()
    player = get_player(data, interaction.user.id, interaction.user.display_name)
    elapsed = now - player["last_explore_ts"]

    if not TEST_MODE and elapsed < COOLDOWN_SECONDS:
        remaining = int(COOLDOWN_SECONDS - elapsed)
        mins, secs = divmod(remaining, 60)
        await interaction.response.send_message(
            f"🔋 Your unit is still recharging. Next expedition available in **{mins}m {secs}s**.",
            ephemeral=True,
        )
        return

    player["last_explore_ts"] = now
    save_dive_data(data)

    view = DesertExploreView(interaction.user, player["upgrades"])
    await interaction.response.send_message(embed=view.build_embed("active"), view=view)


@bot.tree.command(name="workshop", description="Upgrade your robot's modules with banked scrap")
async def workshop(interaction: discord.Interaction):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"The workshop can only be used in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    view = WorkshopView(interaction.user)
    await interaction.response.send_message(embed=view.build_embed(), view=view)


@bot.tree.command(name="leaderboard", description="View today's top Black Sand explorers")
async def leaderboard(interaction: discord.Interaction):
    if interaction.channel_id != PUZZLE_CHANNEL_ID:
        await interaction.response.send_message(
            f"The leaderboard can only be viewed in <#{PUZZLE_CHANNEL_ID}>.", ephemeral=True
        )
        return

    today = str(date.today())
    data = load_dive_data()
    todays_players = [
        entry for entry in data.values()
        if entry.get("daily_date") == today and entry.get("daily_scrap", 0) > 0
    ]

    if not todays_players:
        await interaction.response.send_message(
            "No expeditions completed today yet. Run `/explore` to take the #1 spot!"
        )
        return

    ranked = sorted(todays_players, key=lambda x: x["daily_scrap"], reverse=True)[:10]

    lines = []
    for i, entry in enumerate(ranked, start=1):
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, f"**#{i}**")
        lines.append(
            f"{medal} **{entry['name']}** — {entry['daily_scrap']} Scrap *(Furthest today: {entry['daily_best_distance']} km)*"
        )

    embed = discord.Embed(
        title=f"🏆 CASI Daily Leaderboard ({today})",
        description="\n".join(lines),
        color=discord.Color.gold(),
    )
    embed.set_footer(text="Resets every day at midnight.")
    await interaction.response.send_message(embed=embed)

bot.run(BOT_TOKEN)