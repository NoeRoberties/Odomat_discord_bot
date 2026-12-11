from io import BytesIO
import os
import random

import discord
from PIL import Image

from casi import config
from casi.storage import get_player, load_combat_data, save_combat_data

MODULES_DIR = os.path.join(config.ASSETS_DIR, "module_drawings")
AVATAR_SCALE = 4  # 74x71 -> 296x284 crisp nearest-neighbor pixel art

DEFAULT_EQUIPPED = {
    "leg": "legDefault",
    "left": "leftDefault",
    "right": "rightDefault",
}
STARTER_MODULES = ["legDefault", "leftDefault", "rightDefault"]

RARITY_META = {
    "starter": {
        "label": "Starter",
        "tag": "STARTER",
        "order": 0,
        "emoji": "⚙️",
        "color": discord.Color.light_grey(),
    },
    "common": {
        "label": "Common",
        "tag": "COMMON",
        "order": 1,
        "emoji": "⬜",
        "color": discord.Color.light_grey(),
    },
    "rare": {
        "label": "Rare",
        "tag": "RARE",
        "order": 2,
        "emoji": "🔷",
        "color": discord.Color.teal(),
    },
    "epic": {
        "label": "Epic",
        "tag": "EPIC",
        "order": 3,
        "emoji": "🟣",
        "color": discord.Color.purple(),
    },
    "legendary": {
        "label": "Legendary",
        "tag": "LEGENDARY",
        "order": 4,
        "emoji": "✨",
        "color": discord.Color.gold(),
    },
}

# Full catalog of all 24 module sprites in assets/module_drawings/ (3 defaults + 21 unlockable)
MODULES: dict[str, dict] = {
    # --- Starter Defaults ---
    "legDefault": {"name": "Standard Legs", "slot": "leg", "rarity": "starter"},
    "leftDefault": {"name": "Standard Left Arm", "slot": "left", "rarity": "starter"},
    "rightDefault": {"name": "Standard Right Arm", "slot": "right", "rarity": "starter"},
    # --- Legs ---
    "leg1": {"name": "Crawler Treads", "slot": "leg", "rarity": "rare"},
    "leg2": {"name": "Plasma Thruster", "slot": "leg", "rarity": "legendary"},
    "leg3": {"name": "Strider Legs", "slot": "leg", "rarity": "common"},
    "leg4": {"name": "Booster Greaves", "slot": "leg", "rarity": "rare"},
    "leg5": {"name": "Rover Wheels", "slot": "leg", "rarity": "common"},
    "leg6": {"name": "Titan Boots", "slot": "leg", "rarity": "rare"},
    "leg7": {"name": "Sand Flippers", "slot": "leg", "rarity": "common"},
    # --- Left Arm ---
    "left1": {"name": "Utility Claw", "slot": "left", "rarity": "common"},
    "left2": {"name": "Plasma Cannon", "slot": "left", "rarity": "epic"},
    "left3": {"name": "Heavy Pincer", "slot": "left", "rarity": "common"},
    "left4": {"name": "Plasma Blade", "slot": "left", "rarity": "legendary"},
    "left5": {"name": "Grapple Claw", "slot": "left", "rarity": "rare"},
    "left6": {"name": "Rotary Minigun", "slot": "left", "rarity": "epic"},
    "left7": {"name": "Power Fist", "slot": "left", "rarity": "rare"},
    # --- Right Arm ---
    "right1": {"name": "Mining Drill", "slot": "right", "rarity": "common"},
    "right2": {"name": "Holo-Shield", "slot": "right", "rarity": "legendary"},
    "right3": {"name": "Vibro-Blade", "slot": "right", "rarity": "rare"},
    "right4": {"name": "Arc Whip", "slot": "right", "rarity": "epic"},
    "right5": {"name": "Riot Shield", "slot": "right", "rarity": "epic"},
    "right6": {"name": "Harpoon Lance", "slot": "right", "rarity": "common"},
    "right7": {"name": "Scrap Hook", "slot": "right", "rarity": "common"},
}

SLOT_LABELS = {
    "left": "Left Arm",
    "right": "Right Arm",
    "leg": "Legs",
}

CHEST_TYPES = {
    "supply": {
        "name": "Supply Chest",
        "cost": 50,
        "desc": "50% Common • 30% Rare • 14% Epic • 6% Legendary",
        "weights": [("common", 50), ("rare", 30), ("epic", 14), ("legendary", 6)],
    },
    "vault": {
        "name": "Vault Chest",
        "cost": 150,
        "desc": "55% Rare • 30% Epic • 15% Legendary (Rare+ guaranteed)",
        "weights": [("rare", 55), ("epic", 30), ("legendary", 15)],
    },
}


# ==========================================
# PLAYER AVATAR HELPERS
# ==========================================
def available_xp(player: dict | None) -> int:
    if not player:
        return 0
    return max(0, player.get("xp", 0) - player.get("xp_spent", 0))


def get_module_inventory(player: dict | None) -> dict[str, int]:
    """Return dict of module_id -> owned quantity (always includes starter defaults)."""
    inv: dict[str, int] = {mid: 1 for mid in STARTER_MODULES}
    if player:
        # Backward compatibility with owned_modules list
        for mid in player.get("owned_modules", []):
            if mid in MODULES and mid not in inv:
                inv[mid] = 1
        for mid, qty in player.get("module_inventory", {}).items():
            if mid in MODULES and isinstance(qty, int) and qty > 0:
                inv[mid] = max(inv.get(mid, 0), qty)
    return inv


def get_owned_modules(player: dict | None) -> list[str]:
    return list(get_module_inventory(player).keys())


def get_equipped(player: dict | None) -> dict[str, str]:
    owned = set(get_owned_modules(player))
    raw = player.get("equipped", {}) if player else {}
    equipped = {}
    for slot, default_id in DEFAULT_EQUIPPED.items():
        chosen = raw.get(slot, default_id)
        if chosen in owned and MODULES[chosen]["slot"] == slot:
            equipped[slot] = chosen
        else:
            equipped[slot] = default_id
    return equipped


def highest_equipped_rarity(equipped: dict[str, str]) -> str:
    best = "starter"
    best_order = -1
    for mid in equipped.values():
        rarity = MODULES[mid]["rarity"]
        order = RARITY_META[rarity]["order"]
        if order > best_order:
            best_order = order
            best = rarity
    return best


def roll_chest_module(chest_key: str) -> str:
    """Roll a random module from the chest (duplicates allowed and kept in inventory)."""
    chest = CHEST_TYPES[chest_key]
    rarities = [r for r, _ in chest["weights"]]
    weights = [w for _, w in chest["weights"]]
    rolled_rarity = random.choices(rarities, weights=weights, k=1)[0]

    tier_pool = [mid for mid, m in MODULES.items() if m["rarity"] == rolled_rarity]
    return random.choice(tier_pool)


# ==========================================
# PIXEL-ART LAYER COMPOSITOR
# ==========================================
def render_avatar_file(equipped: dict[str, str], prefix: str = "avatar") -> tuple[discord.File, str]:
    """Composite torso + equipped leg/left/right sprites and upscale 4x with nearest-neighbor."""
    torso_path = os.path.join(MODULES_DIR, "torso.png")
    torso = Image.open(torso_path).convert("RGBA")
    w, h = torso.size

    leg_id = equipped["leg"]
    left_id = equipped["left"]
    right_id = equipped["right"]

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for fname in (f"{leg_id}.png", "torso.png", f"{left_id}.png", f"{right_id}.png"):
        layer_path = os.path.join(MODULES_DIR, fname)
        if os.path.isfile(layer_path):
            layer = Image.open(layer_path).convert("RGBA")
            canvas = Image.alpha_composite(canvas, layer)

    # Upscale cleanly without blurring pixel edges
    upscaled = canvas.resize((w * AVATAR_SCALE, h * AVATAR_SCALE), Image.Resampling.NEAREST)
    buf = BytesIO()
    upscaled.save(buf, format="PNG", optimize=True)
    buf.seek(0)

    # Unique filename per loadout avoids Discord CDN showing stale cached embeds on edit
    filename = f"{prefix}_{leg_id}_{left_id}_{right_id}.png"
    return discord.File(buf, filename=filename), f"attachment://{filename}"


# ==========================================
# EMBED BUILDERS
# ==========================================
def build_avatar_embed(
    target: discord.abc.User,
    player: dict | None,
) -> tuple[discord.Embed, discord.File]:
    equipped = get_equipped(player)
    owned = get_owned_modules(player)
    best_rarity = highest_equipped_rarity(equipped)
    xp = player.get("xp", 0) if player else 0
    rank_title, _, _, _ = config.get_rank_info(xp)

    file, img_url = render_avatar_file(equipped)

    slot_lines = []
    for slot in ("left", "right", "leg"):
        mid = equipped[slot]
        mod = MODULES[mid]
        rmeta = RARITY_META[mod["rarity"]]
        slot_lines.append(
            f"**{SLOT_LABELS[slot]}:** {rmeta['emoji']} {mod['name']} `[{rmeta['tag']}]`"
        )

    embed = discord.Embed(
        title=f"🤖 {target.display_name}'s Unit",
        description=f"**Clearance:** `{rank_title}`\n\n" + "\n".join(slot_lines),
        color=RARITY_META[best_rarity]["color"],
    )
    embed.set_image(url=img_url)
    embed.set_footer(
        text=f"Modules Unlocked: {len(owned)}/{len(MODULES)} • Use /chest and /garage in the game channel"
    )
    return embed, file


def build_chest_menu_embed(user: discord.abc.User, player: dict | None) -> discord.Embed:
    avail = available_xp(player)
    owned = get_owned_modules(player)
    supply = CHEST_TYPES["supply"]
    vault = CHEST_TYPES["vault"]

    embed = discord.Embed(
        title="📦 Albetri Module Chests",
        description=(
            f"Spend earned XP to unlock new robot modules — spending does **not** lower your leaderboard rank.\n\n"
            f"**Available XP:** `{avail:,} XP`\n"
            f"**Modules Collected:** `{len(owned)}/{len(MODULES)}`"
        ),
        color=discord.Color.gold(),
    )
    embed.add_field(
        name=f"📦 {supply['name']} — {supply['cost']} XP",
        value=supply["desc"],
        inline=False,
    )
    embed.add_field(
        name=f"💎 {vault['name']} — {vault['cost']} XP",
        value=vault["desc"],
        inline=False,
    )
    embed.set_footer(text=f"Operator: {user.display_name} • Flex your build anywhere with /avatar")
    return embed


def build_garage_embed(
    user: discord.abc.User,
    player: dict | None,
) -> tuple[discord.Embed, discord.File]:
    equipped = get_equipped(player)
    owned = get_owned_modules(player)
    best_rarity = highest_equipped_rarity(equipped)
    avail = available_xp(player)

    file, img_url = render_avatar_file(equipped, prefix="garage")

    slot_lines = []
    for slot in ("left", "right", "leg"):
        mid = equipped[slot]
        mod = MODULES[mid]
        rmeta = RARITY_META[mod["rarity"]]
        slot_lines.append(
            f"**{SLOT_LABELS[slot]}:** {rmeta['emoji']} {mod['name']} `[{rmeta['tag']}]`"
        )

    embed = discord.Embed(
        title=f"🔧 Unit Garage — {user.display_name}",
        description=(
            "Select unlocked modules below to customize your robot.\n\n"
            + "\n".join(slot_lines)
        ),
        color=RARITY_META[best_rarity]["color"],
    )
    embed.set_image(url=img_url)
    embed.set_footer(
        text=f"Unlocked: {len(owned)}/{len(MODULES)} • Available XP: {avail:,} • Flex anywhere with /avatar"
    )
    return embed, file


# ==========================================
# INTERACTIVE CHEST & GARAGE VIEWS
# ==========================================
class ChestView(discord.ui.View):
    def __init__(self, user_id: int, user_name: str, last_dropped_id: str | None = None):
        super().__init__(timeout=180)
        self.user_id = user_id
        self.user_name = user_name
        self.last_dropped_id = last_dropped_id
        self._rebuild_buttons()

    def _rebuild_buttons(self):
        self.clear_items()
        data = load_combat_data()
        player = data.get(str(self.user_id))
        avail = available_xp(player)
        equipped = get_equipped(player)

        for chest_key, style in (
            ("supply", discord.ButtonStyle.primary),
            ("vault", discord.ButtonStyle.success),
        ):
            cfg = CHEST_TYPES[chest_key]
            btn = discord.ui.Button(
                label=f"Open {cfg['name']} ({cfg['cost']} XP)",
                style=style,
                disabled=avail < cfg["cost"],
                row=0,
            )

            async def _open_cb(interaction: discord.Interaction, ckey=chest_key):
                if interaction.user.id != self.user_id:
                    await interaction.response.send_message(
                        "Open your own chests with `/chest`.", ephemeral=True
                    )
                    return
                await self._handle_open(interaction, ckey)

            btn.callback = _open_cb
            self.add_item(btn)

        # Quick 1-click Equip button when a new unequipped module just dropped
        if self.last_dropped_id and self.last_dropped_id in MODULES:
            mod = MODULES[self.last_dropped_id]
            already_equipped = equipped.get(mod["slot"]) == self.last_dropped_id
            equip_btn = discord.ui.Button(
                label="Equipped!" if already_equipped else f"Equip {mod['name']}",
                style=discord.ButtonStyle.secondary if already_equipped else discord.ButtonStyle.success,
                disabled=already_equipped,
                row=1,
            )

            async def _equip_cb(interaction: discord.Interaction, mid=self.last_dropped_id):
                if interaction.user.id != self.user_id:
                    await interaction.response.send_message(
                        "Use `/garage` to edit your own unit.", ephemeral=True
                    )
                    return
                d = load_combat_data()
                p = get_player(d, self.user_id, self.user_name)
                owned_list = get_owned_modules(p)
                if mid not in owned_list:
                    await interaction.response.send_message("Module not owned.", ephemeral=True)
                    return
                eq = get_equipped(p)
                eq[MODULES[mid]["slot"]] = mid
                p["equipped"] = eq
                save_combat_data(d)

                self._rebuild_buttons()
                embed, file = build_avatar_embed(interaction.user, p)
                embed.title = f"✅ Equipped {MODULES[mid]['name']}!"
                await interaction.response.edit_message(
                    embed=embed, attachments=[file], view=self
                )

            equip_btn.callback = _equip_cb
            self.add_item(equip_btn)

    async def _handle_open(self, interaction: discord.Interaction, chest_key: str):
        cfg = CHEST_TYPES[chest_key]
        data = load_combat_data()
        player = get_player(data, self.user_id, self.user_name)
        avail = available_xp(player)

        if avail < cfg["cost"]:
            await interaction.response.send_message(
                f"Not enough Available XP (need **{cfg['cost']} XP**, you have **{avail} XP**).",
                ephemeral=True,
            )
            return

        inv = get_module_inventory(player)

        player["xp_spent"] = player.get("xp_spent", 0) + cfg["cost"]
        dropped_id = roll_chest_module(chest_key)
        is_dup = dropped_id in inv
        mod = MODULES[dropped_id]
        rmeta = RARITY_META[mod["rarity"]]

        inv[dropped_id] = inv.get(dropped_id, 0) + 1
        player["module_inventory"] = inv
        player["owned_modules"] = list(inv.keys())
        self.last_dropped_id = dropped_id

        if is_dup:
            status_line = f"📦 **Duplicate!** Stored in your inventory (you now own **x{inv[dropped_id]}**)."
        else:
            status_line = "🆕 **NEW MODULE UNLOCKED!** Click below to equip it right away."

        save_combat_data(data)

        # Preview the player's robot wearing the dropped module!
        preview_eq = get_equipped(player)
        preview_eq[mod["slot"]] = dropped_id
        preview_file, preview_url = render_avatar_file(preview_eq, prefix="drop")

        new_avail = available_xp(player)
        embed = discord.Embed(
            title=f"{rmeta['emoji']} {rmeta['tag']} DROP — {mod['name']}!",
            description=(
                f"**Slot:** {SLOT_LABELS[mod['slot']]}\n"
                f"{status_line}\n\n"
                f"**Available XP:** `{new_avail:,} XP` • "
                f"**Collection:** `{len(inv)}/{len(MODULES)}`"
            ),
            color=rmeta["color"],
        )
        embed.set_image(url=preview_url)
        embed.set_footer(text=f"Opened {cfg['name']} • Use /garage to mix & match or /avatar to flex")

        self._rebuild_buttons()
        await interaction.response.edit_message(
            embed=embed, attachments=[preview_file], view=self
        )


class GarageView(discord.ui.View):
    def __init__(self, user_id: int, user_name: str):
        super().__init__(timeout=180)
        self.user_id = user_id
        self.user_name = user_name
        self._rebuild_selects()

    def _rebuild_selects(self):
        self.clear_items()
        data = load_combat_data()
        player = data.get(str(self.user_id))
        inv = get_module_inventory(player)
        owned = list(inv.keys())
        equipped = get_equipped(player)

        for row_idx, slot in enumerate(("left", "right", "leg")):
            slot_mods = [mid for mid in owned if MODULES[mid]["slot"] == slot]
            slot_mods.sort(
                key=lambda mid: (-RARITY_META[MODULES[mid]["rarity"]]["order"], MODULES[mid]["name"])
            )
            options = []
            for mid in slot_mods:
                mod = MODULES[mid]
                rmeta = RARITY_META[mod["rarity"]]
                qty = inv.get(mid, 1)
                desc = f"{rmeta['label']} • x{qty}" if qty > 1 else rmeta["label"]
                options.append(
                    discord.SelectOption(
                        label=mod["name"],
                        value=mid,
                        description=desc,
                        emoji=rmeta["emoji"],
                        default=(equipped[slot] == mid),
                    )
                )

            select = discord.ui.Select(
                placeholder=f"Choose {SLOT_LABELS[slot]}...",
                options=options,
                row=row_idx,
            )

            async def _select_cb(interaction: discord.Interaction, s=slot, sel=select):
                if interaction.user.id != self.user_id:
                    await interaction.response.send_message(
                        "Open your own garage with `/garage`.", ephemeral=True
                    )
                    return
                chosen_id = sel.values[0]
                d = load_combat_data()
                p = get_player(d, self.user_id, self.user_name)
                if chosen_id not in get_owned_modules(p):
                    await interaction.response.send_message("Module not unlocked.", ephemeral=True)
                    return
                eq = get_equipped(p)
                eq[s] = chosen_id
                p["equipped"] = eq
                save_combat_data(d)

                self._rebuild_selects()
                embed, file = build_garage_embed(interaction.user, p)
                await interaction.response.edit_message(
                    embed=embed, attachments=[file], view=self
                )

            select.callback = _select_cb
            self.add_item(select)
