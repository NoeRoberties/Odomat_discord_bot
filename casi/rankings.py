import time

import discord

from casi import config
from casi.avatar import STARTER_MODULES, get_module_inventory
from casi.storage import load_combat_data, save_combat_data

# The three leaderboards. Each one's #1 holds a live role and earns a permanent badge.
BOARDS = {
    "xp": {"label": "XP", "badge": "The Veteran"},
    "modules": {"label": "Modules", "badge": "The Collector"},
    "threats": {"label": "Threats", "badge": "The Berserker"},
}


def total_threats() -> int:
    return sum(len(tier["mobs"]) for tier in config.THREAT_TIERS.values())


def threats_vanquished(player: dict) -> int:
    """Number of different threats this player has helped defeat (only threats that still exist)."""
    known = {key for tier in config.THREAT_TIERS.values() for key in tier["mobs"]}
    return len(known & set(player.get("threats_defeated", {})))


def modules_owned(player: dict) -> int:
    return len(get_module_inventory(player))


def record_threat_defeat(player: dict, mob_key: str):
    """Counts a defeat of this threat; stamps the time when it's a new threat for the player."""
    defeated = player.setdefault("threats_defeated", {})
    if mob_key not in defeated:
        player["threats_reached_at"] = time.time()
    defeated[mob_key] = defeated.get(mob_key, 0) + 1


def record_new_module(player: dict):
    """Stamps the time the player reached their current module count (ties go to whoever got there first)."""
    player["modules_reached_at"] = time.time()


def ranked_players(data: dict, board: str) -> list[tuple[str, dict, int]]:
    """Players on a board, best first, as (user_id, player, score).
    XP: most XP. Modules / Threats: highest count, ties broken by who reached it first.
    Players from before this existed have no timestamp and count as having got there first."""
    rows = []
    for uid, p in data.items():
        if board == "xp":
            score, reached = p.get("xp", 0), 0
        elif board == "modules":
            score, reached = modules_owned(p), p.get("modules_reached_at", 0)
            if score <= len(STARTER_MODULES):
                continue  # Only starter parts: hasn't opened a chest yet
        else:
            score, reached = threats_vanquished(p), p.get("threats_reached_at", 0)
        if score > 0:
            rows.append((uid, p, score, reached))
    rows.sort(key=lambda r: (-r[2], r[3]))
    return [(uid, p, score) for uid, p, score, _ in rows]


async def sync_server_titles(guild: discord.Guild):
    """Gives each board's role to its current #1 only, and records their badge."""
    data = load_combat_data()

    async def assign_unique_role(board: str, role_id: int | None, winner_uid: str | None, badge_key: str):
        if not role_id:
            print(f"[TITLE SYNC] Skipping '{board}': role ID is not set in .env.")
            return
        role = guild.get_role(role_id)
        if not role:
            print(f"[TITLE SYNC] Skipping '{board}': role ID {role_id} not found in '{guild.name}'.")
            return
        winner_int = int(winner_uid) if winner_uid else None

        for member in list(role.members):
            if member.id != winner_int:
                try:
                    await member.remove_roles(role, reason="CASI title transferred")
                except discord.Forbidden:
                    print(
                        f"[TITLE SYNC] Missing permission to remove role '{role.name}' "
                        f"(move bot role above '{role.name}' in Server Settings -> Roles)."
                    )
                except discord.HTTPException as e:
                    print(f"[TITLE SYNC] HTTP error removing '{role.name}' from {member}: {e}")

        if winner_int:
            member = guild.get_member(winner_int)
            if member is None:
                try:
                    member = await guild.fetch_member(winner_int)
                except (discord.NotFound, discord.HTTPException) as e:
                    print(f"[TITLE SYNC] Could not find #1 member {winner_int} for '{board}': {e}")
                    member = None
            if member and role not in member.roles:
                try:
                    await member.add_roles(role, reason="CASI record achieved")
                    print(f"[TITLE SYNC] Assigned '{role.name}' to {member.display_name} ({board} #1).")
                except discord.Forbidden:
                    print(
                        f"[TITLE SYNC] Missing permission to assign role '{role.name}' "
                        f"(move bot role above '{role.name}' in Server Settings -> Roles)."
                    )
                except discord.HTTPException as e:
                    print(f"[TITLE SYNC] HTTP error assigning '{role.name}' to {member}: {e}")
            badges = data[winner_uid].setdefault("badges", [])
            if badge_key not in badges:
                badges.append(badge_key)

    roles = {
        "xp": config.ROLE_TOP_XP,
        "modules": config.ROLE_TOP_MODULES,
        "threats": config.ROLE_TOP_THREATS,
    }
    for board, role_id in roles.items():
        ranked = ranked_players(data, board)
        winner = ranked[0][0] if ranked else None
        await assign_unique_role(board, role_id, winner, BOARDS[board]["badge"])
    save_combat_data(data)

