import asyncio
import random
import time

import discord

from casi import config
from casi.avatar import get_player_combat_stats
from casi.storage import (
    get_money,
    get_player,
    load_combat_data,
    save_combat_data,
    save_last_fight_msg_ids,
)
from casi.rankings import record_threat_defeat, sync_server_titles
from casi.ui import (
    PostFightView,
    get_threat_sprite,
    get_threat_sprite_url,
    get_tier_icon,
    get_tier_icon_url,
    make_hp_bar,
    obfuscate_word,
)


def pick_random_mob(tier_key: str | None = None) -> str | None:
    """Rolls a tier by weight (or uses the given one), then a random mob in it.
    Tiers without mobs are skipped. Returns the mob key, or None if there is none."""
    if tier_key is None:
        tiers = [k for k, t in config.THREAT_TIERS.items() if t["mobs"]]
        if not tiers:
            return None
        weights = [config.THREAT_TIERS[k]["weight"] for k in tiers]
        tier_key = random.choices(tiers, weights=weights, k=1)[0]
    mobs = list(config.THREAT_TIERS[tier_key]["mobs"].keys())
    return random.choice(mobs) if mobs else None


class RegistrationView(discord.ui.View):
    def __init__(self, encounter: "MobEncounter", end_ts: int):
        super().__init__(timeout=config.REGISTRATION_SECONDS + 5)
        self.encounter = encounter
        self.end_ts = end_ts

    def disable_all(self):
        for item in self.children:
            item.disabled = True

    @discord.ui.button(label="Join Fight", style=discord.ButtonStyle.success)
    async def join_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.encounter.registration_open:
            await interaction.response.send_message(
                "Registration window has closed.", ephemeral=True
            )
            return

        uid = interaction.user.id
        if uid in self.encounter.registered_units:
            await interaction.response.send_message(
                "You are already locked in for this interception.", ephemeral=True
            )
            return

        self.encounter.registered_units[uid] = interaction.user.display_name
        self.encounter.enrolled_ids.add(uid)
        await interaction.response.edit_message(
            embed=self.encounter.build_registration_embed(self.end_ts),
            view=self,
        )


class MobEncounter:
    def __init__(self, channel: discord.TextChannel, mob_key: str):
        self.channel = channel
        self.mob_key = mob_key
        self.tier_key, self.tier, self.mob = config.find_mob(mob_key)
        self.sprite_key: str = self.mob.get("sprite", mob_key)

        self.max_hp: int = self.mob["hp"]
        self.hp: int = self.max_hp
        self.round_num: int = 0
        self.idle_rounds: int = 0
        self.active: bool = True
        self.registration_open: bool = False
        self.accepting_input: bool = False

        # Registered active squad: uid -> display_name
        self.registered_units: dict[int, str] = {}
        # Immutable roster of players who registered before combat began
        self.enrolled_ids: set[int] = set()
        self.consecutive_misses: dict[int, int] = {}

        self.current_word: str = ""
        self.used_words: set[str] = set()
        self.round_start_ts: float = 0.0
        self.round_end_unix: int = 0
        self.round_hits: list[dict] = []
        self.round_submitted_ids: set[int] = set()
        self.encounter_msg_ids: list[int] = []
        self.round_completed_early: bool = False
        self.last_turn_damage: int = 0
        self.paste_blocked_count: int = 0
        self.prev_summary: str | None = None
        self.active_msg: discord.Message | None = None

        # Per-player fight stats: uid -> dict
        self.participants: dict[int, dict] = {}
        self.last_hitter_id: int | None = None  # Player who landed the killing blow
        self.round_done_event = asyncio.Event()
        self.input_lock = asyncio.Lock()

    def _track_msg(self, message: discord.Message):
        if message.id not in self.encounter_msg_ids:
            self.encounter_msg_ids.append(message.id)
            save_last_fight_msg_ids(self.encounter_msg_ids)

    @staticmethod
    async def _react_safe(message: discord.Message, emoji: str):
        try:
            await message.add_reaction(emoji)
        except (discord.HTTPException, discord.Forbidden):
            pass

    async def _refresh_active_embed_safe(self):
        msg = self.active_msg
        if msg is None or not self.accepting_input or self.round_done_event.is_set():
            return
        try:
            await msg.edit(embed=self.build_round_embed(self.prev_summary))
        except discord.HTTPException:
            pass

    def apply_squad_scaling(self):
        squad_size = max(1, len(self.registered_units))
        if squad_size > 1:
            self.max_hp = round(self.mob["hp"] * (1.0 + 0.45 * (squad_size - 1)))
            self.hp = self.max_hp

    def pick_word(self) -> str:
        pool = [w for w in self.tier["words"] if w not in self.used_words]
        if not pool:
            self.used_words.clear()
            pool = list(self.tier["words"])
        choice = random.choice(pool)
        self.used_words.add(choice)
        return choice

    async def handle_message(self, message: discord.Message):
        if not self.active:
            return
        if message.author.bot or message.channel.id != self.channel.id:
            return

        # Keep player messages visible during/after this fight, and clear them when the next threat spawns
        self._track_msg(message)

        if not self.accepting_input:
            return

        uid = message.author.id
        cleaned = " ".join(message.content.strip().lower().split())

        # Strictly block unregistered players from participating mid-fight
        if uid not in self.enrolled_ids:
            if cleaned == self.current_word.lower() or config.ZERO_WIDTH in message.content:
                asyncio.create_task(self._react_safe(message, "🔒"))
            return

        # Anti-copy-paste check
        if config.ZERO_WIDTH in message.content:
            self.paste_blocked_count += 1
            asyncio.create_task(self._react_safe(message, "🚫"))
            return

        if cleaned != self.current_word.lower():
            return

        async with self.input_lock:
            if not self.active or not self.accepting_input or self.hp <= 0:
                return
            if uid in self.round_submitted_ids:
                return

            self.round_submitted_ids.add(uid)
            asyncio.create_task(self._react_safe(message, "✅"))

            # Re-activate enrolled operators if they returned after an AFK drop
            self.registered_units[uid] = message.author.display_name
            self.consecutive_misses[uid] = 0

            elapsed = max(0.25, time.monotonic() - self.round_start_ts)
            chars_per_min_words = (len(self.current_word) / 5.0) / (elapsed / 60.0)
            speed_score = min(round(chars_per_min_words), 160)

            rank_in_round = len(self.round_hits) + 1
            base_damage = max(15, round(18 + speed_score * 0.55))

            combat_data = load_combat_data()
            pstats = get_player_combat_stats(combat_data.get(str(uid)))
            damage = round(base_damage * (1.0 + pstats["damage"] / 100.0))
            is_crit = random.random() < (pstats["crit"] / 100.0)
            if is_crit:
                damage = round(damage * 1.5)

            self.hp = max(0, self.hp - damage)
            if self.hp <= 0:
                self.last_hitter_id = uid

            pstat = self.participants.setdefault(
                uid,
                {
                    "name": message.author.display_name,
                    "words": 0,
                    "damage": 0,
                    "best_hit": 0,
                },
            )
            pstat["name"] = message.author.display_name
            pstat["words"] += 1
            pstat["damage"] += damage
            if damage > pstat["best_hit"]:
                pstat["best_hit"] = damage

            self.round_hits.append(
                {
                    "uid": uid,
                    "name": message.author.display_name,
                    "rank": rank_in_round,
                    "elapsed": elapsed,
                    "damage": damage,
                    "crit": is_crit,
                }
            )

            if self.hp <= 0:
                self.accepting_input = False
                self.round_done_event.set()
            elif self.registered_units and set(self.registered_units.keys()).issubset(
                self.round_submitted_ids
            ):
                self.round_completed_early = True
                self.accepting_input = False
                self.round_done_event.set()
            elif len(self.registered_units) > 1:
                asyncio.create_task(self._refresh_active_embed_safe())

    def build_registration_embed(self, end_ts: int, closed: bool = False) -> discord.Embed:
        count = len(self.registered_units)
        if count > 0:
            names = ", ".join(f"**{n}**" for n in list(self.registered_units.values())[:15])
            if count > 15:
                names += f" *(+{count - 15} more)*"
            squad_text = f"**Registered Units ({count}):** {names}"
        else:
            squad_text = "**Registered Units (0):** *Awaiting operators...*"

        status_line = (
            "⚔️ Registration closed — combat engaged."
            if closed
            else f"Click **Join Fight** to deploy. Combat starts <t:{end_ts}:R>."
        )
        if not closed:
            embed = discord.Embed(
                title="🚨 [UNKNOWN THREAT DETECTED]",
                description=(
                    f"Unidentified threat approaching Albetri perimeter.\n"
                    f"{status_line}\n\n"
                    f"{squad_text}"
                ),
                color=discord.Color.dark_grey(),
            )
        else:
            hp_bar, pct = make_hp_bar(self.hp, self.max_hp)
            embed = discord.Embed(
                description=(
                    f"Threat identified in Albetri perimeter.\n"
                    f"{status_line}\n\n"
                    f"**Threat HP**\n"
                    f"{hp_bar} **{self.hp}/{self.max_hp}** `({pct}%)`\n\n"
                    f"{squad_text}"
                ),
                color=self.tier["color"],
            )
            self._apply_threat_header(embed)
            sprite_url = get_threat_sprite_url(self.sprite_key)
            if sprite_url:
                embed.set_thumbnail(url=sprite_url)
        return embed

    def _apply_threat_header(self, embed: discord.Embed):
        """Show the geometric tier icon directly next to the mob's name."""
        icon_url = get_tier_icon_url(self.tier_key)
        if icon_url:
            embed.set_author(name=self.mob["name"], icon_url=icon_url)
        else:
            embed.set_author(name=f"[{self.tier['label']}] {self.mob['name']}")

    def format_live_standings(self) -> str | None:
        if not self.participants:
            return None
        ranked = sorted(
            self.participants.values(),
            key=lambda p: (p["damage"], p["words"]),
            reverse=True,
        )[:3]
        parts = [f"#{i} {p['name']} ({p['damage']})" for i, p in enumerate(ranked, start=1)]
        return "-# Damage Leaders: " + " • ".join(parts)

    def build_round_embed(self, prev_summary: str | None) -> discord.Embed:
        hp_bar, pct = make_hp_bar(self.hp, self.max_hp)
        if pct <= 25:
            color = discord.Color.red()
        elif pct <= 50:
            color = discord.Color.orange()
        else:
            color = self.tier["color"]

        hp_line = f"{hp_bar} **{self.hp}/{self.max_hp} HP** `({pct}%)`"
        if self.last_turn_damage > 0:
            hp_line += f" `(-{self.last_turn_damage})`"

        timer_line = (
            f"Expires <t:{self.round_end_unix}:R>"
            if self.round_end_unix > 0
            else f"Max {config.ROUND_SECONDS}s"
        )
        squad_count = len(self.registered_units)
        ready_count = len(set(self.registered_units.keys()) & self.round_submitted_ids)
        status_meta = (
            f"{timer_line} • Ready: `{ready_count}/{squad_count}`"
            if squad_count > 1
            else timer_line
        )

        # Threat HP + large H1 highlighted word first so eyes lock onto it immediately
        desc_parts = [
            f"{hp_line}",
            f"**TYPE NOW** — {status_meta}\n> # {obfuscate_word(self.current_word)}",
        ]

        if prev_summary:
            desc_parts.append(prev_summary)

        standings = self.format_live_standings()
        if standings:
            desc_parts.append(standings)

        embed = discord.Embed(
            description="\n\n".join(desc_parts),
            color=color,
        )
        self._apply_threat_header(embed)
        sprite_url = get_threat_sprite_url(self.sprite_key)
        if sprite_url:
            embed.set_thumbnail(url=sprite_url)
        return embed

    def format_round_summary(self) -> str:
        # ANSI terminal-styled combat log
        if not self.round_hits:
            lines = ["\u001b[0;37m[LOG] No valid hits landed.\u001b[0m"]
            if self.paste_blocked_count > 0:
                lines.append(
                    f"\u001b[1;31m[SECURITY] {self.paste_blocked_count} copy-paste attempt(s) rejected.\u001b[0m"
                )
            return "```ansi\n" + "\n".join(lines) + "\n```"

        total_dmg = sum(h["damage"] for h in self.round_hits)
        lines = [f"\u001b[1;36mLAST STRIKE  -{total_dmg} HP\u001b[0m"]
        rank_colors = {1: "\u001b[1;33m", 2: "\u001b[1;37m", 3: "\u001b[0;36m"}
        for hit in self.round_hits[:3]:
            tag = {1: "1ST", 2: "2ND", 3: "3RD"}[hit["rank"]]
            c = rank_colors[hit["rank"]]
            crit_tag = " \u001b[1;33mCRIT!\u001b[0m" if hit.get("crit") else ""
            lines.append(
                f"{c}[{tag}]\u001b[0m {hit['name']}  "
                f"\u001b[1;32m-{hit['damage']} HP\u001b[0m{crit_tag}  "
                f"\u001b[0;37m({hit['elapsed']:.2f}s)\u001b[0m"
            )
        extra = len(self.round_hits) - 3
        if extra > 0:
            extra_dmg = sum(h["damage"] for h in self.round_hits[3:])
            lines.append(
                f"\u001b[0;37m[+] {extra} other unit(s) dealt -{extra_dmg} HP\u001b[0m"
            )
        if self.paste_blocked_count > 0:
            lines.append(
                f"\u001b[1;31m[SECURITY] {self.paste_blocked_count} copy-paste attempt(s) blocked\u001b[0m"
            )
        return "```ansi\n" + "\n".join(lines) + "\n```"

    def _collect_threat_files(self) -> list[discord.File]:
        files: list[discord.File] = []
        sprite_file, _ = get_threat_sprite(self.sprite_key)
        if sprite_file is not None:
            files.append(sprite_file)
        icon_file, _ = get_tier_icon(self.tier_key)
        if icon_file is not None:
            files.append(icon_file)
        return files

    async def _send_with_sprite(self, **kwargs) -> discord.Message:
        files = self._collect_threat_files()
        if files:
            kwargs["files"] = files
        msg = await self.channel.send(**kwargs)
        self._track_msg(msg)
        return msg

    async def run(
        self,
        skip_countdown: bool = False,
        initiator: discord.Member | None = None,
    ):
        try:
            ping_content = (
                f"<@&{config.THREAT_ALERTS_ROLE_ID}>"
                if config.THREAT_ALERTS_ROLE_ID
                else None
            )
            status_msg: discord.Message | None = None

            # 1. 20-second registration window (unless skipped by admin test)
            if skip_countdown:
                if initiator:
                    self.registered_units[initiator.id] = initiator.display_name
                    self.enrolled_ids.add(initiator.id)
            else:
                end_ts = int(time.time()) + config.REGISTRATION_SECONDS
                self.registration_open = True
                reg_view = RegistrationView(self, end_ts)
                # Sent without the sprite: the threat stays hidden during registration
                status_msg = await self.channel.send(
                    content=ping_content,
                    embed=self.build_registration_embed(end_ts),
                    view=reg_view,
                    allowed_mentions=discord.AllowedMentions(roles=True),
                )
                self._track_msg(status_msg)
                await asyncio.sleep(config.REGISTRATION_SECONDS)
                self.registration_open = False
                reg_view.disable_all()
                reg_view.stop()

                if not self.registered_units:
                    await self.finish_retreat(
                        status_msg,
                        reason=f"Threat escaped. No units registered during the {config.REGISTRATION_SECONDS}s interception window.",
                        clear_view=reg_view,
                    )
                    return

                self.apply_squad_scaling()
                try:
                    await status_msg.edit(
                        embed=self.build_registration_embed(end_ts, closed=True),
                        view=reg_view,
                        attachments=self._collect_threat_files(),
                    )
                except discord.HTTPException:
                    pass

            self.prev_summary = None
            last_round_had_hits = True

            # 2. Active threat combat prompts
            while self.round_num < self.tier["max_rounds"] and self.hp > 0:
                self.round_num += 1
                self.current_word = self.pick_word()
                self.round_hits = []
                self.round_submitted_ids = set()
                self.round_completed_early = False
                self.paste_blocked_count = 0
                self.round_done_event.clear()
                self.round_start_ts = time.monotonic()
                self.round_end_unix = int(time.time()) + config.ROUND_SECONDS
                self.accepting_input = True

                embed = self.build_round_embed(self.prev_summary)
                if status_msg is None or last_round_had_hits:
                    send_ping = ping_content if (status_msg is None and skip_countdown) else None
                    status_msg = await self._send_with_sprite(
                        content=send_ping,
                        embed=embed,
                        allowed_mentions=discord.AllowedMentions(roles=True),
                    )
                    self.active_msg = status_msg
                else:
                    try:
                        await status_msg.edit(embed=embed)
                        self.active_msg = status_msg
                    except discord.HTTPException:
                        status_msg = await self._send_with_sprite(embed=embed)
                        self.active_msg = status_msg

                try:
                    await asyncio.wait_for(
                        self.round_done_event.wait(),
                        timeout=config.ROUND_SECONDS,
                    )
                except asyncio.TimeoutError:
                    pass

                self.accepting_input = False

                if self.hp <= 0:
                    await self.finish_victory()
                    return

                # Drop AFK units after 2 consecutive missed prompts so active players aren't stalled
                for uid in list(self.registered_units.keys()):
                    if uid not in self.round_submitted_ids:
                        self.consecutive_misses[uid] = self.consecutive_misses.get(uid, 0) + 1
                        if (
                            self.consecutive_misses[uid] >= config.AFK_DROP_MISSES
                            and len(self.registered_units) > 1
                        ):
                            self.registered_units.pop(uid, None)

                self.last_turn_damage = sum(h["damage"] for h in self.round_hits)
                self.prev_summary = self.format_round_summary()
                if self.round_hits:
                    self.idle_rounds = 0
                    last_round_had_hits = True
                    if self.round_completed_early:
                        await asyncio.sleep(config.TURN_TRANSITION_DELAY)
                else:
                    self.idle_rounds += 1
                    last_round_had_hits = False
                    if self.idle_rounds >= config.IDLE_RETREAT_ROUNDS:
                        await self.finish_retreat(
                            status_msg,
                            reason="Threat escaped. Operators didn't responded.",
                        )
                        return

            # Threat escaped after hitting max turns
            await self.finish_retreat(status_msg, reason="Threat escaped. You took too much turns to eliminate it.")
        finally:
            self.active = False
            self.registration_open = False
            self.accepting_input = False
            self.active_msg = None

    async def finish_retreat(
        self,
        status_msg: discord.Message | None,
        reason: str,
        clear_view: discord.ui.View | None = None,
    ):
        hp_bar, pct = make_hp_bar(self.hp, self.max_hp)
        embed = discord.Embed(
            description=(
                f"{reason}\n\n"
                f"**Remaining HP**\n"
                f"{hp_bar} **{self.hp}/{self.max_hp} HP** `({pct}%)`\n\n"
            ),
            color=discord.Color.dark_grey(),
        )
        self._apply_threat_header(embed)
        sprite_url = get_threat_sprite_url(self.sprite_key)
        if sprite_url:
            embed.set_thumbnail(url=sprite_url)

        if status_msg and not self.participants:
            try:
                # The registration message has no sprite or tier icon yet, so attach them here
                await status_msg.edit(
                    embed=embed,
                    view=clear_view,
                    attachments=self._collect_threat_files(),
                )
                return
            except discord.HTTPException:
                pass
        await self._send_with_sprite(embed=embed)

    async def finish_victory(self):
        data = load_combat_data()

        ranked_by_dmg = sorted(
            self.participants.items(),
            key=lambda item: (item[1]["damage"], item[1]["words"]),
            reverse=True,
        )
        top3_xp_table = self.mob["top3_damage_xp"]
        top3_rank_by_uid: dict[int, int] = {}
        top3_bonus_by_uid: dict[int, int] = {}
        for idx, (uid, _) in enumerate(ranked_by_dmg[:3]):
            top3_rank_by_uid[uid] = idx + 1
            top3_bonus_by_uid[uid] = top3_xp_table[idx]

        consolation_xp = self.mob["consolation_xp"]
        last_hit_xp = self.mob["last_hit_xp"]
        base_money = self.mob["money"]
        top3_money_table = self.mob["top3_money"]

        payout_rows = []
        rank_ups = []

        for uid, fstat in self.participants.items():
            player = get_player(data, uid, fstat["name"])
            old_rank, _, _, _ = config.get_rank_info(player["xp"])

            dmg_rank = top3_rank_by_uid.get(uid)
            dmg_bonus_xp = top3_bonus_by_uid.get(uid, 0)
            is_last_hitter = uid == self.last_hitter_id

            raw_xp = consolation_xp + dmg_bonus_xp
            if is_last_hitter:
                raw_xp += last_hit_xp

            pstats = get_player_combat_stats(player)
            earn_mult = 1.0 + pstats["earning"] / 100.0
            final_xp = round(raw_xp * earn_mult)

            # Scrap: base for everyone, more for the top 3 damage dealers, scaled by Earning stat
            raw_money = base_money + (top3_money_table[dmg_rank - 1] if dmg_rank else 0)
            earned_money = round(raw_money * earn_mult)
            player["money"] = get_money(player) + earned_money

            player["xp"] += final_xp
            player["kills"] += 1
            record_threat_defeat(player, self.mob_key)
            player["words_typed"] += fstat["words"]
            player["total_damage"] += fstat["damage"]
            player["best_hit"] = max(player["best_hit"], fstat["best_hit"])
            if dmg_rank == 1:
                player["mvps"] += 1
            if dmg_rank is not None:
                player["top3_hits"] += 1
            if is_last_hitter:
                player["last_hits"] += 1

            new_rank, _, _, _ = config.get_rank_info(player["xp"])
            if new_rank != old_rank:
                rank_ups.append(f"**{fstat['name']}** promoted to `{new_rank}`")

            payout_rows.append(
                {
                    "name": fstat["name"],
                    "xp": final_xp,
                    "money": earned_money,
                    "words": fstat["words"],
                    "damage": fstat["damage"],
                    "best_hit": fstat["best_hit"],
                }
            )

        save_combat_data(data)

        if self.channel.guild:
            await sync_server_titles(self.channel.guild)

        payout_rows.sort(key=lambda r: (r["damage"], r["xp"]), reverse=True)

        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        top3_lines = [
            f"{medals[idx]} {p['name']} (`{p['damage']} DMG` • `+{top3_xp_table[idx - 1]} XP` • "
            f"`+{top3_money_table[idx - 1]} {config.CURRENCY_NAME}`)"
            for idx, (_, p) in enumerate(ranked_by_dmg[:3], start=1)
        ]
        top_damage_text = "\n".join(top3_lines)

        last_hitter_name = (
            self.participants[self.last_hitter_id]["name"]
            if self.last_hitter_id in self.participants
            else "Unknown"
        )

        lines = []
        for idx, row in enumerate(payout_rows[:10], start=1):
            prefix = medals.get(idx, "•")
            lines.append(
                f"{prefix} **{row['name']}** — **+{row['xp']} XP** • **+{row['money']} {config.CURRENCY_NAME}** "
                f"(**{row['damage']} DMG** • {row['words']} hit(s) • best {row['best_hit']} DMG)"
            )
        if len(payout_rows) > 10:
            lines.append(f"*...and {len(payout_rows) - 10} more player(s) received participation XP and {config.CURRENCY_NAME}.*")

        empty_bar, _ = make_hp_bar(0, self.max_hp)
        embed = discord.Embed(
            description=(
                "Threat defeated.\n\n"
                f"**Threat HP**\n"
                f"{empty_bar} **0/{self.max_hp} HP** `(0%)`\n\n"
                f"🏆 **Most Damage:**\n{top_damage_text}\n\n"
                f"⚡ **Last Hit:** {last_hitter_name} (`+{last_hit_xp} XP`)\n"
                f"🎁 **Participation Base:** `+{consolation_xp} XP` • `+{base_money} {config.CURRENCY_NAME}`"
            ),
            color=discord.Color.green(),
        )
        self._apply_threat_header(embed)
        embed.add_field(name="📊 Combat Payouts", value="\n".join(lines), inline=False)

        if rank_ups:
            embed.add_field(
                name="⬆️ Rank Promotions",
                value="\n".join(rank_ups),
                inline=False,
            )

        sprite_url = get_threat_sprite_url(self.sprite_key)
        if sprite_url:
            embed.set_thumbnail(url=sprite_url)

        await self._send_with_sprite(embed=embed, view=PostFightView())
