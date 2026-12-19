import asyncio
import os
import random

import discord
from PIL import Image, ImageDraw

from casi import config
from casi.avatar import (
    RARITY_META,
    _load_roulette_font,
    encode_roulette_gif,
    format_tokens_line,
    get_chest_tokens,
    render_roulette_card_shell,
)
from casi.emojis import chest_emoji, rarity_emoji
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


def roll_airdrop_reward() -> str:
    keys = list(AIRDROP_REWARDS.keys())
    weights = [AIRDROP_REWARDS[k]["weight"] for k in keys]
    return random.choices(keys, weights=weights, k=1)[0]


def _draw_bolt_sprite(size: int, rim_rgb: tuple[int, int, int]) -> Image.Image:
    """Draw a crisp 14x14 pixel-art steel nut/bolt icon with highlight."""
    s = 14
    fg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    # Outer metallic hex nut silhouette
    d.polygon([(4, 2), (9, 2), (12, 5), (12, 8), (9, 11), (4, 11), (1, 8), (1, 5)], fill=(120, 132, 148, 255))
    d.polygon([(4, 3), (9, 3), (11, 5), (11, 8), (9, 10), (4, 10), (2, 8), (2, 5)], fill=rim_rgb + (255,))
    # Center socket hole
    d.rectangle([5, 5, 8, 8], fill=(32, 36, 44, 255))
    # Dark 1px outline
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


def _get_airdrop_icon(reward_key: str) -> Image.Image | None:
    cfg = AIRDROP_REWARDS[reward_key]
    if cfg["kind"] == "token":
        path = os.path.join(config.ASSETS_DIR, "tiers", f"chest_{cfg['chest']}.png")
        if os.path.isfile(path):
            im = Image.open(path).convert("RGBA")
            bbox = im.getbbox()
            if bbox:
                im = im.crop(bbox)
            scale = max(1, min(64 // max(1, im.width), 64 // max(1, im.height)))
            if im.width > 64 or im.height > 64:
                return im.resize((60, int(60 * im.height / im.width)), Image.Resampling.NEAREST)
            return im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
        return None

    amt = cfg["amount"]
    canvas = Image.new("RGBA", (64, 60), (0, 0, 0, 0))
    if amt <= 10:
        bolt = _draw_bolt_sprite(34, (175, 192, 212))
        canvas.alpha_composite(bolt, (15, 13))
    elif amt <= 20:
        bolt = _draw_bolt_sprite(28, (186, 204, 224))
        canvas.alpha_composite(bolt, (7, 19))
        canvas.alpha_composite(bolt, (28, 12))
    elif amt <= 50:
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


def render_airdrop_animation_file(reward_key: str) -> tuple[discord.File, str, float]:
    """Render CS:GO-style horizontal airdrop roulette landing on reward_key."""
    font_label = _load_roulette_font(11)
    total_cards = 36
    win_idx = 30
    strip_keys = [roll_airdrop_reward() for _ in range(total_cards)]
    strip_keys[win_idx] = reward_key

    icon_cache = {k: _get_airdrop_icon(k) for k in set(strip_keys)}
    card_cache = {
        k: render_roulette_card_shell(
            AIRDROP_REWARDS[k]["rarity"],
            AIRDROP_REWARDS[k]["label"],
            icon_cache[k],
            font_label,
            highlight=False,
        )
        for k in set(strip_keys)
    }
    cards = [card_cache[k] for k in strip_keys]
    win_cfg = AIRDROP_REWARDS[reward_key]
    win_card = render_roulette_card_shell(
        win_cfg["rarity"],
        win_cfg["label"],
        icon_cache[reward_key],
        font_label,
        highlight=True,
    )
    return encode_roulette_gif(
        "SUPPLY AIRDROP // OPENING CRATE...",
        cards,
        win_idx,
        win_card,
        f"airdrop_{reward_key}",
    )


def format_airdrop_rates() -> str:
    total = sum(r["weight"] for r in AIRDROP_REWARDS.values()) or 1
    lines = []
    for r in AIRDROP_REWARDS.values():
        pct = round(r["weight"] * 100 / total)
        icon = (
            chest_emoji(r["chest"])
            if r["kind"] == "token"
            else config.CURRENCY_EMOJI
        )
        lines.append(f"{rarity_emoji(r['rarity'])} {icon} **{r['label']}** `({pct}%)`")
    return "\n".join(lines)


def build_airdrop_spawn_embed() -> discord.Embed:
    return discord.Embed(
        title="🪂 SUPPLY AIRDROP DETECTED",
        description=(
            "An orbital supply crate landed near the Albetri perimeter.\n"
            "**First operator to claim it gets the drop!**\n\n"
            f"**Possible Drops:**\n{format_airdrop_rates()}"
        ),
        color=discord.Color.gold(),
    )


class SupplyDropView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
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
                    f"Too late! **{who}** already claimed this supply drop.",
                    ephemeral=True,
                )
                return
            self.claimed = True
            self.claimer_name = interaction.user.display_name
            self.claim_btn.disabled = True
            self.claim_btn.label = f"Claimed by {interaction.user.display_name}"
            self.claim_btn.style = discord.ButtonStyle.secondary

        # Credit the winner immediately so rewards are persisted before animation completes
        reward_key = roll_airdrop_reward()
        cfg = AIRDROP_REWARDS[reward_key]
        rmeta = RARITY_META[cfg["rarity"]]

        data = load_combat_data()
        player = get_player(data, interaction.user.id, interaction.user.display_name)
        if cfg["kind"] == "token":
            tokens = get_chest_tokens(player)
            tokens[cfg["chest"]] += cfg["amount"]
            player["chest_tokens"] = tokens
        else:
            player["money"] = get_money(player) + cfg["amount"]
        save_combat_data(data)

        # 1. Play CS:GO roulette spin across the 6 drop types
        gif_file, gif_url, anim_seconds = await asyncio.to_thread(
            render_airdrop_animation_file, reward_key
        )
        rolling_embed = discord.Embed(
            title="🪂 Opening Supply Airdrop...",
            description=f"**{interaction.user.display_name}** secured the crate! Rolling reward...",
            color=discord.Color.dark_grey(),
        )
        rolling_embed.set_image(url=gif_url)
        await interaction.response.edit_message(
            embed=rolling_embed, attachments=[gif_file], view=self
        )

        # 2. Wait for the wheel to stop on the center line, then reveal the winner's loot
        await asyncio.sleep(max(3.6, anim_seconds + 0.35))

        new_money = get_money(player)
        new_tokens = get_chest_tokens(player)
        if cfg["kind"] == "token":
            chest_name = cfg["label"]
            reward_line = (
                f"{rarity_emoji(cfg['rarity'])} {chest_emoji(cfg['chest'])} "
                f"**+1 Free {chest_name} Token!**\n"
                f"-# Used automatically before {config.CURRENCY_NAME} in `/chest`."
            )
        else:
            reward_line = (
                f"{rarity_emoji(cfg['rarity'])} **{config.fmt_money(cfg['amount'])}!**"
            )

        reveal_embed = discord.Embed(
            title="🪂 SUPPLY DROP CLAIMED!",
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
