import asyncio
import colorsys
from io import BytesIO
import os
import random

import discord
from PIL import Image, ImageDraw, ImageFont

from casi import config
from casi.emojis import chest_emoji, rarity_emoji
from casi.storage import get_money, get_player, load_combat_data, save_combat_data

MODULES_DIR = os.path.join(config.ASSETS_DIR, "module_drawings")
AVATAR_SCALE = 4  # 74x71 -> 296x284 crisp nearest-neighbor pixel art

DEFAULT_EQUIPPED = {
    "leg": "legDefault",
    "left": "leftDefault",
    "right": "rightDefault",
}
STARTER_MODULES = ["legDefault", "leftDefault", "rightDefault"]

DEFAULT_COLORS = {
    "body": "white",
    "energy": "pink",
}

# 16 Body / Chassis Paints (default white + bright pastel palette + prestige finishes)
BODY_COLORS: dict[str, dict] = {
    "white":             {"name": "Immaculate White", "rgb": None,            "cost": 0,   "emoji": "⬜"},
    "pastel_blue":       {"name": "Sky Pastel",       "rgb": (115, 185, 255), "cost": 40,  "emoji": "🩵"},
    "pastel_mint":       {"name": "Mint Foam",        "rgb": (105, 240, 192), "cost": 40,  "emoji": "🟢"},
    "pastel_peach":      {"name": "Soft Peach",       "rgb": (255, 168, 118), "cost": 40,  "emoji": "🍑"},
    "pastel_lavender":   {"name": "Soft Lavender",    "rgb": (178, 145, 255), "cost": 40,  "emoji": "🪻"},
    "pastel_rose":       {"name": "Blush Rose",       "rgb": (255, 138, 184), "cost": 40,  "emoji": "🌸"},
    "pastel_butter":     {"name": "Butter Cream",     "rgb": (255, 226, 102), "cost": 40,  "emoji": "💛"},
    "pastel_aqua":       {"name": "Glacier Aqua",     "rgb": (92, 224, 245),  "cost": 50,  "emoji": "🧊"},
    "pastel_sage":       {"name": "Desert Sage",      "rgb": (148, 224, 128), "cost": 50,  "emoji": "🌿"},
    "pastel_coral":      {"name": "Pastel Coral",     "rgb": (255, 124, 112), "cost": 50,  "emoji": "🪸"},
    "pastel_lilac":      {"name": "Dusty Lilac",      "rgb": (212, 135, 250), "cost": 50,  "emoji": "🟣"},
    "pastel_periwinkle": {"name": "Periwinkle Mist",  "rgb": (138, 156, 255), "cost": 50,  "emoji": "💙"},
    "pastel_apricot":    {"name": "Warm Apricot",     "rgb": (255, 194, 98),  "cost": 50,  "emoji": "🧡"},
    "pastel_sand":       {"name": "Albetri Sand",     "rgb": (232, 196, 142), "cost": 60,  "emoji": "🏜️"},
    "champagne_gold":    {"name": "Champagne Gold",   "rgb": (255, 214, 92),  "cost": 100, "emoji": "✨"},
    "stealth_slate":     {"name": "Stealth Slate",    "rgb": (110, 120, 142), "cost": 120, "emoji": "⬛"},
}

# 16 Energy / Visor Glow Colors (recolors visor, chest emblem & plasma modules)
ENERGY_COLORS: dict[str, dict] = {
    "pink":    {"name": "Albetri Pink",    "rgb": None,            "cost": 0,   "emoji": "🩷"},
    "cyan":    {"name": "Electric Cyan",   "rgb": (0, 229, 255),   "cost": 40,  "emoji": "🩵"},
    "crimson": {"name": "Crimson Laser",   "rgb": (255, 41, 71),   "cost": 40,  "emoji": "🔴"},
    "amber":   {"name": "Solar Amber",     "rgb": (255, 174, 0),   "cost": 40,  "emoji": "🟠"},
    "emerald": {"name": "Neon Emerald",    "rgb": (24, 232, 120),  "cost": 40,  "emoji": "🟢"},
    "cobalt":  {"name": "Cobalt Pulse",    "rgb": (46, 107, 255),  "cost": 40,  "emoji": "🔵"},
    "lime":    {"name": "Acid Lime",       "rgb": (168, 255, 26),  "cost": 40,  "emoji": "🍏"},
    "orange":  {"name": "Plasma Orange",   "rgb": (255, 98, 20),   "cost": 40,  "emoji": "🔥"},
    "violet":  {"name": "Ultraviolet",     "rgb": (143, 56, 255),  "cost": 50,  "emoji": "🟣"},
    "aqua":    {"name": "Mint Core",       "rgb": (56, 232, 198),  "cost": 50,  "emoji": "💠"},
    "coral":   {"name": "Hot Coral",       "rgb": (255, 79, 123),  "cost": 50,  "emoji": "🌺"},
    "ice":     {"name": "Glacier Blue",    "rgb": (120, 200, 255), "cost": 50,  "emoji": "❄️"},
    "magenta": {"name": "Cyber Rose",      "rgb": (255, 31, 169),  "cost": 50,  "emoji": "💖"},
    "ruby":    {"name": "Deep Ruby",       "rgb": (214, 26, 60),   "cost": 60,  "emoji": "♦️"},
    "gold":    {"name": "Radiant Gold",    "rgb": (255, 225, 74),  "cost": 80,  "emoji": "⚡"},
    "white":   {"name": "Pure White Core", "rgb": (240, 245, 255), "cost": 100, "emoji": "⚪"},
}

RARITY_META = {
    "starter": {
        "label": "Starter",
        "tag": "STARTER",
        "order": 0,
        "color": discord.Color.light_grey(),
    },
    "common": {
        "label": "Common",
        "tag": "COMMON",
        "order": 1,
        "color": discord.Color.green(),
    },
    "rare": {
        "label": "Rare",
        "tag": "RARE",
        "order": 2,
        "color": discord.Color.blue(),
    },
    "epic": {
        "label": "Epic",
        "tag": "EPIC",
        "order": 3,
        "color": discord.Color.purple(),
    },
    "legendary": {
        "label": "Legendary",
        "tag": "LEGENDARY",
        "order": 4,
        "color": discord.Color.orange(),
    },
}

# Stat bonus per module rarity (each unlockable module improves ONE stat)
RARITY_STAT_VALUES = {
    "starter":   {"damage": 0,  "crit": 0,  "earning": 0},
    "common":    {"damage": 4,  "crit": 3,  "earning": 5},
    "rare":      {"damage": 8,  "crit": 6,  "earning": 10},
    "epic":      {"damage": 13, "crit": 10, "earning": 16},
    "legendary": {"damage": 20, "crit": 15, "earning": 24},
}

# Stat bonus gained per Clearance Rank level above Tier 0
LEVEL_STAT_STEP = {"damage": 5, "crit": 1, "earning": 2}

STAT_LABELS = {
    "damage": "DMG",
    "crit": "Crit",
    "earning": "Earning",
}

# Full catalog of all 24 module sprites in assets/module_drawings/ (3 defaults + 21 unlockable)
MODULES: dict[str, dict] = {
    # --- Starter Defaults ---
    "legDefault": {"name": "Standard Legs", "slot": "leg", "rarity": "starter", "stat": None},
    "leftDefault": {"name": "Standard Left Arm", "slot": "left", "rarity": "starter", "stat": None},
    "rightDefault": {"name": "Standard Right Arm", "slot": "right", "rarity": "starter", "stat": None},
    # --- Legs ---
    "leg1": {"name": "Crawler Treads", "slot": "leg", "rarity": "epic", "stat": "damage"},
    "leg2": {"name": "Plasma Thruster", "slot": "leg", "rarity": "legendary", "stat": "crit"},
    "leg3": {"name": "Strider Legs", "slot": "leg", "rarity": "common", "stat": "crit"},
    "leg4": {"name": "Booster Greaves", "slot": "leg", "rarity": "rare", "stat": "crit"},
    "leg5": {"name": "Rover Wheels", "slot": "leg", "rarity": "common", "stat": "earning"},
    "leg6": {"name": "Titan Boots", "slot": "leg", "rarity": "rare", "stat": "damage"},
    "leg7": {"name": "Sand Flippers", "slot": "leg", "rarity": "common", "stat": "earning"},
    # --- Left Arm ---
    "left1": {"name": "Utility Claw", "slot": "left", "rarity": "common", "stat": "earning"},
    "left2": {"name": "Plasma Cannon", "slot": "left", "rarity": "epic", "stat": "damage"},
    "left3": {"name": "Heavy Pincer", "slot": "left", "rarity": "common", "stat": "damage"},
    "left4": {"name": "Plasma Blade", "slot": "left", "rarity": "legendary", "stat": "damage"},
    "left5": {"name": "Grapple Claw", "slot": "left", "rarity": "rare", "stat": "earning"},
    "left6": {"name": "Rotary Minigun", "slot": "left", "rarity": "epic", "stat": "crit"},
    "left7": {"name": "Power Fist", "slot": "left", "rarity": "rare", "stat": "damage"},
    # --- Right Arm ---
    "right1": {"name": "Mining Drill", "slot": "right", "rarity": "common", "stat": "earning"},
    "right2": {"name": "Holo-Shield", "slot": "right", "rarity": "legendary", "stat": "earning"},
    "right3": {"name": "Vibro-Blade", "slot": "right", "rarity": "rare", "stat": "crit"},
    "right4": {"name": "Arc Whip", "slot": "right", "rarity": "epic", "stat": "crit"},
    "right5": {"name": "Riot Shield", "slot": "right", "rarity": "epic", "stat": "earning"},
    "right6": {"name": "Harpoon Lance", "slot": "right", "rarity": "common", "stat": "crit"},
    "right7": {"name": "Scrap Hook", "slot": "right", "rarity": "common", "stat": "earning"},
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
        "weights": [("common", 55), ("rare", 35), ("epic", 9), ("legendary", 1)],
    },
    "vault": {
        "name": "Vault Chest",
        "cost": 150,
        "weights": [("rare", 65), ("epic", 27), ("legendary", 8)],
    },
}


def format_chest_rates(chest_key: str) -> str:
    """Build exact drop-rate text directly from CHEST_TYPES weights so it never drifts."""
    weights = CHEST_TYPES[chest_key]["weights"]
    total = sum(w for _, w in weights) or 1
    parts = []
    for rarity, w in weights:
        pct = round(w * 100 / total) if total != 100 else w
        parts.append(f"{rarity_emoji(rarity)} **{pct}%** {RARITY_META[rarity]['label']}")
    return " • ".join(parts)


# ==========================================
# PLAYER AVATAR & COLOR HELPERS
# ==========================================
def get_module_inventory(player: dict | None) -> dict[str, int]:
    """Return dict of module_id -> owned quantity (always includes starter defaults)."""
    inv: dict[str, int] = {mid: 1 for mid in STARTER_MODULES}
    if player:
        for mid in player.get("owned_modules", []):
            if mid in MODULES and mid not in inv:
                inv[mid] = 1
        for mid, qty in player.get("module_inventory", {}).items():
            if mid in MODULES and isinstance(qty, int) and qty > 0:
                inv[mid] = max(inv.get(mid, 0), qty)
    return inv


def get_chest_tokens(player: dict | None) -> dict[str, int]:
    """Return stackable free chest token counts for supply & vault chests."""
    tokens = {"supply": 0, "vault": 0}
    if player:
        raw = player.get("chest_tokens", {})
        if isinstance(raw, dict):
            for key in ("supply", "vault"):
                val = raw.get(key, 0)
                if isinstance(val, int) and val > 0:
                    tokens[key] = val
    return tokens


def format_tokens_line(tokens: dict[str, int]) -> str:
    return (
        f"{chest_emoji('supply')} Supply: **×{tokens['supply']}** • "
        f"{chest_emoji('vault')} Vault: **×{tokens['vault']}**"
    )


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


def get_owned_colors(player: dict | None) -> dict[str, list[str]]:
    owned_body = [DEFAULT_COLORS["body"]]
    owned_energy = [DEFAULT_COLORS["energy"]]
    if player:
        raw = player.get("owned_colors", {})
        for cid in raw.get("body", []):
            if cid in BODY_COLORS and cid not in owned_body:
                owned_body.append(cid)
        for cid in raw.get("energy", []):
            if cid in ENERGY_COLORS and cid not in owned_energy:
                owned_energy.append(cid)
    return {"body": owned_body, "energy": owned_energy}


def get_equipped_colors(player: dict | None) -> dict[str, str]:
    owned = get_owned_colors(player)
    raw = player.get("equipped_colors", {}) if player else {}
    body = raw.get("body", DEFAULT_COLORS["body"])
    energy = raw.get("energy", DEFAULT_COLORS["energy"])
    if body not in owned["body"]:
        body = DEFAULT_COLORS["body"]
    if energy not in owned["energy"]:
        energy = DEFAULT_COLORS["energy"]
    return {"body": body, "energy": energy}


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


def get_module_bonus(mid: str) -> tuple[str | None, int]:
    """Return (stat_key, bonus_pct) for a module."""
    mod = MODULES.get(mid)
    if not mod:
        return None, 0
    stat = mod.get("stat")
    if not stat:
        return None, 0
    val = RARITY_STAT_VALUES.get(mod["rarity"], {}).get(stat, 0)
    return stat, val


def format_module_bonus(mid: str) -> str:
    stat, val = get_module_bonus(mid)
    if not stat or val <= 0:
        return "No bonus"
    return f"+{val}% {STAT_LABELS[stat]}"


def get_player_combat_stats(player: dict | None) -> dict[str, int]:
    """Compute total Damage %, Crit %, and Earning % from rank level + equipped modules."""
    xp = player.get("xp", 0) if player else 0
    level = config.get_rank_level(xp)
    stats = {
        "level": level,
        "damage": level * LEVEL_STAT_STEP["damage"],
        "crit": level * LEVEL_STAT_STEP["crit"],
        "earning": level * LEVEL_STAT_STEP["earning"],
    }
    equipped = get_equipped(player)
    for mid in equipped.values():
        stat, val = get_module_bonus(mid)
        if stat in stats:
            stats[stat] += val
    return stats


def format_unit_stats_line(stats: dict[str, int]) -> str:
    return (
        f"⚔️ **+{stats['damage']}%** DMG • "
        f"💥 **{stats['crit']}%** Crit • "
        f"🔩 **+{stats['earning']}%** Earning"
    )


def roll_chest_module(chest_key: str) -> str:
    """Roll a random module from the chest (duplicates allowed and kept in inventory)."""
    chest = CHEST_TYPES[chest_key]
    rarities = [r for r, _ in chest["weights"]]
    weights = [w for _, w in chest["weights"]]
    rolled_rarity = random.choices(rarities, weights=weights, k=1)[0]

    tier_pool = [mid for mid, m in MODULES.items() if m["rarity"] == rolled_rarity]
    return random.choice(tier_pool)


# ==========================================
# PIXEL-ART LAYER COMPOSITOR & RECOLORING
# ==========================================
def apply_color_palette(
    img: Image.Image,
    body_color_id: str = "white",
    energy_color_id: str = "pink",
) -> Image.Image:
    """Dynamically recolor white/light-gray armor plates and pink-purple energy glow."""
    body_rgb = BODY_COLORS.get(body_color_id, BODY_COLORS["white"])["rgb"]
    energy_rgb = ENERGY_COLORS.get(energy_color_id, ENERGY_COLORS["pink"])["rgb"]
    if body_rgb is None and energy_rgb is None:
        return img

    out = img.copy()
    px = out.load()
    w, h = out.size

    eh = es = ev = 0.0
    if energy_rgb is not None:
        eh, es, ev = colorsys.rgb_to_hsv(
            energy_rgb[0] / 255.0, energy_rgb[1] / 255.0, energy_rgb[2] / 255.0
        )
    br = bg = bb = 1.0
    if body_rgb is not None:
        br, bg, bb = body_rgb[0] / 255.0, body_rgb[1] / 255.0, body_rgb[2] / 255.0

    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            hue, sat, val = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            is_energy = (0.74 <= hue <= 0.97) and (sat >= 0.14)
            if is_energy:
                if energy_rgb is not None:
                    if es < 0.08:
                        new_v = min(1.0, 0.55 + 0.45 * val)
                        nr, ng, nb = colorsys.hsv_to_rgb(eh, es * sat, new_v)
                    else:
                        new_s = min(1.0, sat * (es / 0.85))
                        new_v = min(1.0, val * (0.45 + 0.55 * ev))
                        nr, ng, nb = colorsys.hsv_to_rgb(eh, new_s, new_v)
                    px[x, y] = (round(nr * 255), round(ng * 255), round(nb * 255), a)
            elif body_rgb is not None and sat < 0.14:
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                if lum > 115:
                    t = min(1.0, (lum - 115.0) / 45.0)
                    px[x, y] = (
                        round(r + (r * br - r) * t),
                        round(g + (g * bg - g) * t),
                        round(b + (b * bb - b) * t),
                        a,
                    )
    return out


def render_avatar_file(
    equipped: dict[str, str],
    colors: dict[str, str] | None = None,
    prefix: str = "avatar",
) -> tuple[discord.File, str]:
    """Composite torso + equipped modules, apply paint colors, and upscale 4x nearest-neighbor."""
    torso_path = os.path.join(MODULES_DIR, "torso.png")
    torso = Image.open(torso_path).convert("RGBA")
    w, h = torso.size

    leg_id = equipped["leg"]
    left_id = equipped["left"]
    right_id = equipped["right"]
    body_cid = (colors or DEFAULT_COLORS).get("body", DEFAULT_COLORS["body"])
    energy_cid = (colors or DEFAULT_COLORS).get("energy", DEFAULT_COLORS["energy"])

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for fname in (f"{leg_id}.png", "torso.png", f"{left_id}.png", f"{right_id}.png"):
        layer_path = os.path.join(MODULES_DIR, fname)
        if os.path.isfile(layer_path):
            layer = Image.open(layer_path).convert("RGBA")
            canvas = Image.alpha_composite(canvas, layer)

    painted = apply_color_palette(canvas, body_cid, energy_cid)
    upscaled = painted.resize((w * AVATAR_SCALE, h * AVATAR_SCALE), Image.Resampling.NEAREST)
    buf = BytesIO()
    upscaled.save(buf, format="PNG", optimize=True)
    buf.seek(0)

    # Unique filename per loadout+color prevents Discord CDN showing stale cached embeds on edit
    filename = f"{prefix}_{leg_id}_{left_id}_{right_id}_{body_cid}_{energy_cid}.png"
    return discord.File(buf, filename=filename), f"attachment://{filename}"


# ==========================================
# CS:GO-STYLE CHEST ROULETTE ANIMATION
# ==========================================
ROULETTE_W = 440
ROULETTE_H = 148
ROULETTE_CARD_W = 92
ROULETTE_CARD_H = 112
ROULETTE_CARD_GAP = 8
ROULETTE_PITCH = ROULETTE_CARD_W + ROULETTE_CARD_GAP
ROULETTE_TRACK_TOP = 18

ROULETTE_RARITY_PALETTE = {
    "common": {  # tier_c (Green)
        "bg": (22, 62, 34),
        "bg_top": (32, 92, 50),
        "border": (56, 178, 92),
        "highlight": (175, 255, 195),
        "strip": (62, 214, 108),
    },
    "rare": {  # tier_b (Blue)
        "bg": (20, 46, 86),
        "bg_top": (30, 68, 126),
        "border": (58, 136, 232),
        "highlight": (175, 222, 255),
        "strip": (68, 158, 255),
    },
    "epic": {  # tier_a (Purple)
        "bg": (48, 22, 78),
        "bg_top": (72, 34, 114),
        "border": (148, 72, 224),
        "highlight": (232, 180, 255),
        "strip": (186, 104, 255),
    },
    "legendary": {  # tier_s (Orange)
        "bg": (84, 42, 12),
        "bg_top": (124, 62, 18),
        "border": (238, 132, 34),
        "highlight": (255, 218, 145),
        "strip": (255, 148, 42),
    },
}


def _load_roulette_font(size: int) -> ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/google-carlito-fonts/Carlito-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.isfile(path):
            return ImageFont.truetype(path, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def render_roulette_card_shell(
    rarity: str,
    label: str,
    icon: Image.Image | None,
    font_label: ImageFont.ImageFont,
    highlight: bool = False,
) -> Image.Image:
    """Render one CS:GO-style rarity card with a centered icon and label."""
    rc = ROULETTE_RARITY_PALETTE.get(rarity, ROULETTE_RARITY_PALETTE["common"])
    card = Image.new("RGBA", (ROULETTE_CARD_W, ROULETTE_CARD_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)

    d.rounded_rectangle([0, 0, ROULETTE_CARD_W - 1, ROULETTE_CARD_H - 1], radius=6, fill=rc["bg"])
    d.rounded_rectangle([2, 2, ROULETTE_CARD_W - 3, ROULETTE_CARD_H - 28], radius=4, fill=rc["bg_top"])
    bcol = rc["highlight"] if highlight else rc["border"]
    d.rounded_rectangle(
        [0, 0, ROULETTE_CARD_W - 1, ROULETTE_CARD_H - 1],
        radius=6,
        outline=bcol,
        width=2 if highlight else 1,
    )
    d.rectangle([2, ROULETTE_CARD_H - 8, ROULETTE_CARD_W - 3, ROULETTE_CARD_H - 2], fill=rc["strip"])

    if icon is not None:
        ix = (ROULETTE_CARD_W - icon.width) // 2
        iy = (ROULETTE_CARD_H - 26 - icon.height) // 2 + 2
        card.alpha_composite(icon, (ix, iy))

    text = label
    while d.textlength(text, font=font_label) > ROULETTE_CARD_W - 10 and len(text) > 4:
        text = text[:-2].rstrip() + "."
    tw = d.textlength(text, font=font_label)
    d.text(((ROULETTE_CARD_W - tw) / 2, ROULETTE_CARD_H - 22), text, fill=(242, 245, 250), font=font_label)
    return card


def _render_roulette_card(
    mid: str,
    font_label: ImageFont.ImageFont,
    highlight: bool = False,
) -> Image.Image:
    mod = MODULES[mid]
    icon = None
    sprite_path = os.path.join(MODULES_DIR, f"{mid}.png")
    if os.path.isfile(sprite_path):
        sprite = Image.open(sprite_path).convert("RGBA")
        bbox = sprite.getbbox()
        if bbox:
            sprite = sprite.crop(bbox)
        sw, sh = sprite.size
        scale = max(1, min(3, min(68 // max(1, sw), 68 // max(1, sh))))
        icon = sprite.resize((sw * scale, sh * scale), Image.Resampling.NEAREST)
    return render_roulette_card_shell(mod["rarity"], mod["name"], icon, font_label, highlight=highlight)


def encode_roulette_gif(
    header_text: str,
    cards: list[Image.Image],
    win_idx: int,
    win_highlight_card: Image.Image,
    filename_prefix: str,
) -> tuple[discord.File, str, float]:
    """Scroll a sequence of pre-rendered cards past the gold center needle and encode as GIF."""
    font_header = _load_roulette_font(10)
    total_cards = len(cards)

    strip = Image.new("RGBA", (total_cards * ROULETTE_PITCH, ROULETTE_CARD_H), (0, 0, 0, 0))
    for i, card in enumerate(cards):
        strip.alpha_composite(card, (i * ROULETTE_PITCH, 0))

    frame_overlay = Image.new("RGBA", (ROULETTE_W, ROULETTE_H), (0, 0, 0, 0))
    od = ImageDraw.Draw(frame_overlay)
    od.rectangle([0, 0, ROULETTE_W - 1, ROULETTE_TRACK_TOP - 1], fill=(20, 22, 28, 255))
    od.rectangle([0, ROULETTE_TRACK_TOP + ROULETTE_CARD_H, ROULETTE_W - 1, ROULETTE_H - 1], fill=(20, 22, 28, 255))
    for i in range(18):
        alpha = int(210 * (1 - i / 18.0))
        od.line([(i, ROULETTE_TRACK_TOP), (i, ROULETTE_TRACK_TOP + ROULETTE_CARD_H - 1)], fill=(16, 18, 23, alpha))
        od.line(
            [(ROULETTE_W - 1 - i, ROULETTE_TRACK_TOP), (ROULETTE_W - 1 - i, ROULETTE_TRACK_TOP + ROULETTE_CARD_H - 1)],
            fill=(16, 18, 23, alpha),
        )
    od.rectangle([0, 0, ROULETTE_W - 1, ROULETTE_H - 1], outline=(62, 68, 82, 255), width=2)
    od.line([(0, ROULETTE_TRACK_TOP - 1), (ROULETTE_W - 1, ROULETTE_TRACK_TOP - 1)], fill=(50, 56, 68, 255))
    od.line(
        [(0, ROULETTE_TRACK_TOP + ROULETTE_CARD_H), (ROULETTE_W - 1, ROULETTE_TRACK_TOP + ROULETTE_CARD_H)],
        fill=(50, 56, 68, 255),
    )
    od.text((12, 3), header_text, fill=(175, 185, 202, 255), font=font_header)

    cx = ROULETTE_W // 2
    od.line([(cx, 12), (cx, ROULETTE_H - 13)], fill=(255, 214, 56, 235), width=2)
    od.polygon([(cx - 7, 4), (cx + 7, 4), (cx, 14)], fill=(255, 214, 56, 255))
    od.polygon([(cx - 7, ROULETTE_H - 5), (cx + 7, ROULETTE_H - 5), (cx, ROULETTE_H - 15)], fill=(255, 214, 56, 255))

    start_x = 2 * ROULETTE_PITCH + ROULETTE_CARD_W // 2
    jitter = random.randint(-14, 14)
    end_x = win_idx * ROULETTE_PITCH + ROULETTE_CARD_W // 2 + jitter

    num_move_frames = 42
    frames: list[Image.Image] = []
    durations: list[int] = []
    prev_center = None

    def _compose_frame(source_strip: Image.Image, center_x: int) -> Image.Image:
        canvas = Image.new("RGBA", (ROULETTE_W, ROULETTE_H), (22, 25, 32, 255))
        left = center_x - cx
        canvas.alpha_composite(source_strip.crop((left, 0, left + ROULETTE_W, ROULETTE_CARD_H)), (0, ROULETTE_TRACK_TOP))
        canvas.alpha_composite(frame_overlay)
        return canvas.convert("P", palette=Image.Palette.ADAPTIVE, colors=128)

    for f in range(num_move_frames):
        t = f / (num_move_frames - 1)
        ease = 1.0 - (1.0 - t) ** 3.6
        cur_center = round(start_x + (end_x - start_x) * ease)
        dur = 45 + int(55 * (t ** 2))
        if cur_center == prev_center and frames:
            durations[-1] += dur
            continue
        prev_center = cur_center
        frames.append(_compose_frame(strip, cur_center))
        durations.append(dur)

    win_strip = strip.copy()
    win_strip.alpha_composite(win_highlight_card, (win_idx * ROULETTE_PITCH, 0))
    frames.append(_compose_frame(win_strip, end_x))
    durations.append(1300)

    buf = BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=1,
        optimize=True,
    )
    buf.seek(0)
    total_seconds = sum(durations) / 1000.0
    filename = f"{filename_prefix}_{random.randint(1000, 9999)}.gif"
    return discord.File(buf, filename=filename), f"attachment://{filename}", total_seconds


def render_chest_animation_file(
    chest_key: str,
    dropped_id: str,
) -> tuple[discord.File, str, float]:
    """Render an animated CS:GO-style horizontal case roulette GIF landing on dropped_id."""
    cfg = CHEST_TYPES[chest_key]
    font_label = _load_roulette_font(11)

    total_cards = 36
    win_idx = 30
    strip_ids = [roll_chest_module(chest_key) for _ in range(total_cards)]
    strip_ids[win_idx] = dropped_id

    card_cache = {mid: _render_roulette_card(mid, font_label, highlight=False) for mid in set(strip_ids)}
    cards = [card_cache[mid] for mid in strip_ids]
    win_card = _render_roulette_card(dropped_id, font_label, highlight=True)
    return encode_roulette_gif(
        f"{cfg['name'].upper()} // DECRYPTING DROP...",
        cards,
        win_idx,
        win_card,
        f"case_{chest_key}_{dropped_id}",
    )


# ==========================================
# EMBED BUILDERS
# ==========================================
def build_avatar_embed(
    target: discord.abc.User,
    player: dict | None,
) -> tuple[discord.Embed, discord.File]:
    equipped = get_equipped(player)
    colors = get_equipped_colors(player)
    owned = get_owned_modules(player)
    best_rarity = highest_equipped_rarity(equipped)
    xp = player.get("xp", 0) if player else 0
    rank_title, _, _, _ = config.get_rank_info(xp)

    file, img_url = render_avatar_file(equipped, colors)

    slot_lines = []
    for slot in ("left", "right", "leg"):
        mid = equipped[slot]
        mod = MODULES[mid]
        bonus = format_module_bonus(mid)
        bonus_txt = f" `({bonus})`" if bonus != "No bonus" else ""
        slot_lines.append(
            f"**{SLOT_LABELS[slot]}:** {rarity_emoji(mod['rarity'])} {mod['name']}{bonus_txt}"
        )

    b_info = BODY_COLORS[colors["body"]]
    e_info = ENERGY_COLORS[colors["energy"]]
    paint_line = (
        f"**Paint:** {b_info['emoji']} {b_info['name']} • "
        f"{e_info['emoji']} {e_info['name']}"
    )
    stats_line = f"**Unit Stats:** {format_unit_stats_line(get_player_combat_stats(player))}"

    embed = discord.Embed(
        title=f"🤖 {target.display_name}'s Unit",
        description=f"**Clearance:** `{rank_title}`\n\n" + "\n".join(slot_lines) + f"\n{paint_line}\n\n{stats_line}",
        color=RARITY_META[best_rarity]["color"],
    )
    embed.set_image(url=img_url)
    return embed, file


def build_chest_menu_embed(user: discord.abc.User, player: dict | None) -> discord.Embed:
    avail = get_money(player)
    tokens = get_chest_tokens(player)
    owned = get_owned_modules(player)
    supply = CHEST_TYPES["supply"]
    vault = CHEST_TYPES["vault"]

    embed = discord.Embed(
        title="Albetri Module Chests",
        description=(
            f"Spend {config.CURRENCY_NAME} (or free Chest Tokens) to unlock new robot modules.\n\n"
            f"**Your {config.CURRENCY_NAME}:** {config.fmt_money(avail)}\n"
            f"**Free Chest Tokens:** {format_tokens_line(tokens)}\n"
            f"**Modules Collected:** `{len(owned)}/{len(MODULES)}`"
        ),
        color=discord.Color.gold(),
    )
    embed.add_field(
        name=f"{supply['name']} — {config.fmt_money(supply['cost'])}",
        value=f"{chest_emoji('supply')} {format_chest_rates('supply')}",
        inline=False,
    )
    embed.add_field(
        name=f"{vault['name']} — {config.fmt_money(vault['cost'])}",
        value=f"{chest_emoji('vault')} {format_chest_rates('vault')}",
        inline=False,
    )
    return embed


def build_garage_embed(
    user: discord.abc.User,
    player: dict | None,
    tab: str = "modules",
    preview_colors: dict[str, str] | None = None,
) -> tuple[discord.Embed, discord.File]:
    equipped = get_equipped(player)
    owned = get_owned_modules(player)
    eq_colors = get_equipped_colors(player)
    owned_colors = get_owned_colors(player)
    shown_colors = preview_colors or eq_colors
    best_rarity = highest_equipped_rarity(equipped)
    avail = get_money(player)

    file, img_url = render_avatar_file(equipped, shown_colors, prefix="garage")

    if tab == "paint":
        b_id = shown_colors["body"]
        e_id = shown_colors["energy"]
        b_info = BODY_COLORS[b_id]
        e_info = ENERGY_COLORS[e_id]
        b_owned = b_id in owned_colors["body"]
        e_owned = e_id in owned_colors["energy"]

        b_status = "`OWNED`" if b_owned else f"`PREVIEW` — {config.fmt_money(b_info['cost'])}"
        e_status = "`OWNED`" if e_owned else f"`PREVIEW` — {config.fmt_money(e_info['cost'])}"

        embed = discord.Embed(
            title=f"🎨 Paint Shop — {user.display_name}",
            description=(
                "Pick any pastel **Body Paint** or glowing **Energy Color** below to preview it live on your robot.\n\n"
                f"**Body Paint:** {b_info['emoji']} {b_info['name']} {b_status}\n"
                f"**Energy / Visor:** {e_info['emoji']} {e_info['name']} {e_status}\n\n"
                f"**Your {config.CURRENCY_NAME}:** {config.fmt_money(avail)}"
            ),
            color=discord.Color.teal(),
        )
        embed.set_image(url=img_url)
        return embed, file

    slot_lines = []
    for slot in ("left", "right", "leg"):
        mid = equipped[slot]
        mod = MODULES[mid]
        bonus = format_module_bonus(mid)
        bonus_txt = f" `({bonus})`" if bonus != "No bonus" else ""
        slot_lines.append(
            f"**{SLOT_LABELS[slot]}:** {rarity_emoji(mod['rarity'])} {mod['name']}{bonus_txt}"
        )

    b_info = BODY_COLORS[eq_colors["body"]]
    e_info = ENERGY_COLORS[eq_colors["energy"]]
    slot_lines.append(
        f"**Paint:** {b_info['emoji']} {b_info['name']} • {e_info['emoji']} {e_info['name']}"
    )
    stats_line = f"**Unit Stats:** {format_unit_stats_line(get_player_combat_stats(player))}"

    embed = discord.Embed(
        title=f"🔧 Unit Garage — {user.display_name}",
        description=(
            "Select unlocked modules below, or switch to **Paint Shop** to customize colors.\n\n"
            + "\n".join(slot_lines)
            + f"\n\n{stats_line}"
        ),
        color=RARITY_META[best_rarity]["color"],
    )
    embed.set_image(url=img_url)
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
        self.rolling = False
        self._rebuild_buttons()

    def _set_rolling_buttons(self, chest_key: str):
        """Temporarily disable chest controls while the roulette animation plays."""
        self.clear_items()
        cfg = CHEST_TYPES[chest_key]
        btn = discord.ui.Button(
            label=f"Opening {cfg['name']}...",
            style=discord.ButtonStyle.secondary,
            disabled=True,
            row=0,
        )
        self.add_item(btn)

    def _rebuild_buttons(self):
        self.clear_items()
        data = load_combat_data()
        player = data.get(str(self.user_id))
        avail = get_money(player)
        tokens = get_chest_tokens(player)
        equipped = get_equipped(player)

        for chest_key, style in (
            ("supply", discord.ButtonStyle.primary),
            ("vault", discord.ButtonStyle.success),
        ):
            cfg = CHEST_TYPES[chest_key]
            tok_count = tokens[chest_key]
            label = (
                f"Open {cfg['name']} (FREE Token • {tok_count} left)"
                if tok_count > 0
                else f"Open {cfg['name']} ({cfg['cost']} {config.CURRENCY_NAME})"
            )
            btn = discord.ui.Button(
                label=label,
                emoji=chest_emoji(chest_key),
                style=style,
                disabled=(tok_count <= 0 and avail < cfg["cost"]),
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
        if self.rolling:
            await interaction.response.send_message(
                "Already opening a chest — wait for the roll to finish!", ephemeral=True
            )
            return

        cfg = CHEST_TYPES[chest_key]
        data = load_combat_data()
        player = get_player(data, self.user_id, self.user_name)
        avail = get_money(player)
        tokens = get_chest_tokens(player)
        use_token = tokens[chest_key] > 0

        if not use_token and avail < cfg["cost"]:
            await interaction.response.send_message(
                f"Not enough {config.CURRENCY_NAME} or tokens (need {config.fmt_money(cfg['cost'])}, you have {config.fmt_money(avail)}).",
                ephemeral=True,
            )
            return

        self.rolling = True
        try:
            inv = get_module_inventory(player)

            if use_token:
                tokens[chest_key] -= 1
                player["chest_tokens"] = tokens
                cost_note = "1 Free Token"
            else:
                player["money"] = avail - cfg["cost"]
                player["chest_tokens"] = tokens
                cost_note = f"-{cfg['cost']} {config.CURRENCY_NAME}"

            dropped_id = roll_chest_module(chest_key)
            is_dup = dropped_id in inv
            mod = MODULES[dropped_id]
            rmeta = RARITY_META[mod["rarity"]]

            inv[dropped_id] = inv.get(dropped_id, 0) + 1
            player["module_inventory"] = inv
            player["owned_modules"] = list(inv.keys())
            self.last_dropped_id = dropped_id

            if not is_dup:
                # Local import: casi.rankings imports this module
                from casi.rankings import record_new_module
                record_new_module(player)

            save_combat_data(data)

            # 1. Play CS:GO-style horizontal roulette animation before revealing the drop
            gif_file, gif_url, anim_seconds = await asyncio.to_thread(
                render_chest_animation_file, chest_key, dropped_id
            )
            rolling_embed = discord.Embed(
                title=f"Opening {cfg['name']}...",
                description=(
                    f"{chest_emoji(chest_key)} Decrypting module drop (`{cost_note}`)...\n"
                    "Watch the center line!"
                ),
                color=discord.Color.dark_grey(),
            )
            rolling_embed.set_image(url=gif_url)

            self._set_rolling_buttons(chest_key)
            await interaction.response.edit_message(
                embed=rolling_embed, attachments=[gif_file], view=self
            )

            # Wait for the animation to decelerate and lock on the center needle
            await asyncio.sleep(max(3.6, anim_seconds + 0.35))

            # 2. Reveal the winning drop on the player's painted robot preview
            preview_eq = get_equipped(player)
            preview_eq[mod["slot"]] = dropped_id
            colors = get_equipped_colors(player)
            preview_file, preview_url = render_avatar_file(preview_eq, colors, prefix="drop")

            new_avail = get_money(player)
            new_tokens = get_chest_tokens(player)
            drop_title = "🔁 DUPLICATE MODULE" if is_dup else "🆕 NEW MODULE"
            bonus = format_module_bonus(dropped_id)
            token_note = (
                f"\n**Remaining Tokens:** {format_tokens_line(new_tokens)}"
                if (new_tokens["supply"] > 0 or new_tokens["vault"] > 0)
                else ""
            )
            embed = discord.Embed(
                title=drop_title,
                description=(
                    f"{rarity_emoji(mod['rarity'])} **{rmeta['tag']} MODULE:** {mod['name']}\n"
                    f"**Slot:** {SLOT_LABELS[mod['slot']]}\n"
                    f"**Bonus:** `{bonus}`\n\n"
                    f"**Remaining Scraps:** {config.fmt_money(new_avail)}{token_note}"
                ),
                color=rmeta["color"],
            )
            embed.set_image(url=preview_url)

            self._rebuild_buttons()
            try:
                await interaction.edit_original_response(
                    embed=embed, attachments=[preview_file], view=self
                )
            except discord.HTTPException:
                pass

            # Always keep Modules #1 title synced (even if manually stripped earlier)
            if interaction.guild:
                from casi.rankings import sync_server_titles
                await sync_server_titles(interaction.guild)
        finally:
            self.rolling = False


class GarageView(discord.ui.View):
    def __init__(self, user_id: int, user_name: str, tab: str = "modules"):
        super().__init__(timeout=180)
        self.user_id = user_id
        self.user_name = user_name
        self.tab = tab
        data = load_combat_data()
        self.preview_colors = get_equipped_colors(data.get(str(user_id)))
        self._rebuild()

    def _rebuild(self):
        self.clear_items()
        data = load_combat_data()
        player = data.get(str(self.user_id))

        if self.tab == "paint":
            self._build_paint_controls(player)
        else:
            self._build_module_controls(player)

        # Row 3: Modules / Paint Shop tab switcher
        mod_btn = discord.ui.Button(
            label="Modules",
            emoji="🔧",
            style=discord.ButtonStyle.primary if self.tab == "modules" else discord.ButtonStyle.secondary,
            disabled=(self.tab == "modules"),
            row=3,
        )
        paint_btn = discord.ui.Button(
            label="Paint Shop",
            emoji="🎨",
            style=discord.ButtonStyle.primary if self.tab == "paint" else discord.ButtonStyle.secondary,
            disabled=(self.tab == "paint"),
            row=3,
        )

        async def _switch_tab(interaction: discord.Interaction, target_tab: str):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message(
                    "Open your own garage with `/garage`.", ephemeral=True
                )
                return
            self.tab = target_tab
            d = load_combat_data()
            p = d.get(str(self.user_id))
            self.preview_colors = get_equipped_colors(p)
            self._rebuild()
            embed, file = build_garage_embed(
                interaction.user, p, tab=self.tab, preview_colors=self.preview_colors
            )
            await interaction.response.edit_message(embed=embed, attachments=[file], view=self)

        mod_btn.callback = lambda i: _switch_tab(i, "modules")
        paint_btn.callback = lambda i: _switch_tab(i, "paint")
        self.add_item(mod_btn)
        self.add_item(paint_btn)

    def _build_module_controls(self, player: dict | None):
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
                bonus = format_module_bonus(mid)
                desc = f"{rmeta['label']} • {bonus}" if bonus != "No bonus" else rmeta["label"]
                options.append(
                    discord.SelectOption(
                        label=mod["name"],
                        value=mid,
                        description=desc,
                        emoji=discord.PartialEmoji.from_str(rarity_emoji(mod["rarity"])),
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

                self._rebuild()
                embed, file = build_garage_embed(interaction.user, p, tab="modules")
                await interaction.response.edit_message(
                    embed=embed, attachments=[file], view=self
                )

            select.callback = _select_cb
            self.add_item(select)

    def _build_paint_controls(self, player: dict | None):
        owned_colors = get_owned_colors(player)
        avail = get_money(player)

        # Row 0: Body Paint Select | Row 1: Energy Color Select
        for row_idx, (zone, catalog, placeholder) in enumerate(
            (
                ("body", BODY_COLORS, "Choose Body Paint (Pastels & Finishes)..."),
                ("energy", ENERGY_COLORS, "Choose Energy / Visor Color..."),
            )
        ):
            options = []
            for cid, cinfo in catalog.items():
                is_owned = cid in owned_colors[zone]
                desc = "Owned" if is_owned else f"Buy for {cinfo['cost']} {config.CURRENCY_NAME}"
                options.append(
                    discord.SelectOption(
                        label=cinfo["name"],
                        value=cid,
                        description=desc,
                        emoji=cinfo["emoji"],
                        default=(self.preview_colors[zone] == cid),
                    )
                )

            select = discord.ui.Select(
                placeholder=placeholder,
                options=options,
                row=row_idx,
            )

            async def _color_cb(interaction: discord.Interaction, z=zone, sel=select):
                if interaction.user.id != self.user_id:
                    await interaction.response.send_message(
                        "Open your own garage with `/garage`.", ephemeral=True
                    )
                    return
                chosen_cid = sel.values[0]
                d = load_combat_data()
                p = get_player(d, self.user_id, self.user_name)
                oc = get_owned_colors(p)

                self.preview_colors[z] = chosen_cid
                # If already owned, equip & persist immediately!
                if chosen_cid in oc[z]:
                    ec = get_equipped_colors(p)
                    ec[z] = chosen_cid
                    p["equipped_colors"] = ec
                    save_combat_data(d)

                self._rebuild()
                embed, file = build_garage_embed(
                    interaction.user, p, tab="paint", preview_colors=self.preview_colors
                )
                await interaction.response.edit_message(
                    embed=embed, attachments=[file], view=self
                )

            select.callback = _color_cb
            self.add_item(select)

        # Row 2: Buy buttons for any previewed unowned colors
        unowned_body = self.preview_colors["body"] not in owned_colors["body"]
        unowned_energy = self.preview_colors["energy"] not in owned_colors["energy"]

        if unowned_body:
            b_cid = self.preview_colors["body"]
            b_info = BODY_COLORS[b_cid]
            buy_body = discord.ui.Button(
                label=f"Buy Body: {b_info['name']} ({b_info['cost']} {config.CURRENCY_NAME})",
                style=discord.ButtonStyle.success,
                disabled=avail < b_info["cost"],
                row=2,
            )
            buy_body.callback = lambda i, c=b_cid: self._handle_buy_color(i, "body", c)
            self.add_item(buy_body)

        if unowned_energy:
            e_cid = self.preview_colors["energy"]
            e_info = ENERGY_COLORS[e_cid]
            buy_energy = discord.ui.Button(
                label=f"Buy Energy: {e_info['name']} ({e_info['cost']} {config.CURRENCY_NAME})",
                style=discord.ButtonStyle.success,
                disabled=avail < e_info["cost"],
                row=2,
            )
            buy_energy.callback = lambda i, c=e_cid: self._handle_buy_color(i, "energy", c)
            self.add_item(buy_energy)

        if unowned_body or unowned_energy:
            reset_btn = discord.ui.Button(
                label="Reset Preview",
                style=discord.ButtonStyle.secondary,
                row=2,
            )

            async def _reset_cb(interaction: discord.Interaction):
                if interaction.user.id != self.user_id:
                    await interaction.response.send_message(
                        "Open your own garage with `/garage`.", ephemeral=True
                    )
                    return
                d = load_combat_data()
                p = d.get(str(self.user_id))
                self.preview_colors = get_equipped_colors(p)
                self._rebuild()
                embed, file = build_garage_embed(
                    interaction.user, p, tab="paint", preview_colors=self.preview_colors
                )
                await interaction.response.edit_message(
                    embed=embed, attachments=[file], view=self
                )

            reset_btn.callback = _reset_cb
            self.add_item(reset_btn)

    async def _handle_buy_color(self, interaction: discord.Interaction, zone: str, cid: str):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "Open your own garage with `/garage`.", ephemeral=True
            )
            return

        catalog = BODY_COLORS if zone == "body" else ENERGY_COLORS
        cinfo = catalog[cid]

        d = load_combat_data()
        p = get_player(d, self.user_id, self.user_name)
        oc = get_owned_colors(p)
        avail = get_money(p)

        if cid in oc[zone]:
            ec = get_equipped_colors(p)
            ec[zone] = cid
            p["equipped_colors"] = ec
            save_combat_data(d)
        else:
            if avail < cinfo["cost"]:
                await interaction.response.send_message(
                    f"Not enough {config.CURRENCY_NAME} (need {config.fmt_money(cinfo['cost'])}, you have {config.fmt_money(avail)}).",
                    ephemeral=True,
                )
                return
            p["money"] = avail - cinfo["cost"]
            oc[zone].append(cid)
            p["owned_colors"] = oc
            ec = get_equipped_colors(p)
            ec[zone] = cid
            p["equipped_colors"] = ec
            save_combat_data(d)

        self.preview_colors[zone] = cid
        self._rebuild()
        embed, file = build_garage_embed(
            interaction.user, p, tab="paint", preview_colors=self.preview_colors
        )
        embed.title = f"✅ Unlocked & Equipped {cinfo['name']}!"
        await interaction.response.edit_message(embed=embed, attachments=[file], view=self)
