import discord
from discord import app_commands

from casi import config
from casi.storage import load_combat_data
from casi.ui import (
    LeaderboardView,
    RoleView,
    build_game_guide_embed,
    build_leaderboard_embed,
    build_stats_embed,
)


def register_commands(bot):
    # ==========================================
    # 1. CUSTOM WELCOME MESSAGE
    # ==========================================
    @bot.event
    async def on_member_join(member: discord.Member):
        if not config.WELCOME_CHANNEL_ID:
            return
        channel = member.guild.get_channel(config.WELCOME_CHANNEL_ID)
        if not channel:
            return

        embed = discord.Embed(
            title=f"👋 Welcome to {member.guild.name}",
            description=(
                f"Hey {member.mention}, glad you made it.\n\n"
                "📜 Check out the rules channel to get oriented.\n"
                "🔔 Grab your ping roles so you don't miss devlogs, playtests, or threat alerts."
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
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def post_rules(interaction: discord.Interaction):
        if interaction.channel_id != config.RULES_CHANNEL_ID:
            await interaction.response.send_message(
                f"This command can only be used in <#{config.RULES_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="📜 Server Rules",
            description="Welcome to the community. Follow these to keep things fun for everyone:",
            color=discord.Color.gold(),
        )
        embed.add_field(
            name="1. 🤝 Be Respectful",
            value="No harassment, hate speech, or personal attacks.",
            inline=False,
        )
        embed.add_field(
            name="2. 📌 Keep Channels On-Topic",
            value="Post bug reports and suggestions in their dedicated channels.",
            inline=False,
        )
        embed.add_field(
            name="3. 🚫 No Spam or Self-Promo",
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
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def post_roles(interaction: discord.Interaction):
        if interaction.channel_id != config.RULES_CHANNEL_ID:
            await interaction.response.send_message(
                f"This command can only be used in <#{config.RULES_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="🔔 Choose Your Roles",
            description="Click a button below to toggle your notification roles.",
            color=discord.Color.teal(),
        )
        await interaction.channel.send(embed=embed, view=RoleView())
        await interaction.response.send_message("Role menu posted!", ephemeral=True)

    # ==========================================
    # 4. THREAT INTERCEPTION COMMANDS
    # ==========================================
    @bot.tree.command(
        name="spawn_mob",
        description="[Admin] Spawn a threat encounter immediately for testing",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        tier="Mob tier to spawn (leave empty for random)",
        skip_countdown="Skip the 20s Join Fight registration window and start combat solo immediately",
    )
    @app_commands.choices(
        tier=[
            app_commands.Choice(name="Random", value="random"),
            app_commands.Choice(name="Class-I: Rogue Drone", value="drone"),
            app_commands.Choice(name="Class-II: Dune Stalker", value="stalker"),
            app_commands.Choice(name="Class-III: Corrupted Siege Core (Boss)", value="siege"),
        ]
    )
    async def spawn_mob(
        interaction: discord.Interaction,
        tier: app_commands.Choice[str] | None = None,
        skip_countdown: bool = False,
    ):
        if interaction.channel_id != config.PUZZLE_CHANNEL_ID:
            await interaction.response.send_message(
                f"Threats can only be spawned in <#{config.PUZZLE_CHANNEL_ID}>.",
                ephemeral=True,
            )
            return

        tier_key = None if (tier is None or tier.value == "random") else tier.value
        started, info = await bot.start_encounter(
            interaction.channel,
            tier_key=tier_key,
            skip_countdown=skip_countdown,
            initiator=interaction.user,
        )
        if not started:
            await interaction.response.send_message(info, ephemeral=True)
            return

        mob_name = config.MOB_TIERS[info]["name"]
        await interaction.response.send_message(
            f"🚨 Spawn initiated: **{mob_name}** (`{info}`).", ephemeral=True
        )

    @bot.tree.command(
        name="leaderboard",
        description="View top Albetri operators by XP or total damage",
    )
    @app_commands.describe(scope="Choose which ranking to view")
    @app_commands.choices(
        scope=[
            app_commands.Choice(name="All-Time XP", value="alltime"),
            app_commands.Choice(name="Daily XP", value="daily"),
            app_commands.Choice(name="Most Damage", value="damage"),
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

        mode = scope.value if scope else "alltime"
        embed = build_leaderboard_embed(mode, load_combat_data())
        await interaction.response.send_message(embed=embed, view=LeaderboardView(mode))

    @bot.tree.command(
        name="stats",
        description="Inspect an operator's XP, rank, streak, and combat records",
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
        embed = build_stats_embed(target, load_combat_data())
        if not embed:
            await interaction.response.send_message(
                f"**{target.display_name}** has no combat records yet.", ephemeral=True
            )
            return

        await interaction.response.send_message(embed=embed)

    # ==========================================
    # 5. GAME GUIDE, HELP & MODERATION COMMANDS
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
