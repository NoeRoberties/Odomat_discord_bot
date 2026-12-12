# Threat Sprites & Tier Icons (`assets/`)

Drop pixel-art sprites for each threat mob in this folder and the bot will automatically display them as embed thumbnails during combat and end-of-fight reports.

Supported filenames (`.png`, `.gif`, or `.webp` — animated pixel-art GIFs work too):
- **C-TIER:** `drone.png`, `sand_mite.png`, `relay_wisp.png`, `rust_sentry.png`, `scrap_crawler.png`
- **B-TIER:** `stalker.png`, `dust_reaver.png`, `glass_viper.png`, `ironback_hauler.png`
- **A-TIER:** `siege.png`, `storm_harbinger.png`, `sand_colossus.png`
- **S-TIER:** `mainframe_warden.png`, `dune_leviathan.png`
- **GOD-TIER:** `sand_sovereign.png`

Geometric tier icons live in `assets/tiers/` (`tier_c.png`, `tier_b.png`, `tier_a.png`, `tier_s.png`, `tier_god.png`) and appear next to the threat's name as the embed author icon.

Recommended size: `224x224`–`320x320` transparent `RGBA` PNGs for mob sprites (`48x48`–`80x80` pixel grids scaling up by tier, nearest-neighbor upscaled so pixel art stays crisp in Discord) and `128x128` for tier icons.
