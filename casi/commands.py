import discord
from discord import app_commands

from casi import config
from casi.emojis import rarity_emoji, tier_emoji
from casi.avatar import (
    MODULES,
    RARITY_META,
    ChestView,
    GarageView,
    build_avatar_embed,
    build_chest_menu_embed,
    build_garage_embed,
    get_module_inventory,
)
from casi.rankings import record_new_module, sync_server_titles
from casi.storage import get_money, get_player, load_combat_data, save_combat_data
from casi.ui import (
    LeaderboardView,
    build_game_guide_embed,
    build_index_embed,
    build_leaderboard_embed,
    build_stats_embed,
)


def register_commands(bot):
    # ==========================================
    # 1. CUSTOM WELCOME MESSAGE
    # ==========================================
    @bot.event
    async def on_member_join(member: discord.Member):
        if config.DEFAULT_ROLE_ID and not member.bot:
            role = member.guild.get_role(config.DEFAULT_ROLE_ID)
            if role and role not in member.roles:
                try:
                    await member.add_roles(role, reason="Default join role")
                except (discord.Forbidden, discord.HTTPException) as e:
                    print(f"[JOIN ROLE] Could not assign default role to {member}: {e}")

        if not config.WELCOME_CHANNEL_ID:
            return
        channel = member.guild.get_channel(config.WELCOME_CHANNEL_ID)
        if not channel:
            return

        embed = discord.Embed(
            title=f"👋 Welcome to {member.guild.name}",
            description=(
                f"Hey {member.mention}, glad you made it."
            ),
            color=discord.Color.blurple(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)

        await channel.send(embed=embed)

    # ==========================================
    # 2. THREAT INTERCEPTION COMMANDS
    # ==========================================
    @bot.tree.command(
        name="spawn_mob",
        description="[Admin] Spawn a threat encounter immediately for testing",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        tier="Threat tier to spawn, a random mob is picked in it (leave empty for random)",
        mob="Specific threat to spawn (overrides tier)",
        skip_countdown="Skip the Join Fight registration window and start combat solo immediately",
    )
    @app_commands.choices(
        tier=[
            app_commands.Choice(name="Random", value="random"),
            *[
                app_commands.Choice(name=tier["label"], value=key)
                for key, tier in config.THREAT_TIERS.items()
            ],
        ]
    )
    async def spawn_mob(
        interaction: discord.Interaction,
        tier: app_commands.Choice[str] | None = None,
        mob: str | None = None,
        skip_countdown: bool = False,
    ):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"Threats can only be spawned in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        if mob is not None and config.find_mob(mob) is None:
            await interaction.response.send_message(
                f"Unknown threat `{mob}`. Pick one from the list.", ephemeral=True
            )
            return

        tier_key = None if (tier is None or tier.value == "random") else tier.value
        started, info = await bot.start_encounter(
            interaction.channel,
            tier_key=tier_key,
            skip_countdown=skip_countdown,
            initiator=interaction.user,
            mob_key=mob,
        )
        if not started:
            await interaction.response.send_message(info, ephemeral=True)
            return

        tier_key, _, mob = config.find_mob(info)
        await interaction.response.send_message(
            f"🚨 Spawn initiated: **{mob['name']}** ({tier_emoji(tier_key)} **{config.THREAT_TIERS[tier_key]['label']}**).",
            ephemeral=True,
        )

    @bot.tree.command(
        name="spawn_drop",
        description="[Admin] Spawn a supply airdrop crate immediately for testing",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def spawn_drop(interaction: discord.Interaction):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"Supply drops can only be spawned in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return
        await bot.spawn_airdrop(interaction.channel)
        await interaction.response.send_message("🪂 Supply airdrop dropped!", ephemeral=True)

    @spawn_mob.autocomplete("mob")
    async def spawn_mob_autocomplete(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        # Only list threats from the chosen tier, if one was picked
        chosen_tier = getattr(interaction.namespace, "tier", None)
        query = current.lower()
        choices = []
        for tier_key, tier in config.THREAT_TIERS.items():
            if chosen_tier not in (None, "random") and tier_key != chosen_tier:
                continue
            for mob_key, mob in tier["mobs"].items():
                label = f"{tier['label']}: {mob['name']}"
                if query in label.lower() or query in mob_key:
                    choices.append(app_commands.Choice(name=label, value=mob_key))
        return choices[:25]  # Discord shows at most 25 suggestions

    @bot.tree.command(
        name="leaderboard",
        description="View the top operators by XP, modules collected or threats vanquished",
    )
    @app_commands.describe(scope="Choose which ranking to view")
    @app_commands.choices(
        scope=[
            app_commands.Choice(name="XP", value="xp"),
            app_commands.Choice(name="Modules", value="modules"),
            app_commands.Choice(name="Threats", value="threats"),
        ]
    )
    async def leaderboard(
        interaction: discord.Interaction,
        scope: app_commands.Choice[str] | None = None,
    ):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"The leaderboard can only be viewed in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        mode = scope.value if scope else "xp"
        embed = build_leaderboard_embed(mode, load_combat_data())
        await interaction.response.send_message(embed=embed, view=LeaderboardView(mode))
        if interaction.guild:
            await sync_server_titles(interaction.guild)

    @bot.tree.command(
        name="stats",
        description="Inspect an operator's XP, rank, and combat records",
    )
    @app_commands.describe(player="The operator to inspect (leave empty for your own stats)")
    async def stats(interaction: discord.Interaction, player: discord.Member | None = None):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"Operator stats can only be checked in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        target = player or interaction.user
        result = build_stats_embed(target, load_combat_data())
        if not result:
            await interaction.response.send_message(
                f"**{target.display_name}** has no combat records yet.", ephemeral=True
            )
            return

        embed, avatar_file = result
        await interaction.response.send_message(embed=embed, file=avatar_file)

    @bot.tree.command(
        name="index",
        description="See which threats an operator has vanquished",
    )
    @app_commands.describe(player="The operator to inspect (leave empty for your own index)")
    async def index(interaction: discord.Interaction, player: discord.Member | None = None):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"The threat index can only be checked in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        target = player or interaction.user
        await interaction.response.send_message(embed=build_index_embed(target, load_combat_data()))

    # ==========================================
    # 5. CUSTOM ROBOT AVATAR, CHESTS & GARAGE
    # ==========================================
    @bot.tree.command(
        name="avatar",
        description="Display your (or another player's) custom robot avatar anywhere in the server",
    )
    @app_commands.describe(player="The operator whose robot to display (leave empty for your own)")
    async def avatar(interaction: discord.Interaction, player: discord.Member | None = None):
        target = player or interaction.user
        data = load_combat_data()
        embed, avatar_file = build_avatar_embed(target, data.get(str(target.id)))
        await interaction.response.send_message(embed=embed, file=avatar_file)

    @bot.tree.command(
        name="chest",
        description="Spend Scrap to open module chests for your robot avatar",
    )
    async def chest(interaction: discord.Interaction):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"Module chests can only be opened in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        data = load_combat_data()
        embed = build_chest_menu_embed(interaction.user, data.get(str(interaction.user.id)))
        view = ChestView(interaction.user.id, interaction.user.display_name)
        await interaction.response.send_message(embed=embed, view=view)

    @bot.tree.command(
        name="garage",
        description="Equip unlocked arms and legs onto your custom robot avatar",
    )
    async def garage(interaction: discord.Interaction):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"The garage can only be accessed in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        data = load_combat_data()
        embed, avatar_file = build_garage_embed(interaction.user, data.get(str(interaction.user.id)))
        view = GarageView(interaction.user.id, interaction.user.display_name)
        await interaction.response.send_message(embed=embed, file=avatar_file, view=view)

    # ==========================================
    # 3. GAME GUIDE, HELP & MODERATION COMMANDS
    # ==========================================
    @bot.tree.command(name="post_guide", description="[Admin] Post the pinned Threat Interception guide")
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def post_guide(interaction: discord.Interaction):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"This command can only be used in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        await interaction.channel.send(embed=build_game_guide_embed())
        await interaction.response.send_message(
            "Game guide posted! Remember to pin it.", ephemeral=True
        )

    @bot.tree.command(name="help", description="View the Threat Interception rules and commands")
    async def help_command(interaction: discord.Interaction):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"Game commands can only be used in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(embed=build_game_guide_embed(), ephemeral=True)

    @bot.tree.command(name="clear", description="Bulk-delete recent messages in this channel (max 100)")
    @app_commands.describe(amount="Number of recent messages to delete (1–100)")
    @app_commands.checks.has_permissions(manage_messages=True)
    async def clear(
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 100] = 100,
    ):
        await interaction.response.defer(ephemeral=True)
        # Skips pinned messages (like your field manual) and ignores messages >14 days old
        deleted = await interaction.channel.purge(
            limit=amount, check=lambda m: not m.pinned, bulk=True
        )
        await interaction.followup.send(
            f"🧹 Cleared **{len(deleted)}** messages (pinned messages kept).",
            ephemeral=True,
        )

    @bot.tree.command(
        name="give",
        description="[Admin] Give Scrap, XP, or a module to a player",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        player="Operator to receive the item",
        item="Scrap, XP, or module name/ID",
        quantity="Amount of Scrap or XP to give (default: 1)",
    )
    async def give_command(
        interaction: discord.Interaction,
        player: discord.Member,
        item: str,
        quantity: app_commands.Range[int, 1, 1_000_000] = 1,
    ):
        if player.bot:
            await interaction.response.send_message(
                "Bots cannot hold player inventory or stats.", ephemeral=True
            )
            return

        raw_item = item.strip()
        key = raw_item.lower()

        # Resolve module by exact ID or case-insensitive module name
        module_id = None
        if raw_item in MODULES:
            module_id = raw_item
        else:
            for mid, mod in MODULES.items():
                if mid.lower() == key or mod["name"].lower() == key:
                    module_id = mid
                    break

        if key not in ("scrap", "xp", "all_modules") and module_id is None:
            await interaction.response.send_message(
                f"Unknown item `{item}`. Pick Scrap, XP, or a module from the autocomplete list.",
                ephemeral=True,
            )
            return

        data = load_combat_data()
        target = get_player(data, player.id, player.display_name)
        reply = ""
        sync_titles = False

        if key == "scrap":
            target["money"] = get_money(target) + quantity
            save_combat_data(data)
            reply = (
                f"✅ Gave **{config.fmt_money(quantity)}** to **{player.display_name}** "
                f"(now **{config.fmt_money(target['money'])}**)."
            )
        elif key == "xp":
            target["xp"] = target.get("xp", 0) + quantity
            save_combat_data(data)
            rank_title, _, _, _ = config.get_rank_info(target["xp"])
            reply = (
                f"✅ Gave **+{quantity:,} XP** to **{player.display_name}** "
                f"(now **{target['xp']:,} XP** • `{rank_title}`)."
            )
            sync_titles = True
        elif key == "all_modules":
            inv = get_module_inventory(target)
            added = 0
            for mid in MODULES:
                if mid not in inv:
                    inv[mid] = 1
                    added += 1
            target["module_inventory"] = inv
            target["owned_modules"] = list(inv.keys())
            if added > 0:
                record_new_module(target)
            save_combat_data(data)
            reply = f"✅ Unlocked all **{len(MODULES)}** modules for **{player.display_name}** ({added} new)."
            sync_titles = True
        else:
            mod = MODULES[module_id]
            rmeta = RARITY_META[mod["rarity"]]
            inv = get_module_inventory(target)
            is_new = module_id not in inv
            inv[module_id] = inv.get(module_id, 0) + quantity
            target["module_inventory"] = inv
            target["owned_modules"] = list(inv.keys())
            if is_new:
                record_new_module(target)
            save_combat_data(data)
            status_note = "Unlocked" if is_new else "Already owned"
            reply = (
                f"✅ Gave {rarity_emoji(mod['rarity'])} **{mod['name']}** `[{rmeta['tag']}]` "
                f"to **{player.display_name}** ({status_note})."
            )
            sync_titles = is_new

        await interaction.response.send_message(reply, ephemeral=True)
        if sync_titles and interaction.guild:
            await sync_server_titles(interaction.guild)

    @give_command.autocomplete("item")
    async def give_item_autocomplete(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        query = current.lower()
        choices: list[app_commands.Choice[str]] = [
            app_commands.Choice(name="🔩 Scrap (Currency)", value="scrap"),
            app_commands.Choice(name="✨ XP (Rank Experience)", value="xp"),
            app_commands.Choice(name="🔧 All Modules (Unlock All)", value="all_modules"),
        ]
        for mid, mod in MODULES.items():
            if mod["rarity"] == "starter":
                continue
            rmeta = RARITY_META[mod["rarity"]]
            choices.append(
                app_commands.Choice(name=f"[{rmeta['tag']}] {mod['name']}", value=mid)
            )
        if query:
            choices = [c for c in choices if query in c.name.lower() or query in c.value.lower()]
        return choices[:25]
