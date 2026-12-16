import json

import discord

from casi import config


def load_last_fight_msg_ids() -> list[int]:
    try:
        with open(config.LAST_FIGHT_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
            return [int(mid) for mid in raw] if isinstance(raw, list) else []
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return []


def save_last_fight_msg_ids(msg_ids: list[int]):
    with open(config.LAST_FIGHT_FILE, "w", encoding="utf-8") as f:
        json.dump(msg_ids, f)


def load_combat_data() -> dict:
    try:
        with open(config.DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_combat_data(data: dict):
    with open(config.DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_money(player: dict | None) -> int:
    """Scrap a player can spend. Players from before Scrap existed start with
    their unspent XP converted into Scrap, so nobody loses buying power."""
    if not player:
        return 0
    if "money" in player:
        return player["money"]
    return max(0, player.get("xp", 0) - player.get("xp_spent", 0))


def get_player(data: dict, user_id: int, display_name: str) -> dict:
    uid = str(user_id)
    if uid not in data:
        data[uid] = {}

    p = data[uid]
    p["name"] = display_name
    p.setdefault("xp", 0)
    p.setdefault("money", get_money(p))
    p.setdefault("kills", 0)
    p.setdefault("mvps", 0)
    p.setdefault("last_hits", 0)
    p.setdefault("words_typed", 0)
    p.setdefault("total_damage", 0)
    p.setdefault("best_hit", 0)
    p.setdefault("top3_hits", 0)
    p.setdefault("badges", [])
    p.setdefault("owned_modules", ["legDefault", "leftDefault", "rightDefault"])
    p.setdefault(
        "module_inventory",
        {"legDefault": 1, "leftDefault": 1, "rightDefault": 1},
    )
    p.setdefault("equipped", {"leg": "legDefault", "left": "leftDefault", "right": "rightDefault"})
    p.setdefault("owned_colors", {"body": ["white"], "energy": ["pink"]})
    p.setdefault("equipped_colors", {"body": "white", "energy": "pink"})

    return p


async def sync_server_titles(guild: discord.Guild):
    data = load_combat_data()
    if not data:
        return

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

    await assign_unique_role(config.ROLE_ALLTIME_APEX, alltime_winner_id, "[ALBETRI PRIME]")
    await assign_unique_role(config.ROLE_TOP_DAMAGE, damage_winner_id, "[HEAVY HITTER]")
    save_combat_data(data)
