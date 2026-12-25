# Putting modded cars in GTA VI (PS5)

One file does everything: **`VehicleMods_Cars.elf`**. It brings the in-game menu with it, and you add, remove
and spawn cars from a web page on your phone (or any browser on the same Wi-Fi).

A car comes as a **car patch**, a file such as `firebird.vmpatch` (a few MB). It holds only what the mod
changes. The console rebuilds the car from your own copy of the game, so no game files are shared.

**Video tutorial:** [all the steps in 2.5 minutes](https://youtu.be/ncw50j_F0qU).

## What you need

- A PS5 that runs payloads (an ELF loader on port 9021) with **ShadowMount+** installed
- GTA VI **01.002.001** (PPSA38500). A patch only fits the game version it was made for; on another version
  nothing is changed.
- **`VehicleMods_Cars.elf`**, from the [latest release](https://github.com/sainsaji/VI-VehicleMods/releases/latest) (check it against `SHA256SUMS` there)
- About 1 GB of free space per car
- A phone, tablet or PC on the same Wi-Fi as the PS5

## Start

1. Send **`VehicleMods_Cars.elf`** to the console's ELF loader (as you send other payloads).
2. A notification shows an address such as **`http://192.168.0.12:9050`**. Open it on your phone.

The page stays available until the console is turned off. Send the ELF again after a restart of the console.

## Add a car

1. On the page: **Add a car → Choose file…** and pick the `.vmpatch` file. It is checked, then shown as a card.
2. Tap **Install**. If GTA VI is closed, it starts by itself (it needs the game's files). The car is built
   (under a minute), then **GTA VI restarts by itself** with the car in it. Unsaved progress is lost, so save
   first if the game is running.
3. Once the game has loaded, tap **Spawn in game**, or spawn the car from the menu. Each car replaces one
   stock car, named on its card (for example "Replaces the Tulip": spawn the Tulip).

## Remove a car

Tap **Put the stock car back** on its card. If the game runs, it closes, the stock car comes back, and the game
starts again. **Delete file** only removes the patch file from the console; an installed car stays installed.

## One car per stock car

Each patch replaces one stock car. Installing a second car for the same stock car replaces the first one (its
card then says "Another car is on this donor").

## Without a phone

Copy patches into the console folder **`/data/vimod/cars/`** (for example with an FTP program) and send
`VehicleMods_Cars.elf` with the game running: it installs every patch that isn't on the console yet. Then
restart the game. To remove: with the game closed, put an empty file named `uninstall` in that folder (all cars)
or rename a patch to `<car>.remove` (one car), and send the ELF again.

## When something goes wrong

Everything is checked before it's written: your game's car file, the patch, and the rebuilt car (each by its
checksum). On any mismatch nothing changes. The page's **Log** (and `/data/vimod/cars/install_log.txt`) says
what happened.

| Message | What to do |
|---|---|
| not the one the patch was made for | Your game version doesn't match the patch. |
| game files not found / did not appear | Is GTA VI installed? Start it once by hand, then try again. |
| not enough free space | Free up space on the console. |
| not a car patch / bad range / ... | The patch file is damaged: download it again. |
| the menu does not answer yet | The menu starts about a minute after the game: wait, then tap Spawn again. |
| The page doesn't open | Same Wi-Fi? Send `VehicleMods_Cars.elf` again (after a console restart it's gone). |

Car patches are for your own console. Don't pass on patches of models whose authors don't allow it.

## For car makers

Make a patch from a finished build: web UI → Install → **Make car patch**, or
`python tools/import/make_patch.py make <car> --donor <profile>` (written as `game/custom/<car>/<car>.vmpatch`).
Video tutorial: [make a car patch in 4 steps](https://youtu.be/kJK4r1UxIlQ).
