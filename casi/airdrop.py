import asyncio
from datetime import date, datetime, timedelta
import os
import random

import discord
from PIL import Image, ImageDraw

from casi import config
from casi.avatar import (
    BODY_COLORS,
    CHEST_TYPES,
    ENERGY_COLORS,
    MODULES,
    MODULES_DIR,
    RARITY_META,
    SLOT_LABELS,
    _load_roulette_font,
    encode_roulette_gif,
    format_module_bonus,
    format_tokens_line,
    get_chest_tokens,
    get_module_inventory,
    get_owned_colors,
    render_roulette_card_shell,
    roll_chest_module,
)
from casi.emojis import chest_emoji, rarity_emoji
from casi.rankings import record_new_module, sync_server_titles
from casi.storage import get_money, get_player, load_combat_data, save_combat_data

AIRDROP_REWARDS: dict[str, dict] = {
    "scrap_10": {
        "label": "10 Scrap",
        "kind": "scrap",
        "amount": 10,
        "weight": 40,
        "rarity": "common",
    },
    "scrap_20": {
        "label": "20 Scrap",
        "kind": "scrap",
        "amount": 20,
        "weight": 26,
        "rarity": "common",
    },
    "scrap_50": {
        "label": "50 Scrap",
        "kind": "scrap",
        "amount": 50,
        "weight": 15,
        "rarity": "rare",
    },
    "supply_chest": {
        "label": "Supply Chest",
        "kind": "token",
        "chest": "supply",
        "amount": 1,
        "weight": 10,
        "rarity": "rare",
    },
    "scrap_100": {
        "label": "100 Scrap",
        "kind": "scrap",
        "amount": 100,
        "weight": 5,
        "rarity": "epic",
    },
    "vault_chest": {
        "label": "Vault Chest",
        "kind": "token",
        "chest": "vault",
        "amount": 1,
        "weight": 4,
        "rarity": "legendary",
    },
}

DAILY_REWARDS: dict[str, dict] = {
    "scrap_15": {
        "label": "15 Scrap",
        "kind": "scrap",
        "amount": 15,
        "weight": 35,
        "rarity": "common",
    },
    "scrap_25": {
        "label": "25 Scrap",
        "kind": "scrap",
        "amount": 25,
        "weight": 28,
        "rarity": "common",
    },
    "scrap_40": {
        "label": "40 Scrap",
        "kind": "scrap",
        "amount": 40,
        "weight": 18,
        "rarity": "rare",
    },
    "scrap_75": {
        "label": "75 Scrap",
        "kind": "scrap",
        "amount": 75,
        "weight": 10,
        "rarity": "rare",
    },
    "scrap_125": {
        "label": "125 Scrap",
        "kind": "scrap",
        "amount": 125,
        "weight": 4,
        "rarity": "epic",
    },
    "supply_chest": {
        "label": "Supply Chest",
        "kind": "token",
        "chest": "supply",
        "amount": 1,
        "weight": 4,
        "rarity": "rare",
    },
    "vault_chest": {
        "label": "Vault Chest",
        "kind": "token",
        "chest": "vault",
        "amount": 1,
        "weight": 1,
        "rarity": "legendary",
    },
}

DROP_CATEGORY_TITLES = {
    "airdrop": ("🪂 SUPPLY AIRDROP DETECTED", discord.Color.gold()),
    "any": ("🎲 MYSTERY DROP DETECTED", discord.Color.gold()),
    "module": ("🔧 MODULE DROP DETECTED", discord.Color.purple()),
    "scrap": ("🔩 SCRAP DROP DETECTED", discord.Color.teal()),
    "chest": ("🎁 CHEST DROP DETECTED", discord.Color.blue()),
    "color": ("🎨 PAINT DROP DETECTED", discord.Color.magenta()),
}


def scrap_rarity(amount: int) -> str:
    if amount <= 25:
        return "common"
    if amount <= 75:
        return "rare"
    if amount <= 200:
        return "epic"
    return "legendary"


def color_rarity(cost: int) -> str:
    if cost <= 40:
        return "common"
    if cost <= 60:
        return "rare"
    if cost <= 80:
        return "epic"
    return "legendary"


def make_scrap_lot(amount: int) -> dict:
    return {
        "cache_key": f"scrap:{amount}",
        "kind": "scrap",
        "amount": amount,
        "label": f"{amount} Scrap",
        "rarity": scrap_rarity(amount),
    }


def make_chest_lot(chest_key: str) -> dict:
    return {
        "cache_key": f"token:{chest_key}",
        "kind": "token",
        "chest": chest_key,
        "amount": 1,
        "label": CHEST_TYPES[chest_key]["name"],
        "rarity": "legendary" if chest_key == "vault" else "rare",
    }


def make_module_lot(module_id: str) -> dict:
    mod = MODULES[module_id]
    return {
        "cache_key": f"module:{module_id}",
        "kind": "module",
        "module_id": module_id,
        "label": mod["name"],
        "rarity": mod["rarity"],
    }


def make_color_lot(color_kind: str, color_id: str) -> dict:
    table = BODY_COLORS if color_kind == "body" else ENERGY_COLORS
    info = table[color_id]
    return {
        "cache_key": f"color:{color_kind}:{color_id}",
        "kind": "color",
        "color_kind": color_kind,
        "color_id": color_id,
        "label": info["name"],
        "rarity": color_rarity(info["cost"]),
    }


def _buyable_color_pool() -> list[tuple[str, str, int]]:
    pool: list[tuple[str, str, int]] = []
    for ckind, table in (("body", BODY_COLORS), ("energy", ENERGY_COLORS)):
        for cid, info in table.items():
            if info["cost"] > 0:
                weight = max(1, round(240 / info["cost"]))
                pool.append((ckind, cid, weight))
    return pool


def roll_weighted_reward(table: dict[str, dict]) -> dict:
    keys = list(table.keys())
    weights = [table[k]["weight"] for k in keys]
    cfg = table[random.choices(keys, weights=weights, k=1)[0]]
    if cfg["kind"] == "token":
        return make_chest_lot(cfg["chest"])
    return make_scrap_lot(cfg["amount"])


def roll_drop_lot(category: str) -> dict:
    """Roll one reward lot according to drop category."""
    if category == "airdrop":
        return roll_weighted_reward(AIRDROP_REWARDS)

    if category == "daily":
        return roll_weighted_reward(DAILY_REWARDS)

    if category == "any":
        category = random.choices(
            ["scrap", "module", "color", "chest"],
            weights=[35, 30, 20, 15],
            k=1,
        )[0]

    if category == "scrap":
        amt = random.choices([10, 20, 50, 100, 150], weights=[40, 26, 18, 11, 5], k=1)[0]
        return make_scrap_lot(amt)

    if category == "chest":
        ckey = random.choices(["supply", "vault"], weights=[70, 30], k=1)[0]
        return make_chest_lot(ckey)

    if category == "module":
        return make_module_lot(roll_chest_module("supply"))

    if category == "color":
        pool = _buyable_color_pool()
        weights = [w for _, _, w in pool]
        ckind, cid, _ = random.choices(pool, weights=weights, k=1)[0]
        return make_color_lot(ckind, cid)

    return make_scrap_lot(10)


def _draw_bolt_sprite(size: int, rim_rgb: tuple[int, int, int]) -> Image.Image:
    """Draw a crisp 14x14 pixel-art steel nut/bolt icon with highlight."""
    s = 14
    fg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    d.polygon([(4, 2), (9, 2), (12, 5), (12, 8), (9, 11), (4, 11), (1, 8), (1, 5)], fill=(120, 132, 148, 255))
    d.polygon([(4, 3), (9, 3), (11, 5), (11, 8), (9, 10), (4, 10), (2, 8), (2, 5)], fill=rim_rgb + (255,))
    d.rectangle([5, 5, 8, 8], fill=(32, 36, 44, 255))
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    opx = out.load()
    fpx = fg.load()
    for y in range(s):
        for x in range(s):
            if fpx[x, y][3] == 0:
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < s and 0 <= ny < s and fpx[nx, ny][3] > 0:
                        opx[x, y] = (14, 16, 22, 255)
                        break
            else:
                opx[x, y] = fpx[x, y]
    return out.resize((size, size), Image.Resampling.NEAREST)


def _draw_color_icon(color_kind: str, rgb: tuple[int, int, int] | None) -> Image.Image:
    """Draw a pixel-art paint can (body) or glowing energy core (energy)."""
    base_rgb = rgb or (235, 240, 248)
    s = 20
    fg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    hi = tuple(min(255, c + 45) for c in base_rgb)
    sh = tuple(max(0, int(c * 0.65)) for c in base_rgb)

    if color_kind == "body":
        # Metallic paint bucket with colored paint band & drip
        d.rectangle([4, 3, 15, 5], fill=(165, 175, 192, 255))
        d.rectangle([4, 6, 15, 17], fill=sh + (255,))
        d.rectangle([5, 6, 14, 16], fill=base_rgb + (255,))
        d.rectangle([6, 7, 8, 15], fill=hi + (255,))
        d.rectangle([5, 6, 14, 7], fill=(115, 124, 140, 255))
        d.rectangle([10, 8, 11, 11], fill=hi + (255,))
    else:
        # Radiant plasma energy crystal core
        d.polygon([(10, 2), (17, 10), (10, 18), (3, 10)], fill=sh + (255,))
        d.polygon([(10, 4), (15, 10), (10, 16), (5, 10)], fill=base_rgb + (255,))
        d.polygon([(10, 6), (13, 10), (10, 14), (7, 10)], fill=hi + (255,))
        d.rectangle([9, 9, 10, 10], fill=(255, 255, 255, 255))

    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    opx = out.load()
    fpx = fg.load()
    for y in range(s):
        for x in range(s):
            if fpx[x, y][3] == 0:
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < s and 0 <= ny < s and fpx[nx, ny][3] > 0:
                        opx[x, y] = (14, 16, 22, 255)
                        break
            else:
                opx[x, y] = fpx[x, y]
    return out.resize((56, 56), Image.Resampling.NEAREST)


def _get_lot_icon(lot: dict) -> Image.Image | None:
    kind = lot["kind"]
    if kind == "token":
        path = os.path.join(config.ASSETS_DIR, "tiers", f"chest_{lot['chest']}.png")
        if os.path.isfile(path):
            im = Image.open(path).convert("RGBA")
            bbox = im.getbbox()
            if bbox:
                im = im.crop(bbox)
            if im.width > 64 or im.height > 64:
                return im.resize((60, int(60 * im.height / im.width)), Image.Resampling.NEAREST)
            scale = max(1, min(64 // max(1, im.width), 64 // max(1, im.height)))
            return im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
        return None

    if kind == "module":
        path = os.path.join(MODULES_DIR, f"{lot['module_id']}.png")
        if os.path.isfile(path):
            im = Image.open(path).convert("RGBA")
            bbox = im.getbbox()
            if bbox:
                im = im.crop(bbox)
            scale = max(1, min(3, min(68 // max(1, im.width), 68 // max(1, im.height))))
            return im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
        return None

    if kind == "color":
        table = BODY_COLORS if lot["color_kind"] == "body" else ENERGY_COLORS
        info = table[lot["color_id"]]
        return _draw_color_icon(lot["color_kind"], info["rgb"])

    amt = lot["amount"]
    canvas = Image.new("RGBA", (64, 60), (0, 0, 0, 0))
    if amt <= 20:
        canvas.alpha_composite(_draw_bolt_sprite(34, (175, 192, 212)), (15, 13))
    elif amt <= 35:
        bolt = _draw_bolt_sprite(28, (186, 204, 224))
        canvas.alpha_composite(bolt, (7, 19))
        canvas.alpha_composite(bolt, (28, 12))
    elif amt <= 80:
        bolt = _draw_bolt_sprite(26, (150, 218, 255))
        canvas.alpha_composite(bolt, (19, 4))
        canvas.alpha_composite(bolt, (7, 25))
        canvas.alpha_composite(bolt, (31, 25))
    else:
        bolt = _draw_bolt_sprite(24, (238, 180, 255))
        canvas.alpha_composite(bolt, (9, 6))
        canvas.alpha_composite(bolt, (31, 6))
        canvas.alpha_composite(bolt, (9, 28))
        canvas.alpha_composite(bolt, (31, 28))
    return canvas


def render_drop_animation_file(category: str, win_lot: dict) -> tuple[discord.File, str, float]:
    """Render CS:GO-style horizontal roulette across lots from category landing on win_lot."""
    font_label = _load_roulette_font(11)
    total_cards = 36
    win_idx = 30
    strip_lots = [roll_drop_lot(category) for _ in range(total_cards)]
    strip_lots[win_idx] = win_lot

    icon_cache: dict[str, Image.Image | None] = {}
    card_cache: dict[str, Image.Image] = {}
    for lot in strip_lots:
        ck = lot["cache_key"]
        if ck not in card_cache:
            icon = _get_lot_icon(lot)
            icon_cache[ck] = icon
            card_cache[ck] = render_roulette_card_shell(
                lot["rarity"], lot["label"], icon, font_label, highlight=False
            )

    cards = [card_cache[lot["cache_key"]] for lot in strip_lots]
    win_card = render_roulette_card_shell(
        win_lot["rarity"],
        win_lot["label"],
        icon_cache[win_lot["cache_key"]],
        font_label,
        highlight=True,
    )
    if category == "airdrop":
        header = "SUPPLY AIRDROP // OPENING CRATE..."
    elif category == "daily":
        header = "DAILY SUPPLY // ROLLING REWARD..."
    else:
        header = f"{category.upper()} DROP // ROLLING REWARD..."
    return encode_roulette_gif(header, cards, win_idx, win_card, f"drop_{category}")


async def run_daily_drop(interaction: discord.Interaction):
    """Run an operator's once-per-day CS:GO daily drop (Scrap or rare Chest Token)."""
    today = date.today()
    today_str = today.isoformat()
    data = load_combat_data()
    player = get_player(data, interaction.user.id, interaction.user.display_name)

    if player.get("last_daily_date") == today_str:
        next_reset = datetime.combine(today + timedelta(days=1), datetime.min.time())
        next_ts = int(next_reset.timestamp())
        await interaction.response.send_message(
            f"⏳ You already claimed today's daily drop! Resets <t:{next_ts}:R>.",
            ephemeral=True,
        )
        return

    # Stamp date and credit reward synchronously before any await to prevent double claims
    win_lot = roll_drop_lot("daily")
    rmeta = RARITY_META[win_lot["rarity"]]
    player["last_daily_date"] = today_str
    if win_lot["kind"] == "token":
        tokens = get_chest_tokens(player)
        tokens[win_lot["chest"]] += win_lot["amount"]
        player["chest_tokens"] = tokens
    else:
        player["money"] = get_money(player) + win_lot["amount"]
    save_combat_data(data)

    gif_file, gif_url, anim_seconds = await asyncio.to_thread(
        render_drop_animation_file, "daily", win_lot
    )
    rolling_embed = discord.Embed(
        title=f"🎁 Daily Drop — {interaction.user.display_name}",
        description="Rolling today's Scrap & Chest supply...",
        color=discord.Color.dark_grey(),
    )
    rolling_embed.set_image(url=gif_url)
    await interaction.response.send_message(embed=rolling_embed, file=gif_file)

    await asyncio.sleep(max(3.6, anim_seconds + 0.35))

    new_money = get_money(player)
    new_tokens = get_chest_tokens(player)
    if win_lot["kind"] == "token":
        reward_line = (
            f"{rarity_emoji(win_lot['rarity'])} {chest_emoji(win_lot['chest'])} "
            f"**+1 Free {win_lot['label']} Token!**"
        )
    else:
        reward_line = f"{rarity_emoji(win_lot['rarity'])} **{config.fmt_money(win_lot['amount'])}!**"

    reveal_embed = discord.Embed(
        title=f"🎁 DAILY DROP — {interaction.user.display_name}",
        description=(
            f"**Reward:** {reward_line}\n\n"
            f"**Wallet:** {config.fmt_money(new_money)}\n"
            f"**Free Tokens:** {format_tokens_line(new_tokens)}"
        ),
        color=rmeta["color"],
    )
    try:
        await interaction.edit_original_response(embed=reveal_embed, attachments=[])
    except discord.HTTPException:
        pass


def format_airdrop_rates() -> str:
    total = sum(r["weight"] for r in AIRDROP_REWARDS.values()) or 1
    lines = []
    for r in AIRDROP_REWARDS.values():
        pct = round(r["weight"] * 100 / total)
        icon = chest_emoji(r["chest"]) if r["kind"] == "token" else config.CURRENCY_EMOJI
        lines.append(f"{rarity_emoji(r['rarity'])} {icon} **{r['label']}** `({pct}%)`")
    return "\n".join(lines)


def build_airdrop_spawn_embed(
    category: str = "airdrop",
    forced_lot: dict | None = None,
    scrap_amount: int | None = None,
) -> discord.Embed:
    title, color = DROP_CATEGORY_TITLES.get(category, DROP_CATEGORY_TITLES["any"])
    if category == "airdrop":
        desc = (
            "An orbital supply crate landed near the Albetri perimeter.\n"
            "**First operator to claim it gets the drop!**\n\n"
            f"**Possible Drops:**\n{format_airdrop_rates()}"
        )
    elif forced_lot is not None:
        rmeta = RARITY_META[forced_lot["rarity"]]
        desc = (
            "A special supply crate landed near the Albetri perimeter!\n"
            "**First operator to claim it gets the drop!**\n\n"
            f"**Contained Lot:** {rarity_emoji(forced_lot['rarity'])} **{forced_lot['label']}** `[{rmeta['tag']}]`"
        )
    elif category == "scrap" and scrap_amount is not None:
        desc = (
            "A Scrap cache landed near the Albetri perimeter!\n"
            "**First operator to claim it gets the drop!**\n\n"
            f"**Contained Lot:** {config.fmt_money(scrap_amount)}"
        )
    else:
        pool_desc = {
            "any": "Random **Module**, **Scrap**, **Chest Token**, or **Paint Color**!",
            "module": "A random unlockable **Robot Module**!",
            "scrap": "A random **Scrap** payout (`10–150`)!",
            "chest": f"A free {chest_emoji('supply')} **Supply** or {chest_emoji('vault')} **Vault Chest Token**!",
            "color": "A random **Body Paint** or **Energy Glow** color!",
        }[category]
        desc = (
            "A special drop landed near the Albetri perimeter!\n"
            "**First operator to claim it gets the drop!**\n\n"
            f"**Reward Pool:** {pool_desc}"
        )
    return discord.Embed(title=title, description=desc, color=color)


class SupplyDropView(discord.ui.View):
    def __init__(
        self,
        category: str = "airdrop",
        forced_lot: dict | None = None,
        scrap_amount: int | None = None,
    ):
        super().__init__(timeout=None)
        self.category = category
        self.forced_lot = forced_lot
        self.scrap_amount = scrap_amount
        self.claimed = False
        self.claimer_name: str | None = None
        self.claim_lock = asyncio.Lock()

        self.claim_btn = discord.ui.Button(
            label="Claim Drop",
            emoji="🪂",
            style=discord.ButtonStyle.success,
            row=0,
        )
        self.claim_btn.callback = self._on_claim
        self.add_item(self.claim_btn)

    async def _on_claim(self, interaction: discord.Interaction):
        async with self.claim_lock:
            if self.claimed:
                who = self.claimer_name or "another operator"
                await interaction.response.send_message(
                    f"Too late! **{who}** already claimed this drop.",
                    ephemeral=True,
                )
                return
            self.claimed = True
            self.claimer_name = interaction.user.display_name
            self.claim_btn.disabled = True
            self.claim_btn.label = f"Claimed by {interaction.user.display_name}"
            self.claim_btn.style = discord.ButtonStyle.secondary

        # Determine winning lot
        if self.forced_lot is not None:
            win_lot = self.forced_lot
        elif self.category == "scrap" and self.scrap_amount is not None:
            win_lot = make_scrap_lot(self.scrap_amount)
        else:
            win_lot = roll_drop_lot(self.category)

        rmeta = RARITY_META[win_lot["rarity"]]
        data = load_combat_data()
        player = get_player(data, interaction.user.id, interaction.user.display_name)
        kind = win_lot["kind"]
        sync_titles = False
        status_tag = ""

        if kind == "token":
            tokens = get_chest_tokens(player)
            tokens[win_lot["chest"]] += win_lot["amount"]
            player["chest_tokens"] = tokens
        elif kind == "module":
            inv = get_module_inventory(player)
            mid = win_lot["module_id"]
            is_new = mid not in inv
            inv[mid] = inv.get(mid, 0) + 1
            player["module_inventory"] = inv
            player["owned_modules"] = list(inv.keys())
            if is_new:
                record_new_module(player)
                sync_titles = True
            status_tag = "🆕 Unlocked!" if is_new else "🔁 Duplicate"
        elif kind == "color":
            ckind, cid = win_lot["color_kind"], win_lot["color_id"]
            owned_colors = get_owned_colors(player)
            is_new = cid not in owned_colors[ckind]
            if is_new:
                owned_colors[ckind].append(cid)
                player["owned_colors"] = owned_colors
            status_tag = "🆕 Unlocked!" if is_new else "🔁 Already owned"
        else:
            player["money"] = get_money(player) + win_lot["amount"]

        save_combat_data(data)

        # 1. Play CS:GO roulette spin across lots from this drop category
        gif_file, gif_url, anim_seconds = await asyncio.to_thread(
            render_drop_animation_file, self.category, win_lot
        )
        rolling_embed = discord.Embed(
            title="🪂 Opening Drop...",
            description=f"**{interaction.user.display_name}** secured the drop! Rolling reward...",
            color=discord.Color.dark_grey(),
        )
        rolling_embed.set_image(url=gif_url)
        await interaction.response.edit_message(
            embed=rolling_embed, attachments=[gif_file], view=self
        )

        # 2. Wait for the wheel to land on the center line, then reveal the prize
        await asyncio.sleep(max(3.6, anim_seconds + 0.35))

        new_money = get_money(player)
        new_tokens = get_chest_tokens(player)
        if kind == "token":
            reward_line = (
                f"{rarity_emoji(win_lot['rarity'])} {chest_emoji(win_lot['chest'])} "
                f"**+1 Free {win_lot['label']} Token!**\n"
                f"-# Used automatically before {config.CURRENCY_NAME} in `/chest`."
            )
        elif kind == "module":
            mod = MODULES[win_lot["module_id"]]
            bonus = format_module_bonus(win_lot["module_id"])
            reward_line = (
                f"{rarity_emoji(win_lot['rarity'])} **{rmeta['tag']} MODULE:** {mod['name']} `({status_tag})`\n"
                f"**Slot:** {SLOT_LABELS[mod['slot']]} • **Bonus:** `{bonus}`"
            )
        elif kind == "color":
            ckind, cid = win_lot["color_kind"], win_lot["color_id"]
            info = (BODY_COLORS if ckind == "body" else ENERGY_COLORS)[cid]
            slot_lbl = "Body Paint" if ckind == "body" else "Energy Glow"
            reward_line = (
                f"{rarity_emoji(win_lot['rarity'])} {info['emoji']} **{slot_lbl}:** {info['name']} `({status_tag})`"
            )
        else:
            reward_line = (
                f"{rarity_emoji(win_lot['rarity'])} **{config.fmt_money(win_lot['amount'])}!**"
            )

        reveal_embed = discord.Embed(
            title="🪂 DROP CLAIMED!",
            description=(
                f"**Winner:** {interaction.user.mention}\n"
                f"**Reward:** {reward_line}\n\n"
                f"**Wallet:** {config.fmt_money(new_money)}\n"
                f"**Free Tokens:** {format_tokens_line(new_tokens)}"
            ),
            color=rmeta["color"],
        )
        try:
            await interaction.edit_original_response(
                embed=reveal_embed, attachments=[], view=self
            )
        except discord.HTTPException:
            pass

        if sync_titles and interaction.guild:
            await sync_server_titles(interaction.guild)
