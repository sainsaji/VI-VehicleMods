# Putting modded cars in GTA VI (PS5)

Two files do everything. You need no PC tools besides a way to copy a file to the console.

| File | What it does |
|---|---|
| `VehicleMods_Cars.elf` | Puts the cars on the console. Run it once per new car. |
| `VehicleMods_Menu.elf` | The in-game menu (spawn cars). Send it before every game start. |

A car comes as a **car patch**, a file such as `c7pack.vmpatch` (a few MB). It holds only what the mod
changes. The installer rebuilds the car on your console from your own copy of the game, so no game files are
shared.

## What you need

- A PS5 that runs payloads (an ELF loader on port 9021) with **ShadowMount+** installed
- GTA VI **01.002.001** (PPSA38500). A patch only fits the game version it was made for. On another version
  the installer refuses and changes nothing.
- About 400 MB of free space per car

## Add a car

1. Copy the car patch into the console folder **`/data/vimod/cars/`** (with an FTP program, for now). You can
   put several patches there.
2. Start GTA VI and leave it at the loading screen.
3. Send **`VehicleMods_Cars.elf`**. Within about 15 seconds a notification says **"<car> installed"**, then
   "Close the game, send VehicleMods_Menu.elf, then start the game again".
4. Close the game.
5. Send **`VehicleMods_Menu.elf`**.
6. Start GTA VI and spawn the car from the menu. Each car replaces one stock car, named in the patch's notes
   (the C7, for example, is spawned as **Sports → Coquette**).

Why the restart: the game's files can only be read while the game runs, and the game takes in the new car only
when it starts.

## Play after that

The car stays installed. Each time: send `VehicleMods_Menu.elf`, then start the game.

## Remove cars

The game must be **closed** for this.

- **All cars:** put an empty file named **`uninstall`** in `/data/vimod/cars/` and send `VehicleMods_Cars.elf`.
  The stock cars are back. Delete `uninstall` when you want cars again; until then, the installer only removes.
- **One car:** rename its patch from `<car>.vmpatch` to `<car>.remove` and send `VehicleMods_Cars.elf`. Delete
  the `.remove` file afterwards.

## One car per stock car

Each patch replaces one stock car. Two patches for the same stock car can't both be installed: the installer
then says "<car1> and <car2> both replace ...: keep one" and does nothing. To swap, take the old patch out of
the folder and put the new one in.

## When something goes wrong

The installer checks everything before it writes: your game's car file, the patch, and the rebuilt car (each by
its checksum). On any mismatch it stops and leaves the game as it was. Each run writes a log to
**`/data/vimod/cars/install_log.txt`**.

| Message | What to do |
|---|---|
| start GTA VI and wait ..., then send again | Start the game first (for adding cars). |
| close GTA VI first to remove cars | Close the game first (for removing). |
| not the one the patch was made for | Your game version doesn't match the patch. |
| game files not found | Is GTA VI installed? Did it get as far as the loading screen? |
| not enough free space | Free up space on the console. |
| `<file>`: not a car patch / bad range / ... | The patch file is damaged: copy it again. |

## For car makers

Make a patch from a finished build with
`python tools/import/make_patch.py make <car> --donor <profile>` (written as `game/custom/<car>/<car>.vmpatch`).
`make_patch.py apply` checks it on the PC. Share only patches of models you may share.
