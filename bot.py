import asyncio
import random

import discord
from discord.ext import commands

from casi import config
from casi.commands import register_commands
from casi.emojis import load_app_emojis
from casi.encounter import MobEncounter, pick_random_mob
from casi.rankings import sync_server_titles
from casi.storage import (
    load_last_fight_msg_ids,
    save_last_fight_msg_ids,
)
from casi.ui import PostFightView


class GameBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True  # Required to read typed words in the game channel
        super().__init__(command_prefix="!", intents=intents)

        self.active_encounter: MobEncounter | None = None
        self.encounter_lock = asyncio.Lock()
        self.encounter_idle_event = asyncio.Event()
        self.encounter_idle_event.set()
        self.spawner_task: asyncio.Task | None = None
        self.previous_fight_msg_ids: list[int] = load_last_fight_msg_ids()

    @staticmethod
    async def _clear_fight_messages(channel: discord.TextChannel, msg_ids: list[int]):
        if not msg_ids:
            return
        unique_ids = list(dict.fromkeys(msg_ids))
        for i in range(0, len(unique_ids), 100):
            chunk = unique_ids[i : i + 100]
            if len(chunk) >= 2:
                try:
                    await channel.delete_messages([discord.Object(id=mid) for mid in chunk])
                    continue
                except (discord.HTTPException, discord.Forbidden, AttributeError):
                    pass
            for mid in chunk:
                try:
                    await channel.get_partial_message(mid).delete()
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass

    async def setup_hook(self):
        await load_app_emojis(self)
        self.add_view(PostFightView())
        if self.spawner_task is None or self.spawner_task.done():
            self.spawner_task = asyncio.create_task(self.auto_spawn_loop())
        await self.tree.sync()

    async def on_ready(self):
        print(f"Logged in as {self.user} (ID: {self.user.id})")
        for guild in self.guilds:
            await sync_server_titles(guild)

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        enc = self.active_encounter
        if enc and enc.active and message.channel.id == enc.channel.id:
            await enc.handle_message(message)

    async def start_encounter(
        self,
        channel: discord.TextChannel,
        tier_key: str | None = None,
        skip_countdown: bool = False,
        initiator: discord.Member | None = None,
        mob_key: str | None = None,
    ) -> tuple[bool, str]:
        async with self.encounter_lock:
            if self.active_encounter and self.active_encounter.active:
                return False, "A threat encounter is already active in this channel."

            mob_key = mob_key or pick_random_mob(tier_key)
            if mob_key is None:
                if tier_key:
                    return False, f"Tier {tier_key} has no threats yet."
                return False, "No threats are configured yet."

            # Clear the entire previous fight right as a new threat spawns
            old_ids = list(self.previous_fight_msg_ids)
            self.previous_fight_msg_ids = []
            save_last_fight_msg_ids([])

            encounter = MobEncounter(channel, mob_key)
            self.active_encounter = encounter
            self.encounter_idle_event.clear()
            self.previous_fight_msg_ids = encounter.encounter_msg_ids

        async def _runner():
            try:
                if old_ids:
                    await self._clear_fight_messages(channel, old_ids)
                await encounter.run(skip_countdown=skip_countdown, initiator=initiator)
            finally:
                if self.active_encounter is encounter:
                    self.active_encounter = None
                    self.encounter_idle_event.set()

        asyncio.create_task(_runner())
        return True, mob_key

    async def auto_spawn_loop(self):
        await self.wait_until_ready()
        while not self.is_closed():
            # Wait for any active fight (auto or /spawn_mob) to end before starting the respawn timer
            await self.encounter_idle_event.wait()
            wait_seconds = random.randint(config.SPAWN_MIN_SECONDS, config.SPAWN_MAX_SECONDS)
            await asyncio.sleep(wait_seconds)
            if not self.encounter_idle_event.is_set() or (
                self.active_encounter and self.active_encounter.active
            ):
                continue
            if not config.PUZZLE_CHANNEL_ID:
                continue
            channel = self.get_channel(config.PUZZLE_CHANNEL_ID)
            if isinstance(channel, discord.TextChannel):
                await self.start_encounter(channel)


bot = GameBot()
register_commands(bot)

if __name__ == "__main__":
    bot.run(config.BOT_TOKEN)
