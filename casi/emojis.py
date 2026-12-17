"""Custom icons shown as Discord emojis: threat tiers and module rarities.

Every PNG in assets/tiers/ becomes an application emoji named after
its file (tier_c, rarity_starter, ...). At startup the bot uploads the ones its application
doesn't have yet, so a new icon only needs to be dropped in the folder. To replace an
icon that's already uploaded, delete its emoji in the Developer Portal (your application >
Emojis) and restart the bot.

Custom emojis don't render in embed titles, author names or footers: use them in
descriptions, field values, plain messages and select menus.
"""

import os

import discord

from casi import config

ICON_FOLDER = "tiers"

# Module rarities reuse the tier icons; only Starter has its own (assets/tiers/rarity_starter.png)
RARITY_ICONS = {
    "starter": "rarity_starter",
    "common": "tier_c",
    "rare": "tier_b",
    "epic": "tier_a",
    "legendary": "tier_s",
}

# Shown when an icon is missing or couldn't be uploaded
TIER_FALLBACK = {"C": "🟩", "B": "🟦", "A": "🟪", "S": "🟧", "GOD": "🟥"}
CHEST_FALLBACK = {"supply": "📦", "vault": "💎"}
RARITY_FALLBACK = {
    "starter": "⚪",
    "common": "🟩",
    "rare": "🟦",
    "epic": "🟪",
    "legendary": "🟧",
}

# Filled at startup: emoji name -> "<:name:id>"
APP_EMOJIS: dict[str, str] = {}


def _icon_files() -> dict[str, str]:
    path = os.path.join(config.ASSETS_DIR, ICON_FOLDER)
    if not os.path.isdir(path):
        return {}
    return {
        fname[:-4]: os.path.join(path, fname)
        for fname in sorted(os.listdir(path))
        if fname.endswith(".png")
    }


async def load_app_emojis(client: discord.Client):
    """Uploads missing icons as application emojis, then remembers all of them."""
    try:
        existing = {e.name: e for e in await client.fetch_application_emojis()}
    except discord.HTTPException as e:
        print(f"Could not fetch application emojis, using fallback icons: {e}")
        return

    for name, path in _icon_files().items():
        emoji = existing.get(name)
        if emoji is None:
            try:
                with open(path, "rb") as f:
                    emoji = await client.create_application_emoji(name=name, image=f.read())
                print(f"Uploaded application emoji :{name}:")
            except discord.HTTPException as e:
                print(f"Could not upload emoji :{name}: ({e}), using fallback icon")
                continue
        APP_EMOJIS[name] = str(emoji)


def tier_emoji(tier_key: str) -> str:
    return APP_EMOJIS.get(f"tier_{tier_key.lower()}", TIER_FALLBACK.get(tier_key, "⬜"))


def rarity_emoji(rarity: str) -> str:
    return APP_EMOJIS.get(RARITY_ICONS.get(rarity, ""), RARITY_FALLBACK.get(rarity, "⬜"))


def chest_emoji(chest_key: str) -> str:
    return APP_EMOJIS.get(f"chest_{chest_key}", CHEST_FALLBACK.get(chest_key, "📦"))
