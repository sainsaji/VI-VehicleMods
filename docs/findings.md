# Findings (2026-12-02, updated 2026-12-09)

## Summary

- **Works in game (2026-12-08):** a GTA V add-on car (a BMW i8) in place of the '72 Tulip's body.
  The game loads a changed archive through the AMPR emulator (ampr_emu, our build) and a
  ShadowMount+ backport. See "AMPR emulator with an index" and "BMW i8 on the Tulip".
- **One command for it (2026-12-09):** `tools/import/import_car.py` runs the whole chain; it
  rebuilt the i8 archive byte for byte. Guide: [importing-cars.md](importing-cars.md).
- **Works in game:** handling edits in the running game's memory (`payload/carmass`).
- **Not yet:** the car's own textures and collision, spawning a car on demand, a new car next to
  the stock ones.
- The sections below are in the order things were found. Early ones describe blockers that later
  sections got past ("The blockers", "Why the redirect crashes").
- Lower-level commands: [workflow.md](workflow.md).

## The game on the console

- Installed pkg: `/user/app/PPSA38500/app.pkg` (220 GB, `"fake": true`).
- Mounted files: `/mnt/sandbox/PPSA38500_000/app0/`:
  `eboot.bin`, `anim(_concat).rpf`, `audio_concat.rpf`, `common.rpf`, `data(_concat).rpf`,
  `levels(_concat).rpf` (202 GB), `movies.rpf`, `navmeshes(_concat).rpf`,
  `packs(_concat).rpf`, `script_concat.rpf`, `shaders.rpf`, `textures(_concat).rpf`,
  and folders `pack/` (core_*, story000*, shared_minigame000*), `data/ttdb`, `sce_module`, `sce_sys`.
- `eboot.bin` is already a plain ELF (decrypted). sha256
  `02f33b9f5c72b8e2e43ee32e5d44c358b5b3dda278563e11cf135da44c978f6a`.
- Archives are RPF9: magic `9FPR` at 0. Bytes from `0x40` on are the enciphered table of contents.

## Tools

- VI-Patch (ZiZc3/VI-Patch): runtime memory patches only (FOV, gyro, radio, Lucia model swap).
  No mod loader, no vehicle support. Proof that a payload can patch the running game.
- openrage (ragetools/openrage, MIT): supports the PS5 build. Reads keys from `eboot.bin`.
  - `openrage-cli keys gta6 --exe game/eboot.bin`
  - `openrage-cli rpf9 list <archive> [--nested] [--json]`
  - `openrage-cli rpf9 extract <archive> <folder> --entry <path> --decrypt`
  - `openrage-cli rpf9 patch <archive> --entry <path> --with <file> --out <new.rpf>` (same-size, keeps signed table)
  - `openrage-cli rpf9 verify-patch <archive> <copy>`
  - PS5 limit: only 2D textures replace in place so far.
- ViceViewerVI: Windows viewer for PS5 RPF9, read-only.
- vicerpf, forge9, OpenSix: Xbox-focused; vicerpf says PS5 is not supported.

## The blockers

1. **Signed tables.** The game checks a signature over each archive's table of contents. Rebuilt
   archives (new or bigger files) are refused. Same-size patched copies keep the signed table;
   none has been tested in game yet.
2. **Loading from outside the pkg (APR).** The game resolves and reads archives through kernel
   APR, which needs the file on the app's own PFS. A redirect from `/data` crashes at startup
   (2026-12-02). Remaining routes: a full repack of the 220 GB fpkg with the patched archive, or
   a payload that hooks the game's file reads.

## Local files

- Game files pulled into `game/`: `eboot.bin`, `common.rpf`, `data.rpf`, `packs.rpf`,
  `script_concat.rpf`, `textures.rpf`, `appdata0.rpf`. The big archives are not pulled whole:
  only their heads (`game/heads/`) and the entries needed (see "Car models").
- openrage-cli builds in Docker (`bin/openrage-cli`, Linux binary; run it in the same
  `rust:1-bookworm` image). The build script needed `libasound2-dev libudev-dev` (for `alsa-sys`).

## Keys (2026-12-02)

- openrage reads keys only from the **SELF** eboot (sha256 `f32c890c…c078772`, PS5 1.0.2.1),
  not the decrypted ELF. ftpsrv decrypts SELFs on download by default; send `SITE SELF` in the
  same session to turn that off:
  `curl -Q "SITE SELF" -o game/eboot.self.bin ftp://192.168.0.12:2121/mnt/sandbox/PPSA38500_000/app0/eboot.bin`
- Run in Docker with `--exe game/eboot.self.bin` (the snapshot from `keys gta6` is masked and
  needs the exe anyway).
- Entry names are 64-bit hashes. `hashes mine game --out game/names/mined.txt` recovers ~1,100;
  copy it to `game/names/resolved-names.tsv` and pass `--names game/names`.

## Vehicle files

| File | Archive | Notes |
|---|---|---|
| `data/vehiclehandling` | data.rpf | PSO, 3,811,200 bytes, 1,096 `HandlingEntries`. **The handling.** |
| `data/vehicles/handling/tyredata.meta` | common.rpf | tyres |
| `data/vehicles/performance/vehicleperformancedata_{nonwater,water}.meta` | common.rpf | |
| `data/vehicles/performance/vehicleratingsandestimatesbase.meta` | common.rpf | ratings |
| `data/vehicles/controls/vehicle_abilities.meta`, `vehicle_input_mappings.meta` | common.rpf | |
| `data/vehiclecomponentsets.meta`, `data/ai/vehiclelayoutsets` | common / data | |
| `data/levels/americas/ai/vehiclepoints/<car>.meta` | common.rpf | one per car, gives car names |

- Models (`.yft`/`.ytd`): in `levels_concat.rpf` (see "Car models" below).
- Handling entry fields are hashed. Known: handling name `hash_93DB5464`, `fMass` `hash_23762435`,
  `fBrakeForce` `hash_E490391B`, `fSteeringLock` `hash_D9CD734B`, `fInitialDragCoeff`
  `hash_864AAADD`. Car names are joaat (`openrage-cli hash`); 57 of 1,096 named so far.
- Every entry has a `ParentName` but still carries its own values.
- `meta to-xml` needs `--anyway` (entry 282 has an unknown member); use XML for reading only.

## Same-size handling test: sultan

- `sultan` (`hash_39DA2754`): fMass 1360.0, the only `1360.0` float in the file, at body offset
  `0x2A4568`. A copy with 5000.0 is in `game/mod/data/vehiclehandling`.
- `rpf9 fits` says it fits in place (stored uncompressed, 0 bytes to spare), so the table
  signature stays valid.
- Risk: the PSO has a `CHKS` section that openrage does not recompute; the game may reject the
  body. Not tested in game.
- Built: `game/mod/data.rpf` (same size; `rpf9 verify-patch` passes: 3 bytes differ, every
  header, table and names span identical). The original `game/data.rpf` is unchanged.
- Never tested in game: the archive route is blocked (APR). The memory edit below does the same
  change without touching files.

## Loading a changed archive: ShadowMount+ backport (2026-12-02)

- The game's `app0` is an `nsfs` mount (Sony's layering fs): `src0` = `/mnt/sandbox/pfsmnt/PPSA38500-app0`.
  Found with `payload/probe` (read-only, sent to the ELF loader on port 9021).
- ShadowMount+ 1.7beta12 (installed copy was 1.7beta4 and not running) redirects files from
  `/data/homebrew/backports/<TITLE_ID>/` into an installed pkg's `app0` via NSFS. Log line:
  `[BKP][NSFS] package file fallback active: title=PPSA38500 ... redirects=1`.
- Result: the game crashes ~1 s after start (SIGBUS, general protection fault), **also with the
  unmodified `data.rpf`**, so the redirect itself breaks it, not the Sultan edit.
- The crash RIP (`0x7358195`) is not an instruction boundary in `eboot.bin` at base 0; the load
  base is unknown, so the crash site is not identified.
- Backport removed afterwards; the game starts normally again.
- Untested idea: the game may read archives through AMPR (PFS-only I/O). ShadowMount+ can install
  an AMPR emulator (`auto_update_ampr`, `libSceAmpr.sprx` from drakmor/ampr_emu).
- AMPR emulator test: `libSceAmpr.sprx` (ampr_emu 0.4.2.1) in `/data/shadowmount/fakelib/`
  (log: `[FAKELIB] global mounted for PPSA38500`) plus the unmodified `data.rpf` backport:
  still SIGBUS ~1 s after start (RIP `0x7357a8f`, same caller `0x45eba9a`). AMPR is not the fix.
  Both files removed afterwards. Saves backed up first to `game/save-backup-20261202-2028/`.
- Guess (untested): the game needs `data.rpf` to sit on a PFS mount (e.g. it maps archive files
  in a way only PFS supports). A redirect from a PFS image instead of `/data` would test that.

## AMPR emulator with an index: the game boots (2026-12-07)

- Setup: our ampr_emu 0.4.2.1 build in `/data/shadowmount/fakelib/libSceAmpr.sprx`, plus `ampr_emu.index` (AMPRIDX3 format, 182 files, built over FTP by `tools/console/build_ampr_index_ftp.py`) as a ShadowMount+ backport in `/data/homebrew/backports/PPSA38500/`. ShadowMount+ 1.7beta12 is running, with no frame gen. VI-Patch was running.
- Result: GTA VI gets past the old startup assert and reaches the game. This is the first time the game has started with the emulator in place.
- Run 1 sat on a black screen, at about 1 lookup per second. Cause: debug-log critical lines wait up to 500 ms (`AMPR_EMU_DEBUG_LOG_CRITICAL_SYNC_WAIT_US`) for a flush to `/app0/ampr_emu.log`, which is read-only. Our earlier path change in `ampr_debug_log.cpp` had no effect, because `ampr_emu_config.h` defines the path first.
- Fix (run 2): build in `evo-player/ps5-dev:llvm18-sdk-v0.42-radv` with `make -B AMPR_DEBUG_LOG=1 'LOG_DEFINES=-DAMPR_EMU_DEBUG_LOG=1 -DAMPR_EMU_COMMAND_LOG=0 -DAMPR_EMU_DEBUG_LOG_CRITICAL_SYNC_FSYNC=0'`. The `ps5-payload-sdk-pldmgr` image has no C++ headers. With this build, startup took about 70 s while klog printed every miss. The old build is kept as `game/ampr/libSceAmpr.debugwait.sprx`.
- **Key observation:** before using each archive, the game asks APR (`sceKernelAprResolveFilepathsWithPrefixToIdsAndFileSizes`) for a *loose* copy at `/app0/./<path>`: 2,493 probes by the time the save loads. Examples are `data/models/models.rpf`, `data/levels/americas/map/...`, `pack/story000/data/...`, and `pack/core_restofworld/data/content.xml.meta`. All of them return ENOENT, and the game falls back to its packed data. If the emulator answers one of these with our file, that is a file override without rebuilding any archive.
- Logs: `game/ampr/klog_20261207_run1.txt` (slow build), `game/ampr/klog_20261207_run2.txt` (boots).
- Next: serve one loose file through the emulator's pack/loose support (`ampr_emu_pack`, `apr.pack.index`) and see whether the game takes it.

### Serving a changed car archive (2026-12-07)

- The loose probes are the nested archives of `levels_concat.rpf`. A nested entry's hash is `hash64(path without "data/" and without ".rpf")`, and 2,045 of its 2,049 entries match a probed path. The Ganado's archive (nested `0x0e0300ff2423460c`) is `data/levels/americas/vehicles/vehicles_cars_pickup.rpf`. The others: `_muscle` = `0x02cfaa745d57428e`, `_sedan` = `0x53d561442fb2f882`, `_suv` = `0x2b265ea9ca3170d7`, `vehicles_vans` = `0x1e29914d5535f94c`.
- Downloaded it (1,475,341,072 bytes) from `levels_concat.rpf` at offset 193,735,701,456, with the game at the menu and the emulator off, in 32 MB FTP pieces. One long `RETR` while the emulator was running stalled at 443 MB. It hung ftpsrv and then the whole console (a power-button restart was needed).
- Patched with `rpf9 import <orig> --from game/ampr/serve/from --out game/ampr/patched --exe game/eboot.self.bin`. `--out` must be outside the archive's folder, and the key snapshot needs `eboot.self.bin`. One chunk changed (7,731,888 bytes).
- Served it as a ShadowMount+ backport at `/data/homebrew/backports/PPSA38500/data/levels/americas/vehicles/vehicles_cars_pickup.rpf`, with `ampr_emu.index` extended by `tools/console/add_ampr_index_entry.py` (183 entries).
- Result: in that launch the emulator logged 2,492 misses instead of 2,493. The pickup archive was resolved, and the game ran without a crash. Whether the changed model shows is not confirmed yet: the screenshot showed a muscle car, not a Ganado.
- Model variants (`game/ampr/serve/from/...`): roof +0.25 m, +1.5 m, and now flattened (z > 0.70 m scaled to 10%, roof top 0.971 -> 0.727 m), all on the same 6,045 vertices.

### First changed car model seen in game on PS5 (2026-12-07 23:08)

- **It works.** A Declasse Tulip with a chopped roof showed in game, on a retail-firmware-13.60 jailbroken PS5 running GTA VI 01.002.001.
- Before: [img/tulip_stock.png](img/tulip_stock.png). After: [img/tulip_flat_roof_ingame.png](img/tulip_flat_roof_ingame.png).
- Archive: `data/levels/americas/vehicles/vehicles_cars_muscle.rpf` (nested `0x02cfaa745d57428e` in `levels_concat.rpf` at offset 192,625,288,592, 825,162,848 bytes). The Tulip's models are `tulip` (low LOD) and `tulip_hi` = `hash_c414b4a1b312090f`.
- Edit: every vertex above z 0.68 m scaled toward 0.68 m to 10% (`tulip_hi` 8,599 vertices, `tulip` 298), roof top 0.989 -> 0.711 m. `rpf9 import` fit both rows in place (one chunk of 8,021,536 bytes for `_hi`).
- Chain: ampr_emu 0.4.2.1 (our build, critical log flush off) as the ShadowMount+ global fakelib; `ampr_emu.index` extended with the archive's `/app0` path and size; the patched archive as a ShadowMount+ backport under `/data/homebrew/backports/PPSA38500/data/levels/americas/vehicles/`. The game's loose-file probe finds it, and the game reads it in place of the nested copy.
- Not changed: collision, which still has the stock roof, so the player can't sit lower. Textures and UVs are kept as they are, so the stretched textures squash.
- Local files: `game/ampr/muscle/` (original), `game/ampr/muscle_from/` (edited glTF), `game/ampr/muscle_patched/` (served copy). All are git-ignored.
- Next: the Suzuki. The open limits from openrage still apply: vertex moves only, with the same vertex and triangle counts (see "Edited car model goes back into the archive"), unless the new-triangle writer from commit 0a1efe6 covers the body.

## Why the redirect crashes (reverse engineering, 2026-12-02)

- eboot load base is `0x400000` (crash addresses only fit at that base: the caller `0x45eba9a`
  is right after `call 0x6f56e80` in file VA terms `0x41eba95`).
- Both crashes are deliberate traps (`int 0x41`, RAGE's fatal assert) in the startup function at
  file VA `0x6f56e80`, which sets up the `/app0/` device:
  - plain redirect: `call 0x618bfc0` returns false; it walks a list of name hashes and looks each
    up (likely "every expected archive is mounted");
  - with the AMPR emulator: a status check after `call 0x847b890` fails instead.
- The eboot imports the kernel APR file API directly (NIDs found in the import strings):
  `sceKernelAprResolveFilepathsWithPrefixToIdsAndFileSizes`, `sceKernelAprSubmitCommandBuffer`,
  `sceKernelAprSubmitCommandBufferAndGetResult`, `sceKernelAprWaitCommandBuffer`,
  `sceKernelAprGetFileStat`, plus AMPR (`sceAmprAprCommandBufferReadFile`, ...).
- APR resolves paths to file IDs on the app's PFS. A file redirected from `/data` (UFS) most
  likely gets no ID, so the archive is not mounted and the startup check traps. The AMPR
  emulator replaces libSceAmpr only, not the kernel APR calls, which fits it not helping.
- NID = base64(bswap64(sha1(name + salt)[:8])), charset `+-` (see `third_party/ps5-payload-sdk/crt/nid.c`).
- PFS-sourced backport via ShadowMount+ is not possible as is (source read 1.7beta12):
  images mount only when their own game launches (`persistent_images` keeps discovered games
  mounted), and backport files must be regular files (`lstat` + `S_ISREG`), so symlinks to a
  PFS copy are skipped. Redirects use `/dev/nsfsctl` ioctl `0xC0406E00` with a 0x40-byte
  descriptor (`src/sm_pkg_backport.c`); an own payload could call it, but must run between
  sandbox ready and process spawn.

## Memory edit in the running game: works (2026-12-03)

- Changing handling in the running game's memory avoids the archive and APR problem entirely:
  the game starts from its own untouched files, then a payload edits the loaded values.
- `payload/carmass` (send with `python tools/console/ps5.py send payload/carmass/ganado.elf`; build
  with `OUT=ganado sh payload/build.sh carmass`, `-DRESTORE` for the undo build):
  - finds the game process (`eboot.bin`; the console's `kinfo_proc` is larger than the SDK's,
    so step by `ki_structsize`), walks its vm map (entries: next +0x08, left +0x10, start +0x20,
    end +0x28, prot +0x64), scans CPU read/write regions (~6.7 GB, ~370 regions);
  - matches byte patterns copied from `data/vehiclehandling`: the game keeps handling in memory
    in the PSO layout, so offsets inside a block are the same as in the file;
  - checks every value before writing; reads go through `mdbg_copyout`, writes need
    `kernel_proc_copyin` (`mdbg_copyin` was refused).
- Car: Vapid Ganado (Jason's pickup), handling name `ganado` (`hash_CB84DF29`).
  - Block `hash_B4E0F8B0`: fMass 1490 (unique), followed by drag 0.00061, 0, 1, 1, 0.2.
    1 copy in memory.
  - Block `hash_EDF48412`: fSteeringLock 0.7925 at +0, fSteeringLockInv at +4 (0 in the file,
    1/lock in memory), fBrakeForce 0.425 at +0xAC. 2 copies in memory; both edited.
- Result: fMass 5000 was not noticeable to the player; fSteeringLock 0.12 plus fBrakeForce 0.02
  was clearly visible in game ("steering barely turns"). The change applies to a Ganado entered
  after the edit; restarting the game undoes it.
- `tools/console/ps5.py`: send / klog / get / ports, standard-library Python (Git Bash has no `nc`),
  adapted from the EVO Player tools.

## Car models (2026-12-03)

- The game's files are reachable over FTP only while the game runs (`/mnt/sandbox/PPSA38500_000/`).
- Big archives can be listed from their first 32 MB (`curl -r`), and nested archives from their
  first 512 KB (16 MB for 55 with large tables). Offsets come from `rpf9 list --json`
  (`start`, `stored`). Heads are kept in `game/heads/` (git-ignored).
- Entry names are a 64-bit hash: the low half of MurmurHash3 x64-128, seed 0, lower-cased
  (`tools/gta6hash.py`, from openrage `or-io/src/gta6/hash.rs`). Car models are named by the
  model name (`sultan`) and `<name>_hi`.
- `packs_concat.rpf`: peds (clothing, ped models), no cars.
- `levels_concat.rpf` holds the car fragments. Main vehicle archive: nested `0x0e0300ff2423460c`
  (1.48 GB, 7,413 fragments), which holds `ganado` and `ganado_hi` (`hash_2dddc8f3a6c671ec`).
  Others: `0x53d561442fb2f882` (sultan, stanier, buffalo), `0x02cfaa745d57428e` (dominator,
  vamos, tulip, chino, phoenix, ruiner, stallion), `0x1e29914d5535f94c` (speedo, minivan,
  burrito, boxville), `0x2b265ea9ca3170d7` (granger, baller2).
- `pack/story000/story000_concat.rpf` (437 nested archives) has no car models.
- Sultan extracted to `game/extract/models/` (`sultan` 1.2 MB, `sultan_hi` 10 MB) via a sparse
  copy of the nested archive (head + the entry's bytes at their offsets) and `rpf9 extract`.
- (Superseded by the next section: our openrage patch converts them.) Before the patch, openrage
  could not convert car models: `rpf9 export --as open` writes fragments as stored
  (only plain drawables become glTF); `rpf scan-export` and `model replace` (which do take GTA VI
  fragments) need a loose resource, and refuse the extracted body ("nothing a scan without the
  table recognises starts at 0x0"). Wrapping a table row's body as a loose resource
  (`write_rpf9_resource`) would need code in openrage.
- Custom cars still need a way to load the changed archive (the APR blocker above).

## Car models convert to glTF (2026-12-03)

- Patch `tools/patches/openrage/0001-export-stored-fragments.patch` (applied by
  `tools/build-openrage.sh`): `rpf9 export --as open` now converts resources an archive stores as
  they are (car fragments). Their bytes state no end, so the scan refused them; the nested row
  states both sections (`virtual_size & ~0xF`, `flags & ~0xF`, checked against `stored_pages`),
  and the export builds the resource description from those.
- Ganado exported (sparse copy of nested `0x0e0300ff2423460c`: head + the two entries):
  `rpf9 export game/heads/veh_main.sparse.rpf --out <dir> --kind fragment --under
  veh_main.sparse.rpf/ganado` (and `.../hash_2dddc8f3a6c671ec.fragment` for `ganado_hi`).
  - `ganado`: 1 mesh, 4 primitives, 3,283 vertices.
  - `ganado_hi`: 3 meshes, 33 primitives, 118,807 vertices, 1.98 x 5.27 x 1.26 m, 319 nodes
    (chassis, bodyshell, bonnet, boot, doors, lights, wheels, mod attach points).
  - Files: `game/extract/models/ganado/` (git-ignored).
- Next: the way back (`rpf9 import`, glTF through the geometry replace) for an edited mesh.

## Edited car model goes back into the archive (2026-12-03)

- Round trip proven offline: Ganado `_hi` exported, edited (every vertex above z 0.7 m raised
  0.25 m: 6,045 vertices), imported with `rpf9 import --from <dir> --out <dir2>`, exported again
  from the patched copy: same 118,807 vertices, roof top 0.971 -> 1.221 m. Patched copy keeps
  every table byte-identical (same size, 1 chunk of 7,731,888 bytes changed).
- openrage changes (all in `tools/patches/openrage/0001-export-stored-fragments.patch`):
  - export and import read raw-stored fragments through their nested row's section sizes;
  - import writes a raw-stored row back raw (virtual then physical section, padded to the row's
    sizes) instead of as zlib blocks;
  - patch planner treats a raw-stored 20-byte row as one raw chunk (patched byte for byte);
  - glTF reader takes glTF's default metallic/roughness factors (Blender leaves them out);
  - per-geometry texture-density word: where it is no power of 4 of the UV/area ratio, it is
    scaled by the ratio's change instead of refused (texture streaming hint only).
- Limits:
  - Only vertex moves: the triangles are kept, because the meshlet index data holds words whose
    meaning is unknown. A new shape needs the same vertex count and triangles.
  - Blender's glTF export splits vertices at seams (22 of 33 primitives grew), so a Blender edit
    does not import as is; edits must keep the exported vertex order (e.g. a script that writes
    positions back into the exported `.bin`, or a Blender add-on that does).
  - Not tested in game: loading the changed archive is still blocked (APR).

## Model swap in memory: models are not visible (2026-12-03)

- Idea: like the handling edit, write the edited Ganado model over the loaded one in memory.
  `payload/modelswap` (with `tools/research/make_model_patch.py`: 17,607 changed 64-byte windows of the
  `ganado_hi` body, old and new bytes) scans the game's memory for each window's old bytes.
- Result: no window found. Diagnostics (`-DPROBE`, unchanged samples of `ganado` and `ganado_hi`;
  `-DFINDTEXT`, text search), with the player sitting in Jason's Ganado:
  - The game's map: 10.5 GB in ~900 regions (prot 0xF3 6.4 GB, 0x30 GPU-only 3.7 GB, rest small).
    All of it read without refusal, through the debugger (`mdbg_copyout`) and through the page
    tables (`kernel_proc_copyout`, `-DPAGETABLE`).
  - Model samples: only 130 of 3,027 found, scattered at unrelated addresses (common patterns).
  - Text: `ganado_hi` 0 times; `bonnet_catch_l_pos1_attach` 0; `chassis_dummy` (a bone name in
    every car model) 0, with cars around. `ganado` 165 times, but only in text tables, speech
    labels and the mod-part catalogue (`VEHICLEMOD_GANADO_*`, "JASON'S '70 GANADO").
- So the loaded car models are not in any memory this process maps in a readable form: they may
  live in memory only the GPU maps, or be converted on load. Swapping a model in memory does not
  work as is.
- Jason's Ganado is assembled from mod parts: the vehicle archive has `ganado_bonnet_01`,
  `ganado_bumf_*`, `ganado_spoiler_mu_*`, `ganado_exhaust_mu_*`, `ganado_roof_att_*` ...,
  each with `_hi` (all in nested `0x0e0300ff2423460c`).

## Patching the installed package in place: encrypted (2026-12-03)

- `/user/app/PPSA38500/`: `app.pkg` (220,640,968,704 bytes), `app.pbm` + `app.pbm.backup`
  (421,128 bytes), `app.crc` (13,466,856 bytes: 4 bytes per 64 KB block of the package, i.e. a
  checksum per block), `app.json`, `app.xml`.
- `app.pkg` starts with `\x7fFIH` (PS5 package): 64 KB blocks; `0x3355DF0000` and `0x334E9F0000`
  near the start (body sizes). A `keystone` block at 0x10000; from 0x20000 the data has an
  entropy of 7.96 bits/byte, and no PFS magic, `9FPR` or file names appear in the first MB.
- So the file system inside is encrypted. Writing a changed model into the package needs the
  PFS keys (from the keystone; fake packages use known keys, the PS5 derivation is not worked
  out here), re-encrypting the blocks, new `app.crc` entries, and no signature checks on top.
  Not attempted.

## A downloaded car made game-ready in Blender (2026-12-03)

- `tools/blender/make_game_ready.py` (headless Blender, `--disable-autoexec`, so a file's embedded
  scripts never run; it also drops them from the output) turns a car `.blend` into GTA's layout:
  subdivision removed, transforms applied, facing +Y with Z up, origin between the axles at axle
  height, wheels split into `wheel_lf/rf/lr/rr` (left = -X) with their origin at the hub, the rest
  merged by material into `bodyshell`, `glass`, `headlight_l/r`, `taillight_l/r`, `plate_f/r`,
  parented to `<name> > chassis`, triangulated, thinned to a budget (8k triangles per wheel, the
  rest to the body), exported as `.blend` and `.glb`.
- Suzuki e Vitara 2025 (`C:\Users\sains\Downloads\Suzuki_e_Vitara_2025_*.blend`, 1.43M triangles
  with subdivision, 108 parts, front at -Y, embedded script `Badge_Lumen_F8.py` not run):
  `game/custom/suzuki/evitara.{blend,glb}` (git-ignored: a third-party asset): 150k triangles,
  86k vertices (Ganado `_hi`: 119k), 4.31 x 2.02 x 1.63 m, wheelbase 2.69 m, wheel radius 0.364 m.
- Not in the game: GTA VI cars also need collision, a skeleton with door/bonnet/boot bones, LODs,
  GTA's shaders and textures, and vehicle metadata; and the archive loading and meshlet blockers
  above still apply.
- `tools/blender/add_vehicle_rig.py` (template: the Ganado `_hi` glTF) then gave the Suzuki:
  - the Ganado's full skeleton, 314 bones with the same names and parents (chassis, bodyshell,
    door_dside_f/door_pside_f and their droop bones, bonnet, boot, wheel_* with their _drive and
    suspension bones, seats, steering wheel, lights, plates, windows, mod attach points ...),
    each placed by section (between the axles by wheelbase, overhangs by their own lengths, width
    and height by the body), the wheel bones exactly on the hubs. Checked visually
    (`tools/blender/render_rig.py`): doors hinge at the front door edge, steering wheel on the driver's
    side (-X), lights and plates at the ends;
  - rigid skinning of each part to its bone;
  - LODs of 40,000 / 10,000 / 2,500 triangles (`evitara_lod1..3`);
  - a collision hull of 300 triangles (`col_evitara`).
  Files: `game/custom/suzuki/evitara_rigged.{blend,glb}`.
- Still missing for a real GTA VI car: the doors, bonnet and boot are not cut out of the body
  (the source model has them merged), so they cannot open; GTA's shaders and texture packs; the
  vehicle metadata (handling, vehicles meta, carcols); and the two blockers (writing new
  triangles, loading a changed archive).
- Collision check (`tools/blender/check_collision.py`): body vertices outside the hull 5.8%, by at most
  9 mm; hull surface to body median 4 mm, 90% within 7.6 cm, 8% of the surface more than 10 cm
  off the body (wheel arches, which the hull spans over the wheels, and the panoramic roof glass,
  which is in `glass`, not `bodyshell`). The dark patches in the render are the hull lying on the
  paint, not clipping. A real GTA collision is a composite (separate pieces per detachable part,
  materials per piece); this is one convex piece.

## GPU memory read, models still not there (2026-12-03)

- GPU-only memory (prot 0x30, 3.7 GB) is not in the CPU page tables (`kernel_proc_getpaddr`
  fails), and the debugger route returns blank pages for it. It is direct memory: the map entry's
  object is the direct-memory object, the entry's offset is at +0x58, and physical = 0x1_0000_0000
  + offset (measured on CPU-readable regions of the same object, start and middle). Read through
  the kernel's direct map (`KERNEL_ADDRESS_DMAP_BASE + physical`): 80% of its 4 KB pages hold data
  (it looks like block-compressed textures). `payload/vmprobe` dumps the entries.
- With all 10.5 GB read (CPU through the debugger, GPU through physical addresses) and the player
  in Jason's Ganado: `chassis_dummy` 0 times, `ganado_hi` 0, and the vertex-data samples of
  `ganado`/`ganado_hi` still only the same ~130 common patterns at unrelated addresses.
- So the game does not keep a loaded model in the form the archive stores it: names are dropped
  and the geometry is converted on load. Writing an edited model into memory cannot work this way.

## Writing new triangles: the last unknowns decoded (2026-12-03)

- Per-meshlet words (index data bit 30, one u16 per meshlet after the vertex list, two a word,
  0 in the last high half, zeros to 4 words): **the bone the meshlet is wholly bound to**, or
  0xFFFF where its vertices name more than one. Measured on `ganado_hi` (9 index buffers, 696
  meshlets): 558 of 567 one-bone meshlets state exactly their bone; 108 of 129 0xFFFF meshlets are
  mixed. The meshlet record's +0x0C keeps bit 31 = "words follow" (the writer used to clear it).
  For a vehicle the blend indices are bones of its own skeleton (own palette).
- openrage now writes them (`meshlet_bones`, `single_bone` in `write_geometry.rs`), so a geometry
  can take new triangles and a new vertex count.
- Channel 33 (vehicle damage lattice: lane 0 a cell, lanes 1-3 trilinear parameters; or bit 15
  with a reference position): a new vertex with no kept neighbour takes the cell form; outside
  every cell it is clamped onto the nearest cell; where no rule derives it at all it copies the
  nearest kept vertex's lanes (`nearest_rows`, 5 cm grid).
- 0x8C blend indices (only Ganado geometry 10, 234 vertices): bits 12-31 of a new vertex copy the
  nearest kept vertex's; the index comes from the edit.
- glTF reader takes three colour sets (`COLOR_0..2`, channels 24-26).
- Test (`tools/research/plus_one_vertex.py`: one extra vertex in every geometry): all 33 geometries of
  `ganado_hi` encode. The result does not fit in place (physical 7.36 MB -> 15.4 MB) because a
  buffer that grows is appended at the end; one that fits is written in its old slot. So a new car
  must keep each geometry's buffers within the old ones (the Suzuki: 86k vertices vs 119k).

## Public state of GTA VI vehicle modding (checked 2026-12-04)

Nobody has published a way to put a custom (or edited) vehicle model into GTA VI, on PS5 or anywhere else.

- **PS5 mod menus** (Americas menu v0.1.272, Leonida menu) spawn and tune the game's own vehicles and swap character models. None replaces a vehicle model with a new one.
- **VI-Patch** "Mandy/Vicky replaces Lucia" is a model swap between two models already in the game (code patch), not new assets.
- **forge9** ([nineforge0/forge9](https://github.com/nineforge0/forge9)) repacks RPF9 archives with a re-encrypted TOC, but fragment resources (vehicles) are on its to-do list, and its own mod repo says "nobody has shown yet that the game loads a repacked archive". Its static read of the Xbox executable found no RPF9 signature check on the load path (not a live test).
- The reverse-engineering list [awesome-gta6-reverse-engineering](https://github.com/Ahmet-Dedeler/awesome-gta6-reverse-engineering) has many exporters (SixNG, OpenVI, vice-lens, rpf9-explorer, ttpf-studio, 6to5m GTA VI to FiveM) and texture replacement (ttpf-studio), but no model importer and no console loading route.
- So our two pieces are ahead of what is public: writing a changed fragment back (openrage patch) and the Suzuki made game-ready. The open problem is the same for everyone: getting the PS5 build to read a changed file (APR reads only the game's own PFS files, see "The blockers").

Update later on 2026-12-04:

- **vicerpf** ([0x000NULL/vicerpf](https://github.com/0x000NULL/vicerpf)) is the first tool that claims the game loads a rebuilt RPF9 archive. This is on Xbox 1.0.2.1 under the VIctory mod loader, which turns the signature check off. Its README logs, dated 2026-12-01/02: a rebuilt common.rpf changed the build string in memory, and a rebuilt pause-menu texture dictionary showed new icons (the map icons did not change). This is self-reported, with no video. Models are export only, vehicle metadata does not convert yet, and the README says the PS5 build is not supported. For us this means a signature check exists on Xbox (forge9's static read missed it), so expect one on PS5 too.
- **OpenSix** ([cyberpulse2077/OpenSix](https://github.com/cyberpulse2077/OpenSix)) can write unsigned RPF9 archives, but does not show the game loading them. It covers Xbox only and has no model import.
- Also in the news: the ps5-mvfg frame gen and 60 fps patches, an "unofficial PC port" with its first mods, and DLSS via PS5 Remote Play on a PC. The videocardz articles on the last two could not be read (403).

Check on 2026-12-05: still nothing public for vehicle or model import. Releases since yesterday:

- VI-Patch v1.9.3 (custom radio folders) and v1.9.4 (gore and dismemberment). The console has 1.9.2.
- ViceTuner v2.0.0 (was ps5-fpsunlocker-gta6): web UI on port 6160, ReShade, camera/FOV, and its own frame gen. Do not run it alongside ps5-mvfg.
- ps5-mvfg v0.9 final: one ELF for PS5 and Pro. Test builds since then add VI-Patch's weather fix.
- vicerpf now links gta6mods.sh, a list of the Xbox mods that use it.
- forge9 has had no change since 2026-11-28.

Check on 2026-12-07: still no tool that imports a vehicle model, on any platform. New since the last check:

- **scripthook-vi** ([modpapi/scripthook-vi](https://github.com/modpapi/scripthook-vi)) is a ScriptHookV-style SDK with a working PS5 runtime for 01.002.001, our version. `shvi_run.elf` starts it in the game, and mods are built with ps5-payload-sdk as `<mod>.elf` plus `shvi_loader.elf`. It provides a native invoker, async vehicle spawning, a pool walk, and a trainer whose vehicle page has 34 features (handling included). On PS5, 177 of 182 trainer features worked. This gives us a script route for handling and spawn mods without any file changes. It does not cover new models.
- **ViceViewerVI** ([rpfexplorer/ViceViewerVI](https://github.com/rpfexplorer/ViceViewerVI)) is a read-only PS5 RPF9 explorer that uses keys from your own eboot. openrage already does this.
- The awesome list now has vicehook and gta6master (Xbox/PC script loaders), plus PC runtimes (larp CNF, ReVIctory at about 47 fps). None of these are PS5 file-loading routes.
- SixNG had many releases (0.39–0.40.1), all for ped/clothing export.

## Suzuki body on the Tulip (2026-12-07)

- Target: Declasse Tulip `tulip_hi` (`hash_c414b4a1b312090f`, 3 models, 27 geometries). Its wheels are not in this model: they come from the wheel bones (`wheel_lf` (-0.832, 1.470, -0.063), `wheel_lr` (-0.812, -1.476, -0.042); wheelbase 2.946 m, front +Y). So a new body goes over the Tulip's own wheels.
- Geometries by role (lod0): m1 g0 body paint (bodyshell, wings, bumpers), m1 g1 trim and grille, m0 g0/g1 doors, m0 g3 lamps, m0 g8/g9 tail- and headlight glass, m0 g10 windows, m0 g4/g5 door cards, seats and steering wheel, m2 g1 underside, engine and axles, m2 g3 dashboard and interior, m2 g4 floor.
- `tools/research/suzuki_groups.py` (headless Blender) cuts `evitara.blend` into paint, trim, glass and lights. It stretches the length by 1.0952 to match the wheelbase (2.69 -> 2.946 m), moves the body to the axle height (-0.0525), and decimates each group to vertex and triangle budgets.
- `tools/import/transplant_groups.py` writes the groups into geometries (every vertex bound to `bodyshell`, tangents from the normals, the old most common colour, UVs wrapped into -4..4) and empties the parts that would show through (one 1 mm triangle).
- Fit in place: counts below the old ones are not enough, because the meshlet data of the new triangles packs worse. The first try (paint 23.9k triangles, trim 19.8k) gave 8.13 MB against the row's 7.59 MB. Final: paint 10.5k vertices / 19.4k triangles, trim 10.1k / 14.5k, glass 667 / 1.2k, lights 1.4k / 2.5k. That fits in place: one chunk of 8,021,536 bytes.
- Re-exported from the patched archive and rendered: the e Vitara body is intact ([img/tulip_suzuki_render_side.png](img/tulip_suzuki_render_side.png)).
- Known limits: collision, physics and the low LOD `tulip` are still the Tulip's; the doors do not open (body bound to `bodyshell`); textures and shaders are the Tulip's (paint colour applies, the Suzuki's UVs only place the Tulip's maps); the interior is the Tulip's.
- **In game (2026-12-07 23:19): the Suzuki e Vitara body shows on PS5** in place of the Tulip ([img/suzuki_ingame.png](img/suzuki_ingame.png)). It has the Tulip's light blue paint on the body, the Suzuki badge and headlights, and the Tulip's wheels in its arches. The trim group came out chrome (m1 g1 is the Tulip's chrome and grille shader), and a jagged flap shows under the front-left bumper (decimation).

## Car colour: the Tulip's paint palette (2026-12-08)

- Car colours come from `common.rpf` entry `hash_247939e0c7e03c72` (14 MB XML, `CPaletteIndexedRecipeTintsArray`). Each item lists the vehicle's style recipes (`recipeCombinations`: e.g. `tulip` + `TULIP_AMBIENT_STYLE_MUSCLE`) and `tints`: a `sharedPalette` of 15-bit RGB colours (R = bits 10-14, G = 5-9, B = 0-4; the Tulip has 130, greys and blues) and 4 entries of 400 packed indices.
- File route: a same-size edit (every Tulip colour 0) patched into `common.rpf` (fits in place, 569 bytes differ). Served as a ShadowMount+ backport with ampr_emu, the console froze at game start and needed a restart. So replacing a top-level archive that the game always opens is not like the probed nested archives. The file is parked on the console as `common.rpf.off`.
- Memory route works: `payload/paint` finds the palette in the running game (one copy, a u16 array in file order, found in 7.1 GB of read/write memory) and writes black over all 130 colours. `paint-restore.elf` writes them back from the address the black run logged in `/data/vimod/paint_hits.txt`. It is undone on restart.
- Each tint entry's packed indices (8 or 9 bits, LSB first) address the entry's own palette and the shared palette together (largest index 351 = 222 + 130 - 1). The payload now blackens all 5 palettes (bit 15, a flag, is kept); every palette has one copy in memory.
- `paint-watch.elf` (`-DWATCH`) is sent before the game starts. It waits for `eboot.bin` and rescans until the palettes are in memory: all 5 were there on its third scan, before the world loaded. All were made black.
- Result: the player's own Tulip stays blue, both when the palettes are blackened after it loaded and before it loaded. Either the saved car keeps a colour stored in the save, or these recipe tints are not the body paint. Not tested yet: a Tulip spawned fresh in traffic. scripthook-vi's author found no native that sets vehicle colours (docs/TRAINER.md: "no colour or mod setter found").

## BMW i8 on the Tulip (2026-12-08)

- Source: a GTA V add-on car (`dac1ea-2015_BMW_I8.rar`, YCA-MODS, 2016). Its readme says the model comes from turbosquid.com, so this copy is very likely not licensed. Fine for a private test; check the licence before publishing it.
- It is an RPF7 `dlc.rpf` with OPEN encryption, so openrage reads it without GTA V keys: `rpf extract dlc.rpf <dir>`, then `rpf extract x64/vehicles.rpf <dir>` gives `i8.yft`, `i8_hi.yft`, `i8.ytd`. `mesh export i8_hi.yft i8_hi.glb`: 277k vertices, 352k triangles, 37 materials, one skinned mesh on a 63-bone GTA V vehicle rig (doors, windows, boot, every lamp, steering wheel, seats).
- Positions are in the GTA frame (X right, Y forward, Z up). Wheel bones come from the skin's inverse bind matrices: wheelbase 2.786 m (Tulip 2.946), track 0.788 (Tulip 0.832). One uniform scale of 1.0574 fits both, so the body sits over the Tulip's wheels without stretching.
- Shader names are joaat hashes (`openrage-cli hash`): E029BF8E vehicle_paint3, F9FB7331 vehicle_paint1, D963B58B vehicle_mesh, 1FA3ECEE vehicle_detail2, E515A6E7 vehicle_lightsemissive, 7C98D207 vehicle_vehglass, FFE6FBEA vehicle_badges, 1D5F09CE vehicle_tire, 2A92AEE4 vehicle_interior2, 0F8BD089 vehicle_dash_emissive, 8A7A2BEF vehicle_licenseplate.
- Vertex colours are ambient occlusion only. The colour of trim parts comes from `clr`, a 256x256 swatch atlas (greys, white, red, dark red, black, blue): a face's colour is the swatch its UVs sit on. `openrage-cli deflate` gives the raw `.ytd`; the texture headers (name pointer at +0x28, size at +0x50, format at +0x58, data at +0x70) give `clr` as A8R8G8B8, written out as a PNG.
- **More room than the Suzuki used.** Each Tulip geometry keeps its own buffers, so a slot that is emptied is room lost. The i8 fills every big slot by shader: paint 1.0 (body) and 0.0 (doors); trim 2.1, 1.1 and 0.1 (the underside slot alone held 36k vertices); glass 0.10; lamps 0.3; lamp lenses 0.8 (rear) and 0.9 (front); interior 2.3 and 0.5. About 98k triangles in all (Suzuki: about 38k), and it fits in place (one chunk of 8,021,536 bytes).
- `tools/import/gta5_car_groups.py` (headless Blender) reads the .glb itself and gives each triangle a group, a finish and a Tulip bone:
  - group from the shader and the source bone: paint on door bones goes to the door paint slot; lamp faces that look out of the car go to the lamp slot, and their housings go to trim on the same bone; glass on a lamp bone goes to the lens slots; interior bones and textures inside a cabin box (seats to steering wheel) go to the interior;
  - finish of `clr` trim from its swatch: white -> chrome, blue or red -> accent, the rest black;
  - bone: the source bone's Tulip namesake (`door_dside_f`, `window_lf`, `handle_*`, `boot`, `steeringwheel`, `headlight_l`, `indicator_lf`, `taillight_*`, `brakelight_*`, `reversinglight_*`, lens `*_glass`), else `bodyshell`. Tags are `<finish>@b.<bone>`.
  - Wheels, tyres and the plate are dropped (the Tulip's wheels stay).
- `tools/import/transplant_groups.py` now binds a tag's `b.<bone>` part to that bone. `bonestyle=<finish>:<m.p>` gives it the look of the Tulip vertices on the same bone (each lamp gets its own lamp's look). Styles are read from the car as it was, so a slot can be styled from one that this run has already replaced.
- Commands:
  ```
  VIMOD_TULIP_GLTF=<tulip export>/hash_c414b4a1b312090f.gltf blender -b --factory-startup --disable-autoexec \
    --python tools/import/gta5_car_groups.py -- game/custom/i8/i8_hi.glb game/custom/i8/clr.png game/custom/i8/groups \
    paint=12500:19000 paintdoor=2400:3900 trim_a=23000:24000 trim_b=12500:14500 trimdoor=8400:9400 glass=950:1100 \
    lamps=2300:2300 lens_r=1250:1500 lens_f=400:490 int_a=5000:6000 int_b=5200:7400
  python tools/import/transplant_groups.py $SRC hash_c414b4a1b312090f game/custom/i8/groups $OUT bodyshell \
    put=1.0:paint 'style=1.0:1.0:>0.95' put=0.0:paintdoor 'style=0.0:1.0:>0.95' \
    put=2.1:trim_a 'style=2.1:2.1:<-0.15' put=1.1:trim_b 'style=1.1:2.1:<-0.15' put=0.1:trimdoor 'style=0.1:2.1:<-0.15' \
    'tag=chrome:1.1:bone:grill' 'tag=accent:1.1:bone:grill' put=0.10:glass 'style=0.10:0.10:>-5' bonestyle=glass:0.10 \
    put=0.3:lamps 'style=0.3:0.3:>-5' bonestyle=lamp:0.3 put=0.8:lens_r 'style=0.8:0.8:>-5' put=0.9:lens_f 'style=0.9:0.9:>-5' \
    bonestyle=lens:0.8 put=2.3:int_a 'style=2.3:2.3:>-5' put=0.5:int_b 'style=0.5:0.5:>-5' \
    empty=0.2,0.4,0.6,0.7,0.11,1.2,1.3,2.0,2.2,2.4,2.5,2.6,2.7,2.8,2.9,2.10
  ```
  ($OUT = `game/ampr/i8_from/vehicles_cars_muscle.rpf/hash_c414b4a1b312090f.fragment`), then `rpf9 import ... --from game/ampr/i8_from --out game/ampr/i8_patched`.
- Render: [img/tulip_i8_render_side.png](img/tulip_i8_render_side.png), [img/tulip_i8_render_rear34.png](img/tulip_i8_render_rear34.png). Not yet in game (console offline).
- Still thin: paint 58k -> 16k triangles, lamps 27k -> 1.3k. Most of the trim budget goes on the underside and engine bay, which could be dropped to give the visible parts more.
- **In game (2026-12-08 19:52): the i8 shows on PS5** ([img/i8_ingame_first.jpg](img/i8_ingame_first.jpg)): body, grille, angel-eye headlights lit, and the Tulip's paint on the body. On top sat the saved car's mod-shop parts: a raised Tulip bonnet and a rear wing.
- Mod-shop parts are separate fragments in the same archive. openrage keeps their real names in the node names (`tulip_bonnet_mu_01_hi.#ft`), so they can be found without the hash list: 337 `tulip_*` parts (spoilers, bonnets, intakes, blowers, bumpers, wings, exhausts, roof racks, and their `dmg_` versions; the `tulip2_*` parts are another car). `tools/import/blank_parts.py` leaves each with one 1 mm triangle. All 338 rows fit in place (49 MB written).

## scripthook-vi and the emulator's 10 s timeout (2026-12-08)

- scripthook-vi (CI build, run 47892008260; `shvi_run.elf` built locally) injects into the running
  game. Mods go in `/data/shvi/mods/` (one `.elf`). Send `shvi_run.elf` only once per game session.
- **First try crashed the game.** klog: ampr_emu aborted on a counter wait after 10 s
  (`kNativeCompletionTimeoutNs`). The injection pauses the game, so streaming work did not finish
  in time. Raised to 120 s (`tools/patches/ampr_emu/0001-longer-native-completion-timeout.patch`,
  built by `tools/build-ampr-emu.sh`). The game then stayed up with scripthook in it.
- ShadowMount+ keeps the fakelib unwrapped on the console (692,440 bytes for our 636,080-byte
  SELF), so a size check after upload does not tell builds apart; the build date in klog does.
- The trainer takes input (L1+R3) but its menu is not drawn on a 2560x1440 HDR output. Next test:
  2160p or 1080p with HDR off.
- The trainer's command file (`/data/shvi/trainer_cmd.txt`, `spawn.vehicle <name>`) is not read:
  code in the game's process cannot open it (sandbox).

## Repo cleanup and the import command (2026-12-09)

- Tools sorted into `tools/import/`, `tools/console/`, `tools/blender/`, `tools/research/`; patches
  into `tools/patches/<project>/`. Console address and ports come from `vimod.env` (git-ignored).
- `tools/import/import_car.py`: `fetch` (executable with `SITE SELF`, then the Tulip's archive cut
  out of `levels_concat.rpf` in 32 MB FTP pieces, sha256 checked), `setup` (index and emulator),
  `build`, `install` (backport upload, index entry), `restore`. The donor is
  `tools/import/profiles/tulip.json`.
- `tools/import/ytd_texture.py` replaces the one-off swatch dump; its `clr.png` for the i8 is byte
  for byte the earlier one.
- Check: `build game/custom/i8/dlc.rpf` gave an archive with the same sha256 as the one tested in
  game (`d21ab30b...`). `fetch`, `install` and `restore` were tested against a local FTP server
  only; the console was off.


## BMW M3 G80: black spikes, and the bone-list rule (2026-12-09)

- Second add-on car through `import_car.py`: an M3 G80 download (`.zip` holding the car three times: Add-On `dlc.rpf`, FiveM, and a "Replace" copy named `sentinel`). New: body paint in `vehicle_paint4`, an inside copy of each window (`vehicle_vehglass_inner`, now dropped), `vehicle_emissive_opaque`. The shader table in `gta5_car_groups.py` is now built from GTA V shader names (joaat), all paint, glass and lamp variants.
- In game the M3 showed its body and paint, but in a few frames of a 10 s recording huge black triangles fanned out from the rear of the car to the camera, pointing another way each frame (`game/screenshots/20261209_215104_m3.webm`, frames 125-126, 196-199, 303-304).
- Cause (likely, not yet confirmed): vertices bound to bones their model did not have. The game skins a model's blend indices through that model's bone palette; `rpf9 import` adds a missing bone to the palette (`write_palette`), and openrage reads the result back consistently, but a vertex that reaches a zero matrix in game lands at the camera (rendering is camera-relative), which is what the frames show. The M3 was the first car to add a bone to model 0 (`bodyshell`, its glass) and `boot` to model 1's paint slot.
- **Did not fix it** (tested in game the same evening): the spikes stayed. The bone-list rule is kept as an option (`modelbones` argument to `transplant_groups.py`), off by default.
- Second guess, now on the console: **glass on a non-window bone.** 823 of the M3's glass vertices were on the body (`bodyshell`), since the M3 skins its windows to the chassis; the i8's glass was all on window bones. The spikes are dark and start at the rear window. `gta5_car_groups.py` now gives glass without a window bone of its own the Tulip window bone by the face's direction and place (`window_for`). The i8 is unchanged (same sha256). Waiting on a test in game.
- Earlier attempt: `transplant_groups.py` bound each new vertex only to a bone its model's original vertices already use: `<bone>_mesh` (`boot` -> `boot_mesh`), then `bodyshell`, then `chassis`. No palette grows. For the M3: model 0 `bodyshell` -> `chassis`; model 1 `boot` -> `boot_mesh`, lamp bones -> `bodyshell`; model 2 `dials` -> `bodyshell`. Rebuilt and installed; waiting on a test in game.
- The i8 builds differently from now on (its model 1 and 2 lamp-trim and interior vertices move to bones those models have).

## Other donors, and glass on window bones (2026-12-09, evening)

- New donor profiles: `asterope2.json` (Karin Asterope GZ, `asterope2_hi`) and `bogan.json` (Bravado Bogan, `bogan_hi`), both in `data/levels/americas/vehicles/vehicles_cars_sedan.rpf` (nested `0x53d561442fb2f882` at 195,211,042,528, 879,892,080 bytes, sha256 `17ec41e7...`). Vehicle archives found in `levels_concat.rpf` by `hash64("levels/americas/vehicles/vehicles_cars_<kind>")`: sedan, sport, compact, coupe, suv, muscle, pickup, super, luxury; `vehicles_vans`, `_trucks`, `_utility`, `_industrial`. A model is found in an archive's 16 MB head by `hash64("<name>_hi")`. Bravado models: buffalo, buffalo6, bogan (sedan), banshee (sport), gauntlet4/5 (muscle), bison (pickup), youga2, rumpo (vans).
- Profiles now carry `axles` (front y, rear y, height, from the wheel bones' inverse bind matrices), passed to `gta5_car_groups.py` as `VIMOD_DONOR_AXLES`; the Tulip keeps its built-in values. A bone name the donor spells otherwise (`interior` / `Interior`) is matched without case.
- The Bogan has no door slots: door paint and trim fall back into the body groups (`FALLBACK` in `gta5_car_groups.py`), still on the door bones. Its paint slot was found by the roof's look: `COLOR_1.w` 0.22, as on the Tulip's roof paint (trim 0.25).
- **M3 on the Bogan, in game (23:00):** paint, grille, glass, wheels and interior right; spikes fewer, but black strips hung straight down from the mirrors ([screenshot](../game/screenshots/20261209_230000_bogan.jpg), git-ignored). Cause: the M3's mirror glass and lamp covers are on `misc_*` bones, and `window_for` had put them on side-window and windscreen bones. Side windows roll down in game, so the mirror glass slid down with them. Now `other_glass` sends glass outside the side-window line to chrome trim on the body, and glass below the windscreens to the lens slots (front or rear, that side's lamp-glass bone); only the rest goes to window bones. The window slot now holds only windows (decimation ratio 0.74, was 0.09). Installed; waiting on a test in game.
- **Doors (23:05):** opening the M3-on-Bogan's front door swung only its black inner trim; the red outer panel stayed on the car, and dark glass triangles stretched from the body to the open door ([screenshot](../game/screenshots/20261209_230528_doors.jpg), git-ignored). The Bogan has no door slots, so door paint shares a slot with the body paint, and its meshlets mixed door and body vertices.
- Reading (unconfirmed): a geometry with per-meshlet bone words (bit 30 of the index header) moves a one-bone meshlet by its bone, and our mixed meshlets (bone word 0xFFFF) are not skinned per vertex the way the triangles say. The i8 and the Suzuki had their door paint in a slot of its own, so their door meshlets were all door. This may also explain the earlier spikes.
- Fix: `transplant_groups.py` sorts each slot's triangles by bone, and a second openrage patch (`tools/patches/openrage/0002-cut-meshlets-by-bone.patch`, `meshlets_by`) closes a meshlet where the bone changes, when the geometry has per-meshlet bone words. Every meshlet of new geometry is then wholly one bone's. Round trip unchanged; a clean openrage checkout plus 0001 and 0002 gives the built tree. Installed; waiting on a test in game. The openrage build before this patch is kept as `bin/openrage-cli.before-meshlet-cut`.
- **That made it worse (23:15, [recording](../game/screenshots/20261209_231459_doors.webm), git-ignored):** glass looked shattered with the doors shut, and opening the boot threw long red streaks off the back. Cause: the bone sort scrambled the vertex order. Every stock GTA VI geometry (all slots of the Tulip and the Bogan) stores its vertices in the order its triangles first use them, and so did every group out of Blender (the i8's slots too). Stock meshlets do share vertices and reach back thousands of vertices, so the buffer is not simply the meshlet lists end to end; first-use order is the rule they all keep.
- Now: `first_use_order` in `transplant_groups.py` groups triangles by tag (part and bone) and renumbers vertices by first use; every slot checks 1.00. Kept the 0002 meshlet cut. Installed; the door problem from 23:05 (outer panel left behind, glass stretched) is what this round tests.

## How a vehicle is built, measured on 12 stock cars (2026-12-09, night)

Research pass before more import code. Spec: [vehicle-format.md](vehicle-format.md).

**Method.** Our openrage build now writes each fragment's raw sections next to its glTF when
`VIMOD_RAW=1` is set (`tools/patches/openrage/0003-raw-sections-for-research.patch`: `<stem>.virtual`,
`.physical`, and `.debug.txt` with the fragment and skeleton as openrage reads them). The build before
this patch is `bin/openrage-cli.before-research`.
```
VIMOD_RAW=1 openrage-cli rpf9 export <archive> --out game/research/raw/<car> --kind fragment \
  --under <archive name>/hash_<hash64("<car>_hi")>.fragment --exe game/eboot.self.bin
```
Cars: tulip, dominator, vamos, chino, phoenix, ruiner, stallion (`_muscle`); bogan, asterope2, buffalo,
sultan, stanier (`_sedan`). Scripts in `tools/research/`: `vehfmt.py` (reader), `skin_census.py`,
`meshlet_words.py`, `ch33_census.py`, `bounds_check.py`, `fragdebug.py`, `exp_tulip_parts.py`. Output of
the census: `game/research/out/skin_census.txt`.

**Skinning (Q1).** `python tools/research/skin_census.py`
- A blend index is a **skeleton bone index**, the same number the meshlet bone word uses: 10,630 meshlets
  name exactly their vertices' one bone.
- The model "palette" is a bone mask that equals the bones of the model's **geometry 0** (+`chassis`)
  on all 36 models. Vertices use many bones outside it (on the Tulip model 0: windows, lamps, seats,
  steering wheel). So it is not a palette. Earlier reading "a vertex reaching a zero bone matrix
  through the palette" (BMW M3 section) does not hold in this form.
- Bone words: 10,630 one bone; 1,617 0xFFFF and mixed; 935 0xFFFF with one bone; 827 set but not the
  vertices' only bone. 105 of 371 geometries have no blend indices at all and are bound by the word.
- Stock 0xFFFF meshlets mix doors with other bones (Tulip `door_dside_f` + `door_dside_r`, Chino
  `chassis` + `door_pside_f`, Stanier `chassis` + `door_dside_f`), and those doors open. So 0xFFFF means
  "skin each vertex by its own index", and our meshlet words were not why the doors failed.

**Doors and moving parts (Q2).** The door panels are in model 0 geometry 0 (door paint) and 1 (door
trim and glass frames) on the Tulip, Vamos, Chino, Stanier and Sultan. The Bogan and Dominator put the
door paint in model 1's body paint geometry. Each door is one bone (`door_dside_f`, ...) and one
fragment group. Paint goes on `bonnet_mesh` and `boot_mesh`, not on `bonnet` and `boot`.

**Channel 33 decides more than damage (Q3).** `python tools/research/ch33_census.py`
- Cell form (bit 15 clear: cell, then trilinear parameters): **cells belong to parts**. On the Tulip,
  `door_dside_f` uses only cells 179–182, `door_pside_f` 196–199, `door_dside_r` 188–191,
  `bonnet_mesh` 150–165, `boot_mesh` 166–174, and the body and chassis 0–~60. The Bogan has the same
  pattern (`door_dside_f` 150–153).
- Bone form (bit 15 set): lane 0 is a bone index (97% the vertex's own bone), lanes 1–3 its model
  position. Used by lamps, side windows, wipers, steering wheel, mirrors and suspension.
- No car has a lattice record. The cell corners are not in the fragment.
- **Our M3-on-Bogan build breaks the rule** (export of `game/custom/m3g80/out/vehicles_cars_sedan.rpf`
  into `game/research/raw_built/m3_bogan`): of the front door vertices, 1,120 and 1,384 are in their own
  door's cells, but 341 + 857 are in chassis cells and the rest in rear-door and interior cells. 9,146
  `bodyshell` vertices are in door cells. `boot` vertices: 561 in chassis cells, 205 in `boot_mesh`
  cells. openrage takes a new vertex's cell from the nearest kept vertex of the same geometry, whatever
  its bone.
- This matches what was seen: the outer door panel stayed on the body (door vertices in body cells), the
  glass stretched to the open door (body vertices in door cells), and opening the boot threw streaks.
  Not yet proven; test A below checks it on a stock car.
- The game positions vertices by channel 0, not by the cell parameters. The flat-roof Tulip kept
  channel 33 at the same vertex count and showed its new roof.

**Glass (Q3).** Root +0xF0 (`HWGV`) has one window per glass piece, each tied to a child on a window
bone. The first 64 bytes of a window are a matrix that maps that window's glass into its shattermap
grid (u in 0..width) and onto its plane (stock d within ±0.06). The M3 glass on the Bogan is outside
the maps: `window_lf` u 8..50 on a 34-wide map, `windscreen_r` v −34..40 on 37 rows, plane distance up
to 0.44. The windows' headers are unchanged from stock. What the game draws for glass outside its map
is not known. The newest screenshot (`game/screenshots/20261209_232208_doors.jpg`, the build with
first-use order) shows all glass as shards and the near door's red outer panel left on the body.

**Lamps (Q4).** The colour channels hold the same values on every lamp bone, so a lamp lights by its
bone. The archive's registry resource (`hash_286d205ba75accb8`, `rpf9 export --kind resource` gives
XML) has the coronas: `tulip_hi` has 19 `coronaPositions` at the Tulip's lamps and a `coronaLUT` from
bone hash to corona index. A new body keeps the Tulip's glow points unless this is edited.

**Bounds and LODs (Q5).** `python tools/research/bounds_check.py <raw folders>`: the drawable and
geometry boxes hold their vertices in stock and in our builds. Meshlet spheres in stock hold their
vertices to within the 1/16 m centre grid; ours hold them exactly. Word 3 bits 12–31 of a meshlet
record are a normal cone (0 = none on 750 of 1,136 stock meshlets); openrage writes 0, which is safe.
The registry lists each car's three LODs: `tulip_hi` (to 15 m), **`tulip_mid`**
(`0x4d1922da7a173f69`, to 30 m) and `tulip`. Our pipeline changes only `_hi`, so past about 15 m the
stock Tulip shows. Not yet checked in game.

**Spawning (Q6).** scripthook-vi has no commits since 2026-12-07; its menu still draws on a virtual
2560×1440 screen. **Vice Suite** (voidgrain/vice-suite v1.4.1, 2026-12-01) draws its own menu into the
game's 4K HDR10 or SDR buffers and spawns any of 254 vehicles (a Tulip spawn shows our body). It and the
Web Trainer (deFIATer, v1.2.1) both need **etaHEN with ps5debug-NG on port 744**. etaHEN is installed
(`/data/etaHEN`) but was not running (port 744 closed). Not tried yet.

**Adding a car (Q6).** The vehicle archive itself registers its cars (`CVehicleResourceData`: name,
wheels; `CVehicleModResourceData` per renderable: LODs, box, coronas). There is no `vehicles.meta` by
that name in `data.rpf` or `common.rpf`. A new car needs new rows in the archive and its registry, which
the signed table blocks (see "The blockers"). For now, replacing is the route.

**Prior art (Q7).** The awesome list (refreshed 2026-12-09) still has no vehicle or model importer. 6to5m
converts GTA VI vehicles to FiveM (export only), and PercyStar reads "vehicle configurations". GTA V's
vehicle glass windows (CodeWalker) have the same matrix-plus-shattermap layout (from memory, not checked).

### Test A on the console: door cells only (2026-12-09)

- `python tools/research/exp_tulip_parts.py door-cell <out>`: a copy of the **stock** muscle archive in
  which only lane 0 of channel 33 changes. All 2,766 cell-form vertices of `door_dside_f` (model 0
  geometries 0 and 1) go into body cell 16. Blend indices, meshlet words and positions are unchanged
  (2,766 bytes; `verify-patch` passes).
- Uploaded to the backport path (checked: the same sha1 over the row and over the patched range). The
  previous file there was our `mgt` build, which is still at `game/custom/mgt/out/`.
- **What to look at:** a stock Tulip (the car is the stock Tulip, nothing else changed). Open the
  **driver's door** (get in, get out). If its outer panel stays on the body while the inner trim and frame
  swing, cells decide which part a vertex follows. If the door opens normally, cells only carry damage,
  and the door problem is elsewhere. A wrong draw can also show while driving (cells deforming in a
  crash).
- **Result (2026-12-10 00:08, `game/screenshots/20261210_000820_testA.webm`, frames in
  `game/screenshots/testA/`):** the driver's door opened normally. Its blue outer panel and stripe swing
  with the door, and nothing stretches. The car was a stock Tulip (not the `mgt` body that was there
  before), so the test archive loaded. **So a vertex's damage cell does not decide which part it
  follows.** The cell theory for the door bug is wrong, and fix 1 below is not supported. Cells still
  belong to parts in stock data; what they do (damage only?) is open.
- Also checked: in our M3-on-Bogan build most vertices in the driver-door area are on `door_dside_f`
  (paint slot: 416 door, 107 body), so a wrong bone on the outer skin does not explain the bug either.
  Our build writes one constant value in colour channels 24 and 25 on every vertex, where stock door
  paint varies (ch24.w about 60 on doors, 0 on the body); what these channels mean is unknown.
- Next, test B′ (`exp_tulip_parts.py door-word`, built in `game/research/exp/door-word/`): only the
  27 meshlet words that name `door_dside_f` (model 0, geometries 0 and 1) are set to `bodyshell`.
  If the driver's door panel then stays on the body, a set word overrides the vertices' own bone.
- Test B, ready but not uploaded: `boot-index` moves only the boot's blend indices to `bodyshell` and its
  meshlet words to 0xFFFF, and leaves channel 33 alone. If the boot lid still opens, blend indices do not
  decide either.

### Test B′ and the real door cause (2026-12-10)

- **Test B′** (`exp_tulip_parts.py door-word`: only the 27 meshlet words naming `door_dside_f` set to
  `bodyshell`; `game/screenshots/20261210_001505_testB2.webm`, frames in `game/screenshots/testB2/`):
  the driver's door opened normally, outer panel included. So the meshlet word does not override the
  vertices' own bone either. Together with test A: a vertex follows its blend index (channel 20), and
  neither its damage cell nor its meshlet's word changes that.
- **So what stayed behind on the M3 is other geometry.** Drawing the M3-on-Bogan build from the driver's
  side (`python tools/research/side_by_bone.py <png> <raw>:1:0,1`, output in `game/research/out/`)
  shows the front door skin is on `door_dside_f`. But body-bone triangles fill most of the front door
  opening and all of the rear doors, where the stock Bogan's body has holes
  (`game/research/out/body_only_side.png`). In the front door area 546 body-bone triangles sit at the
  same depth as the door skin (x −0.83..−0.69 m): a second skin that stays when the door opens.
- **They come from the source car.** `python tools/research/source_bones.py game/custom/m3g80/m3g80_hi.glb`
  counts triangles per GTA V bone. In the driver-door area most are on **`mod_w`** (1,995) and
  `misc_x` (304). Over the whole car: **30,674 triangles on `mod_*` bones** (`mod_w` 16,364, `mod_h`
  11,540, `mod_g`, `mod_d`, `mod_c`, `mod_m`) and about 27,000 on `misc_*` bones. In GTA V these are
  mod-kit parts, hidden until that mod is fitted. `gta5_car_groups.py` has no rule for them, so they
  became `bodyshell` geometry drawn on top of the car. The i8 has no `mod_*` bones (only `misc_g`, 19k
  triangles), which fits it looking right.
- **Rear doors:** the M3's `door_dside_r` and `door_pside_r` (17,281 triangles) and `handle_*_r` are not
  in the `DOORS` map, so they became body. The Bogan has rear door bones (`door_dside_r`, `door_pside_r`).
- The mod-kit overlays may also explain the stretched glass and boot streaks; that is not checked.

### Next fixes, ranked again (2026-12-10)

1. **Drop `mod_*` triangles** in `gta5_car_groups.py` (GTA V hides them by default). Check `misc_*` part by
   part: the M3 has mirror glass and lamp covers on some of them, and the i8's `misc_g` is 19k
   triangles of real body.
2. **Map rear doors:** `door_dside_r` -> `door_dside_r`, `door_pside_r` -> `door_pside_r`, `handle_*_r`
   and `window_lr/rr/lm/rm` onto them, where the donor has rear doors (the Bogan and Asterope GZ do; the
   Tulip's are `door_dside_r` and `door_pside_r` too).
3. Glass inside its windows (window matrices), as before.
4. Write `_mid` and the low LOD.
5. Registry coronas and box.
6. Channel 33 cells and meshlet words: no longer suspected for the doors.

### Next fixes, ranked by the evidence (2026-12-09, superseded by the list above)

1. ~~**Channel 33 by bone**~~ (test A: cells do not decide which part a vertex follows; keep for damage only, low priority): give each new vertex a cell its own bone
   owns in stock (door vertices -> that door's cells, `boot_mesh` -> 166–174, ...), with parameters from
   that cell's fitted corners. Use the bone form (bit 15 + bone + position) for bones stock uses it for
   (lamps, side windows, mirrors, wipers, steering wheel). Map source bones to the donor's cell-owning
   bones (`boot` -> `boot_mesh`, `bonnet` -> `bonnet_mesh`), and source rear doors to `door_*_r` (the M3's
   rear door paint is now on `bodyshell`).
2. **Glass inside its windows:** write each window header's matrix so the new glass maps into its
   existing grid (same size), or keep the new glass on the donor's window planes. Measured mismatch; the
   in-game effect is not tested.
3. **Write `_mid` and the low LOD** too, from the same groups, decimated further. Today only `_hi` is
   changed (drawn to 15 m).
4. **Registry:** move `coronaPositions` to the new lamps, and set `boundingBox` to the new body
   (registry XML, through `rpf9 import`).
5. Meshlet words: write the one bone where a meshlet has one, as stock does; 0xFFFF elsewhere. The
   current builds are equivalent to stock in meaning, so this is low priority. The model "palette"
   mask: leave it as openrage writes it (it is not a palette).
6. Spawning: start etaHEN + ps5debug-NG and try Vice Suite's spawner (needs the user: it changes what
   runs on the console).

### M3 on the Bogan, rebuilt without mod-kit parts (2026-12-10)

- `gta5_car_groups.py`: triangles on `mod_*` bones are dropped (`VIMOD_KEEP_MOD=1` keeps them); the rear
  doors and rear handles (`door_dside_r`, `door_pside_r`, `handle_*_r`) map to the donor's bones of the same
  name, and a handle the donor lacks goes with its door.
- Rebuilt with `import_car.py build <zip> --name m3g80 --donor bogan` (`game/custom/m3g80/out/bogan/`; the
  build before is kept as `out/vehicles_cars_sedan.before-modfix.rpf`). Drawn from the driver's side
  (`game/research/out/door_bones_side2.png`, `body_only_side2.png`): the rear door is now on its own bone,
  and the body has open door holes like the stock Bogan.
- Installed on the console while the game was running (checked over the changed range, 69.1–77.8 MB into
  the archive). Not yet seen in game.
- **In game (2026-12-10 00:22, `game/screenshots/20261210_002218_m3fix.webm`, frames in
  `game/screenshots/m3fix/`):** the front door's outer skin now opens with the door; no body panel is left
  in the opening. The car looked clean until Jason broke into it (a locked parked car: he smashes a
  window). Then black shards spread over the windscreen and bonnet, and long thin streaks ran from the
  car to the ground. No triangle of the build straddles two bones (0 of 56,765, as in stock), so the
  streaks are not stretched mixed triangles. They start with the break-in, which points at the glass
  breaking system.
- **Window matrices refitted:** `tools/import/fit_glass_windows.py <archive> <row start> <raw export>`
  rewrites each window's matrix from the new glass on its bone: the plane through the glass, the stock
  axes projected onto it, the stock cells per metre shrunk where the glass would not fit, centred on the
  map; map size and contents kept. For the M3 on the Bogan: windscreen v −17.6..28 -> 0.5..39.5 (map 40
  rows), `window_lf` u 8..50 -> 0.5..33.5 (map 34 wide), plane distance 0.44 -> 0.18 m at most. openrage
  still reads the glass block (it checks the block re-encodes byte for byte). 6 matrices = 384 bytes in
  the archive. Before: `out/bogan/vehicles_cars_sedan.before-glassfit.rpf`. Uploaded live and checked.
  Not yet seen in game.
- **Still broken after the window refit (2026-12-10 00:26, `game/screenshots/20261210_002622_glassfit.webm`,
  frames in `game/screenshots/glassfit/`):** the side glass was already gone before the door moved, red
  streaks crossed the cabin, and as the driver's door opened a large dark, glass-coloured sheet grew from
  the windscreen's lower corner to the front wheel and the ground. Later, black jagged patches covered the
  bonnet and roof.
- Checked offline: no triangle mixes bones by channel 20 (0 of 56,765), and only 9 vertices have a
  channel-33 bone form that names another bone (tiny empty slots). Neither explains a moving sheet.
- **Test C (live on the console):** the M3 build with only the glass geometry (model 0 geometry 9,
  `vehicle_vehglass`, 1,200 vertices) collapsed to one point (channel 0 only), so the glass cannot be
  seen. If the sheet and the patches go, they are the glass mesh; if they stay, another slot draws them.
  `game/research/exp/m3-noglass/`.
- **Test C result (2026-12-10 00:29, `game/screenshots/20261210_noglass.webm`, frames in
  `game/screenshots/noglass/`):** with the glass collapsed, the dark sheets were mostly gone, so they were
  the glass mesh. Still seen: a fan of thin red lines on the rear seat, and at one point the whole body
  vanished, leaving the wheels and the driver.
- **The vanishing body:** every donor profile blanked `<car>_mid` together with the mod-shop parts
  (`blank_parts` regex `^bogan_`, except only `_hi` and the low model). `bogan_mid` is the model drawn
  from about 15 to 30 m, so the car turned invisible there. The profiles now also except `<car>_mid`
  (tulip, bogan, asterope2): the stock mid model shows instead, until we write our own.
- **Slivers from thinning:** our groups had 178 triangles with an edge over 0.8 m (up to 2.2 m); the M3
  source has 26, none of them thin (the source's thin strips, such as chrome trim, are all shorter than
  0.8 m). Blender's decimation makes them. `gta5_car_groups.py` now drops triangles longer than 0.8 m that
  are thin (height < length / 15): 56 in paint, 60 in trim_b. Likely the red fan and some streaks.
- The BMW roundel does not show because the car's own textures are not used yet: badges take a Bogan
  material (known limit, README "Next steps").
- Rebuilt and uploaded (glass kept, windows refitted, `bogan_mid` stock again, slivers dropped).

### Live skeletons in memory (2026-12-10)

- `payload/bonescan` (read only; `sh payload/build.sh bonescan`) searches the game's read/write memory
  (7.1 GB, 1–2 min) for the local translations of four Bogan bones (boot, bonnet, `wing_lf`, `bumper_r`)
  and saves 40 KB around each boot match to `/data/vimod/bonescan/`. The game kept running.
- Found: the Bogan skeleton's live local transforms, **0x30 bytes per bone, in bone order**:
  translation xyz (+4 bytes of other data), scale xyz (+pad), quaternion xyzw. Three copies near the
  M3 (0x117e2c4460, 0x117e2c86c0, 0x117efb6540): two cars or double buffers.
  `python tools/research/bonescan_read.py game/research/bonescan/base game/research/raw/bogan` lists
  each bone against the rest pose. Baseline (car parked, no mods fitted): **no bone has a scale other
  than 1**. Many quaternions differ from the bone records' (the records' rotation is not the live
  local rotation in the same convention), so rotations are compared between scans, not with the file.
- The payload now saves each match the moment it is found: in the shop the game moves and reloads the
  car, and memory read a minute later (after the whole scan) no longer held the skeleton.
- **In the mod shop, spoiler removed** (`game/research/bonescan/shop2`, `game/research/out/bonescan_shop2.txt`):
  again **no bone with a scale other than 1**. Compared with the baseline, the first shop skeleton differs
  only by animated bones (brake discs and wheels turned, fan, wipers, mirror glass); at the baseline
  `window_lf_mover` was 0.385 m down (the broken-in window). The second array in the shop is offset (it
  matches the translations' pattern shifted), probably the global matrices, and is not comparable as is.
- So this game does **not hide mod-shop parts by scaling bones to zero**, and the earlier theory that the
  black triangles are vertices on a zero-scaled bone ("BMW M3 G80" section) is unlikely. How a fitted mod
  hides the stock part is open; per-meshlet bone words (which name the one bone a meshlet belongs to)
  would let the GPU skip a hidden bone's meshlets, which may be what they are for. Not tested.
- Live swaps: according to the user (2026-12-10), after a backport archive is replaced while the game runs,
  walking away from the car and coming back brings it back from the new archive; no restart needed.
- M3 in the mod shop (2026-12-10 00:44, `game/screenshots/20261210_004420_v4.webm`, frames in
  `game/screenshots/v4/`): the car looked whole (body, rear, grille, lamps); still black wedges across the
  front door and red bars in the rear cabin, likely more thinning damage. `gta5_car_groups.py` now welds
  vertices only within each part before decimating (welding across parts let the decimator collapse
  edges over part borders). Thin triangles over 0.3 m after that: paint 149, trim_a 138, trim_b 490.
  The user judged the M3 download too poor and switched to the i8.
- **i8 on the Bogan (2026-12-10):** `import_car.py build game/custom/i8/dlc.rpf --name i8 --donor bogan`
  with all fixes so far (mod-kit parts dropped, rear doors mapped, slivers dropped, per-part welding,
  `bogan_mid` kept), then `fit_glass_windows.py` (6 windows; side glass u −6..53 -> 0.5..33.5, plane
  distance 0.10 -> 0.01 m). Installed live in place of the M3 and checked on the console.
- **i8 on the Bogan in game (2026-12-10 00:50, `game/screenshots/20261210_005004_i8bogan.webm`):** the user
  found the body much better than the M3; inside the cabin, bands meet at one point. Offline the interior
  groups look normal (`game/research/out/i8_interior.png`), and no fan of more than 6 slivers meets at one
  point in any group, so the bands are made in game. Interior geometry: model 2 geometry 3 (u8x1,
  `interior` bone 133, 17,207 vertices), plus `interior` vertices in the two weighted trim slots (model 1
  geometry 1, model 2 geometry 1).
- **Test D (live):** `tools/research/collapse_slot.py` hides model 2 geometry 3 only (positions collapsed;
  `game/research/exp/i8-noint/`). If the bands go, they are in that slot.
- **Test D result (00:52, `game/screenshots/20261210_005229_testD.webm`):** with model 2 geometry 3 hidden
  the seats were gone, and the bands were still there, meeting near the top of the windscreen. Not that
  slot. Weights of the two weighted slots are clean (every vertex sums to 255, as in stock).
- **Test E (live):** the normal i8 build with only channel 33 of the glass (model 0 geometry 9, 1,007
  vertices) rewritten in the stock bone form: lane 0 = 0x8000 | own bone, lanes 1–3 = position × 8192 +
  32768 (`tools/research/glass_boneform.py`, `game/research/exp/i8-glassbone/`). Our glass had cell-form
  lanes copied from the nearest old vertex, so many vertices share a few cells and parameters; if the
  glass shader places vertices from channel 33, they would gather on a few points, which is what a fan
  of bands looks like.
- **Test E result:** interior back, bands still meeting at one point: not the glass's channel 33. (The M3
  with all glass hidden, test C, also still had its red fan.)
- **Test F (live):** both weighted trim slots hidden (model 1 geometry 1 and model 2 geometry 1,
  `game/research/exp/i8-notrim/`).
- **Test F result (00:56, `game/screenshots/20261210_005622_testF.webm`):** with both weighted trim slots
  hidden, the fan was still there and clearer: grey bars and red paint strips about a metre long crossing
  the cabin, meeting over the roof. Not the trim slots; these triangles are not in the geometry offline.
- A skeleton scan with the car broken into (`game/research/bonescan/broken`) shows **no bone with a scale
  other than 1** in any real skeleton (the copies with odd scales are misaligned reads, not skeletons), so
  smashed windows are not hidden by collapsing their bones.
- **Test G (live):** channel 33 of every geometry rewritten in bone form (own bone, own position), nothing
  else (`tools/research/glass_boneform.py ... all`, `game/research/exp/i8-allbone/`). If the bars go, the
  cell-form lanes our new vertices copy from old ones are what misplaces them.
- **Test G result:** "still there, slightly better": channel 33 is not the main cause.
- **Test H (live):** the i8 rebuilt with `bin/openrage-cli.before-meshlet-cut` (openrage without patch 0002,
  which cuts meshlets where the bone changes), everything else the same, windows refitted
  (`game/research/exp/i8-nocut/`). The shards and bars were first reported with the 23:15 build, the
  first with 0002. `game/custom/i8/out/bogan/` now holds this build too; the build with the cut is made again by `import_car.py build` with the current `bin/openrage-cli`.
- **Test H result (01:03, `game/screenshots/20261210_010327_testH.webm`, frames in `game/screenshots/testH/`):**
  in daylight the i8 looks right from outside (body, lamps, roof); still: thin bars over the roof; grey
  boxes at the front and rear (the Bogan's plate mounts); Jason's head through the roof (the i8's roof is
  0.458 m high, the Bogan's 0.590 m, and the seat bones are the Bogan's); and **opening the driver's door
  smears the door into long flat slabs reaching back along the car**, so some of the door's vertices
  follow the door and others do not, although by channel 20 every triangle is on one bone.
- **Test I (live, `game/research/exp/i8-combo/`):** test H's build (no meshlet cut) + channel 33 in bone
  form for every geometry (test G) + seat bones lowered 0.13 m (`tools/import/move_bones.py`: local z of
  `seat_dside_f`, `seat_pside_f`, `seat_dside_r`, `seat_pside_r`; no geometry is on them).
- **Test I result:** door still smeared; the user reports **the boot opens and closes correctly**, the
  bonnet does not. The i8 source has no bonnet bone (its bonnet is on `bodyshell`/`chassis`;
  `tools/research/source_bones.py game/custom/i8/i8_hi.glb`), so it cannot open without cutting it out of
  the body by shape. `gta5_car_groups.py` now maps a source `bonnet` bone to the donor's `bonnet`, as it
  does the boot, for cars that have one.
- The M3 build of 00:22 (with the meshlet cut, so meshlet words name each meshlet's bone) opened its front
  door cleanly; tests H and I (no cut, every word 0xFFFF) smear the door. **Test J (live,
  `game/research/exp/i8-cut-combo/`):** the i8 built with the current openrage (cut), windows refitted,
  channel 33 in bone form, seat bones lowered 0.13 m.
- **Test J result (01:10, `game/screenshots/20261210_011019_testJ.webm`):** worse: clean until the door
  opens or the glass breaks, then black shards spread over the bonnet and long slabs stand off the car.
  So with the meshlet cut (J) the broken glass goes wrong; without it (H, I) the door smears. Too many
  variables changed per test since the last good state.
- **Back to the known-good build (live):** the original i8-on-Tulip archive of 2026-12-08
  (`game/ampr/i8_patched/vehicles_cars_muscle.rpf`, sha256 d21ab30b..., the one seen looking right in game)
  is back on the console as the muscle archive, to check its doors, glass and cabin; then the changes made
  since are added back one at a time. The sedan archive still holds test J.
- **Original i8 on the Tulip (01:12, `game/screenshots/20261210_011226_i8orig.webm`, frames in
  `game/screenshots/i8orig/`):** the best so far: body, cabin, boot and door opening clean. One fault: after
  getting out, a tall sheet with the cracked-glass texture rose from the rear window into the sky. With
  the M3, hiding the glass removed most sheets, and the bad frames start after a door opens or a window
  breaks. So the remaining fault is the breakable-glass system acting on our new window glass. (That
  build also writes 0xFFFF for every meshlet word.)
- **Fixed glass (live):** `tools/import/glass_to_body.py` binds every vehicle_vehglass vertex to `bodyshell`
  in place (model 0 geometry 10, 717 vertices; nothing else changed), on the original i8 Tulip archive:
  `game/custom/i8/out/tulip-fixedglass/vehicles_cars_muscle.rpf`. The windows then neither break nor roll
  down. Uploaded and checked.
- **01:15 recording (`game/screenshots/20261210_011559_fixedglass.webm`):** two cars. The Tulip (fixed-glass
  i8): Jason opened the **bonnet**, which works (the i8's bonnet lifts on the Tulip's bonnet bone, the
  Tulip's engine below); no glass sheets were seen. "Jason's Bogan" (still test J): door smears.
- The Bogan's backport was removed (`import_car.py restore --donor bogan`) so only the Tulip carries the
  i8; the game needs a restart for that.

### Webapp update and a correction (2026-12-10)

- **Correction:** patch 0002 (cut meshlets by bone) does not apply to our openrage tree, and
  `build-openrage.sh` skips a patch that does not apply without a word. No build in use cut meshlets:
  `i8_nocut` and `i8_cut` have the same meshlets in every geometry. What `bin/openrage-cli.before-meshlet-cut`
  (tests H, I) and `bin/openrage-cli` (test J, the original i8) differ in is the meshlet words of the two
  weighted trim slots: the older binary wrote each meshlet's bone (174 of 183, 217 of 226), the current one
  0xFFFF everywhere. The "cut / no cut" reading of tests H–J above is wrong; read it as "words set / 0xFFFF".
  0002 moved to `tools/patches/openrage/parked/`.
- **Webapp and pipeline:** `import_car.py build` now ends with `finish_car.py` (fixed glass via
  `glass_to_body.py`; seat bones lowered by the roof difference via `move_bones.py`), with
  `--breakable-glass` and `--keep-seats` to turn them off; the web page has both as boxes, and a
  Recordings panel (`tools/console/pull_recording.py`: list the console's latest recordings, copy one to
  `~/Videos/GTA6 mods`). Tested: a full i8-on-Tulip build (1.5 min; 717 glass vertices to `bodyshell`,
  roof 0.957 vs 0.989 m, seats down 3.2 cm), and the web server's recordings list.

## i8 from a detailed model: source and part map (2026-12-10)

- Source: "BMW i8 XS 2015" by vecarz (Sketchfab, CC BY: credit "vecarz"), unpacked to
  `game/custom/i8glb/src/` (one .glb, 15 PNGs). Opened headless with `--disable-autoexec`.
- 783 meshes, 218k triangles (190k LOD A + 27k wheels). It is split **by material, not by part**:
  body paint is one mesh (22.9k tris), trim "Coloured" one (38.9k), interior one (63.6k), engine bay one
  (41.4k), lamps one (8.4k), glass "Window" (2k) plus `red_glass` (taillight lenses), `WindowInside`
  (inner copies of the glass). Units are 1/100 m, front is −Y. Wheels are separate (4 hub empties):
  wheelbase 2.800 m, half track 0.823, hub z 0.348 above ground. Fit to the Tulip: turn 180°, ×100,
  scale 2.946/2.800 = **1.0521**, hubs to z −0.0525.
- Inside each material mesh the panels are **separate loose pieces** (1,729 in the interior alone), so
  parts are cut by piece, never through a piece. Rules (scratch script, to become an import tool):
  door = a piece wholly inside that side's door box (|x| 0.58–1.0, y −0.78..0.99, z 0.3–1.3, and
  |x| ≥ 0.66 or longer than 0.8 m; seat belts excluded); mirror = past the body side at the A-pillar;
  bonnet = wide paint/trim pieces on top of the nose (y ≥ 0.95); boot = pieces in the rear hatch box
  that lie within 8 cm of the hatch's top surface (ray cast down; this drops the luggage tub under the
  glass hatch); engine bay = the `Engine` mesh (front bay with tanks, battery, wiring).
- Result (triangles): door 11.0k + 10.8k, mirrors 2.0k + 2.0k, bonnet 6.5k, boot 8.9k, engine 41.4k,
  body 107.9k, wheels 27.4k (dropped). Renders: `game/custom/i8glb/render/` (`src_*` source,
  `parts_*` parts coloured, `only_*` one part alone).
- Part map: `tools/import/profiles/tulip.json` `part_map`.
- Hinges do not match: the Tulip's front-door hinge is at y 0.631, the i8 door's front edge at y ≈1.0;
  the Tulip's boot hinge at y −1.868, the i8 hatch's front edge at y ≈−1.09. Opened about the Tulip's
  bones, the door's front 0.37 m swings into the wing and the hatch's front 0.78 m into the cabin. The
  bonnet's hinge (y 0.686, behind its rear edge at 1.04) is fine.
- **Built and installed (2026-12-10, 02:10):** `import_car.py build <glb> --map tools/import/models/bmw_i8_vecarz.json
  --name i8glb --keep-hinges` -> `game/custom/i8glb/out/tulip/` (fits in place; door glass on the door bones,
  hatch glass on `boot_mesh`, other glass on `bodyshell`; seats 4.2 cm down). Uploaded live; the car row on the
  console matches. Offline check (`tools/research/open_parts_check.py`): every triangle on one bone; 47 triangles
  in 2.1 (underside/engine) and 11 in 2.3 with an edge over 0.8 m (up to 1.86 m), wide, not thin: probably the
  model's own floor panels, not yet looked at. Not seen in game yet.
- **Hinge move parked:** `tools/import/move_hinges.py` moves the door and boot bones to the i8's hinge lines
  (children and inverse bind kept), but the fragment's physics children store their transform relative to their
  group's bone, so openrage then refuses the fragment ("a composite's matrix is not the bind world of its child's
  bone times the child's own transform"). Next: shift those children's translations (fragment root +0x28, 0x50
  each, t at +0x10) and the bone bounds at root +0x38 back by the move. That build is kept as
  `game/custom/i8glb/out/tulip-hingemoved-broken/` (do not install). Until then the doors and hatch turn about
  the Tulip's hinges: expect the door's front to swing into the wing and the hatch's front into the cabin.
- **That build crashed the game at start (user, 2026-12-10).** The fixed-glass i8
  (`game/custom/i8/out/tulip-fixedglass/`) is back on the console (car row checked). Differences from the
  fixed-glass build worth testing one at a time: slot 2.4 filled (`int_c`, empty in every earlier build); glass
  on non-window bones in the glass slot (door bones, `boot_mesh`); budgets moved from 2.1 to 2.3/0.5; trim on
  `mirror_l/r` in model 0; much denser meshes per piece (no glTF-level merging). Not yet known which.
- **Crash, second boot:** the game also crashed with the fixed-glass i8 back in place. The console's Tulip
  archive was compared in full with `game/custom/i8/out/tulip-fixedglass/` (825 MB, every byte equal), and
  `ampr_emu.index` matches the local copy. So the second crash is not the car file; the first may not have
  been either. Suggested: full PS5 restart, then ShadowMount+, then the game.
- **Hinge move fixed offline:** `move_hinges.py` now also moves back the fragment children of groups on the
  hinge bone (root +0x20 groups, 0x70 each, bone at +0x10, children +0x1A..+0x1E; root +0x28 children,
  0x50 each, translation at +0x10) and the bounds listed by bone (root +0x38; 0x40 each, translation +0x10,
  bone hash +0x38). The stock door bounds' offsets run 0..−1 m behind the hinge, so they are bone-relative.
  openrage converts the fragment again. Bonnet hinge moved too (to the bonnet's rear edge, y 1.042, z 0.518).
- Wide long triangles (underbody panel at z −0.28, floor and sills) are now halved at the longest edge until
  no edge is over 0.8 m (120 + 19 added); 2% of each budget is kept for that. A Python error in Blender now
  fails the build (`--python-exit-code 1`; an empty part had silently emptied most slots).
- **Build `game/custom/i8glb/out/tulip/` passes the offline check** (every triangle on one bone, no edge over
  0.8 m), with doors, bonnet and boot hinged at the i8's own hinge lines: `render/open_*.png`,
  `render/closed_*.png`. Not on the console. The crashing build is kept as `out/tulip-crash1/`.
- **Third crash, after a full PS5 restart (fixed-glass i8 installed):** klog backlog: SIGBUS (signo 0xa) at 56 s,
  frame 2734, still loading (no peds or vehicles; version `930.048.020-vb_sub_story`). Coredump written to
  `devlog/system/sce_coredumps.0/PPSA38500_1796873085/`. Next test: the Tulip archive renamed on the console to
  `vehicles_cars_muscle.rpf.off` (pickup backport, index and emulator unchanged).
- **Cause of the crashes found (full klog of the next start):** the emulator failed to open
  `/app0/data/levels/americas/vehicles/vehicles_cars_sedan.rpf` (`indexed-path-missing`), and the game died
  right after (SIGBUS, general protection fault, rip `0x87fb390`, 56 s, frame 2733). The Bogan's backport had been
  deleted by `import_car.py restore`, but its entry stayed in `ampr_emu.index`; the game reads the car archives
  at about 56 s. Every /app0 file the index lists must exist. Same crash with the Tulip archive renamed to `.off`.
  The i8 builds were not the cause. Fixed: the sedan entry removed (`add_ampr_index_entry.py` takes
  `-/app0/<path>` now; the old index is `game/ampr_emu.index.with-sedan`), and `restore` drops the entry before
  it deletes the file.
- **New i8 (hinges moved) in game (2026-12-10 09:27, `~/Videos/GTA6 mods/20261210_092719_00183575.webm`):**
  doors swing from the front, bonnet works; but opening a door or the hatch throws dark (black and
  interior-coloured) slabs fanned like pages between shut and open, which stay. Test with the glass slot (0.10)
  hidden (`game/research/exp/i8glb-noglass/`): slabs still there, so not the glass. Offline every door-trim
  vertex (0.1) is on its door bone with lane-0 weight only; door cells only (front/rear door cells, as the
  door paint in 0.0, which opens cleanly); meshlet words 0xFFFF as in the old clean i8. Next test on the console:
  the same build with `--keep-hinges` (`out/tulip-keephinges/`; the hinge build stays `out/tulip/`).
- An FTP readback right after STOR can return the old bytes; wait a few seconds before checking.

## Handling, the vanishing car, and the mid model (2026-12-15)

- **Handling names cracked:** `data/vehiclehandling` field names are joaat *without* lower-casing
  (`fMass` = `0x23762435`); car names are the usual lower-case joaat. Trying GTA V's handling names and
  camel-case word pairs named 74 of 1,325 fields: mass, drag, `fGearRatios` (reverse first),
  `fGearboxMaxSpeed` (m/s), `fDriveBiasFront`, `fTorqueCurve` (rpm, 0..1 points), `fEngineInertia`, brakes,
  steering, traction, suspension per axle, fuel, damage multipliers. Unnamed but plain from their values:
  `17C18A65` (max rpm, likely; Tulip 5,650) and `81B322E1` (torque, likely; Tulip 563, Bogan 240).
  `tools/import/handling.py <car>` prints a car's handling; the web page has a Handling panel (the donor's,
  which an imported car drives with, or any car by model name). The XML has two invalid tag names
  (`Fn5:`, `5jj@`) that the reader repairs.
- **Why the car "despawns":** the build on the console (`i8/out/tulip-fixedglass`, made from the 2026-12-08
  archive) had `tulip_mid` blanked by `blank_parts` (row compared with the stock archive: changed), so the car
  was invisible from 15 m on. Later builds kept `tulip_mid` stock, which shows the stock Tulip from 15 m instead.
- **The mid model has two levels:** `tulip_mid` level 0 is drawn to 30 m (same 12/4/11 slot layout and shaders
  as `tulip_hi`, about 60% of the size), and level 1 (11/4/10 geometries, 27k vertices) from 30 m on.
  openrage exports and imports level 0 only. `tulip` (the low fragment, 1 MB) is not exported at all.
- **Fix, first half:** `import_car.py build` now writes the car into the mid model's level 0 too: a second
  Blender cut with the hi budgets scaled per slot by mid/hi stock size (×0.95), the same transplant rules, and
  fixed glass on it (`finish_car.py` runs on both fragments). Profiles carry `"mid": {"fragment": ...}`;
  `--no-mid` turns it off. The i8 rebuilt this way fits in place (3.5 min); render of the mid model looks
  right. Installed on the console 2026-12-15 (previous build kept as `i8/out/tulip-before-mid`).
  Expected in game: the i8 to 30 m, then the stock Tulip's level 1. Not yet seen in game.
- **Second half, open:** level 1 of the mid model (past 30 m). openrage pairs glTF meshes by
  `<drawable>_lod<N>_model<M>` names on import, so exporting level 1 and adding `lod1` meshes may be enough;
  not tried.
- **Banding:** offline, the build on the console had 13 meshlets with triangles over 1 m (underside and
  interior trim slots; the newer pipeline drops thin ones). No triangle fan meets at one point in any build's
  geometry, so the cabin bands are still made in game (tests D–I). Stock and built meshlets agree on every
  rule checked: record counts, local indices, list entries in range, no 16-bit wrap, at most 128 vertices and
  triangles (`game/research/` census, 2026-12-15).

## Public state of GTA VI vehicle modding (checked 2026-12-16)

Still nobody imports a new vehicle model on PS5 (or anywhere). New or changed since 2026-12-07:

- **vice-mod-menu-ps5** (github.com/Kuroosh/vice-mod-menu-ps5): an ELF payload menu for PPSA38500
  01.002.001, tested on firmware 12.20 and 13.60 (ours). It spawns 254 stock vehicles; GOT hooks, a code
  cave and a GPU overlay draw the menu. A spawner for our version, so a Tulip (our car) can be spawned on
  demand. GrandTheftMenu builds on it.
- **Save Garage** (savegarage.dev, NotHGM/save-garage, 1.63.1, 2026-12-11): a PS5 save editor that writes
  stock cars and mod-shop parts into the garage. Stock models only.
- **Blender-Tools-VI** (github.com/Nazzgy/Blender-Tools-VI, 0.9.0): read-only Blender importer for car
  fragments with LOD previews, aimed at the PC release. "Prepare Stock Copy" repackages a car's three
  fragments under a new identity and checks a temporary class registry in memory: the first public work
  toward a car under a new name, though nothing is installed or spawned.
- **vicerpf**: still Xbox 1.0.2.1 only, models export only; rebuilt archives load only with its loader,
  which turns the signature check off.
- **scripthook-vi** is listed on the awesome list as deleted in 2026-12. Keep our local copy
  (`game/shvi_ci`).

### Vice Mod Menu next to VI-Patch: no room (2026-12-16)

- Built Kuroosh's vice-mod-menu-ps5 (`third_party/`, commit ae6d9e1, in the usual payload container with
  `make -o include/natives.hpp`; its `natives/natives.json` is not in the repo). Its in-game stub is 6,112
  bytes, written at eboot +0x08F6A800, in the padding after the text segment (0x08F692DC..0x08F6C000, the
  only gap: the text has no other run of 4 KB of 0x00 or 0xCC).
- With VI-Patch running it refused ("Code-Cave belegt") and wrote nothing. `payload/cavescan` (read-only)
  shows VI-Patch's code spread over that padding: used 0x08F69380..580, 0x08F6A270..3A0, 0x08F6A400..600,
  0x08F6B880..9A0, 0x08F6BE00..EF0, 0x08F6BFA0..C000. Largest free gap: 0x08F6A600..0x08F6B880, 4,736 bytes.
  So the menu and this VI-Patch cannot run together. The menu applies VI-Patch's 60 FPS, close-game and
  weather fixes itself, so start the game without VI-Patch to use it.

## Adding a car: signature test on a loose-served archive (2026-12-16)

- The i8 shows when the Tulip is spawned with Vice Mod Menu (the user, 2026-12-16).
- A new car (next to the Tulip) needs new rows in the vehicle archive's table. openrage says the game checks a
  signature over each table when it mounts an archive, but that is not tested on PS5 for a nested archive the
  game reads as a loose file through ampr_emu.
- Test archive: `game/research/exp/sigtest/vehicles_cars_muscle.rpf` = the current i8 build with one blanked
  mod part renamed (`rpf9 rename --entry 0xea763b8a2a2d253c` (`tulip_spoiler_mu_01_hi`) `--name vimod_probe_hi`):
  same size, only the table (0x10600, 160,832 bytes) differs, so its signature is stale. `rpf9 add` refused
  this archive ("no chunk-record column"). Uploaded and checked over the table range.
- To read after a full game restart: the game starts and the Tulip shows the i8 -> stale tables are accepted on
  this route, and new rows (a new car) are possible. A crash or hang at about 56 s (when the car archives load)
  -> the signature is checked. Undo: `import_car.py install i8`.
- **Result (2026-12-16): the game crashed at start** with the stale-table archive. So the table signature is
  checked on this route too: no new rows, no new car, without turning the check off. The i8 build
  (`i8/out/tulip`) is back on the console. Next: a payload sent before the game starts (as `paint-watch`
  waits for `eboot.bin`) that patches the check out before the car archives mount at about 56 s; the check has
  to be found in the eboot first. Meanwhile a rarely seen car (`tulip2`, same archive) can be the donor.

## The i8 on the Tulip 2, the Tulip stock again (2026-12-16)

- New donor profile `tools/import/profiles/tulip2.json`: `tulip2_hi` (`hash_56828ec300a50e3e`), a two-door
  Tulip in the same archive. Slots mapped from the stock model by shader and bones: paint 1.0, door paint 0.0,
  door trim 0.1, lamps 0.2, seats and steering wheel 0.4, front lenses 0.8, rear lenses 0.9, glass 0.10, trim
  1.1 and 2.1, interior 2.2. Axles from the wheel bones (front 1.389, rear −1.357, z −0.169; wheelbase 2.746).
  Its mid model (`hash_6036e302a09fa734`) lacks slots 2.9 and 2.10; `write_mid` now leaves out an `empty=` slot
  the mid model does not have.
- Tulip 2 lamp lenses are `taillight_glass_l`, not `taillight_l_glass`: `gta5_car_groups.py` tries both.
- Bug fixed: `finish()` kept the donor's raw export per archive, so the Tulip 2 build compared the i8's roof
  with the Tulip's (seats 22 cm down instead of 10). Now one folder per fragment (`raw_<fragment>`).
- Build `game/custom/i8/out/tulip2/`: every Tulip row stock (only `tulip2_hi`, `tulip2_mid` and 297 `tulip2_*`
  mod parts changed), table unchanged. Installed 2026-12-16. Spawn `tulip2` in Vice Mod Menu (Muscle) for the
  i8; the Tulip is stock.
- **In game (2026-12-16): the i8 on the Tulip 2 shows no banding at all** (user, spawned as `tulip2` with Vice
  Mod Menu). The i8 on the Tulip built the same day with the same pipeline (`i8/out/tulip/`, own mid model,
  slivers dropped) did show banding. So the bands depend on the donor's slots, not on the import pipeline's
  thinning: the same source car is clean in the Tulip 2's slots and banded in the Tulip's (and the Bogan's).
  Not yet known which slot or property of the Tulip does it; a slot-by-slot comparison of the two builds
  (shaders, channel layouts, the slot's look values) is the next step. Use the Tulip 2 as the donor meanwhile.

## VI-Patch: 60 FPS off (2026-12-17)

- Set `60 FPS=0` in `/data/vi-patch/vipatch.txt` on the console (40 FPS stays 0, so the game runs at its stock
  cap). VI-Patch reads the file again each time GTA VI starts; a game already running keeps the patch until
  it is restarted. Undo: set the line back to `60 FPS=1`. Vice Mod Menu turns on its own 60 FPS when it
  attaches, so this does not cover sessions that use the menu.

## The i8 on a sports car: the Coquette (2026-12-17)

- Downloaded `vehicles_cars_super.rpf` (92 MB) and `vehicles_cars_sport.rpf` (370 MB) in 8 MB pieces with the
  game paused (a download during play on 2026-12-16 broke the session). 13 of the menu's sports/super cars are in
  them. Measured from their `_hi` exports against the i8 (wheelbase 2.786 m, track 1.576, length 4.59):
  Coquette 2.753 / 1.525 / 4.55, two doors, the closest; then Coquette4, Carbonizzare. Profile
  `tools/import/profiles/coquette.json` (budgets 65% / 68% of each slot, the Tulip's ratios).
- The Coquette's mid model has one slot fewer in model 0 (lenses and glass sit elsewhere), so a profile's
  `mid` can now carry its own `transplant`; mid budgets match groups to slots through both put maps.
- Its main lamp slot (0.3) stores bones in one byte and its taillight bones are 295/297, which openrage
  refused ("an index passes the 255 a byte holds"; it then wrote neither model, only the mod parts). Profile
  `bone_alias` puts taillights on the brake-light bones; the taillights then light only when braking.
  `import_car.py` now shows openrage's reason when an import fails.
- Plate bones moved 12 cm back and 9 cm up to the i8's plate; roof 0.995 vs the Coquette's 0.922, seats kept.
  Installed 2026-12-17 as `data/levels/americas/vehicles/vehicles_cars_sport.rpf` (new index entry: needs a
  game restart). The Tulip 2 i8 (`vehicles_cars_muscle.rpf`) is still installed too.
- Later the same day: `60 FPS=1` again. The user's display is 120 Hz (120 Hz output had been turned off in the
  PS5 settings, now back on); `120 Hz=1` stays on, so VI-Patch shows each 60 FPS frame on 2 refreshes.
  VI-Patch has no 120 FPS option.
- **In game (2026-12-17 00:24, `game/screenshots/coquette/`): the i8 on the Coquette looks right when shut**
  (paint, glass, lamps, roundel shape, no bands, plate in place). Opening the boot raised fans of dark slabs;
  opening the bonnet lifted the front of the body although no i8 vertex is on a bonnet bone.
- **Cause: damage cells.** The build gave each new vertex the channel-33 lanes of the nearest stock vertex,
  so 842 paint vertices sat in the Coquette's `bonnet_mesh` and `boot` cells (and glass, trim, lamps). A body
  vertex in an opening part's cell is dragged along when that part opens. (Test A showed the other direction
  is harmless: a part's vertex in a body cell still follows its own bone.)
- Fix: `tools/import/fix_cells.py`, run by `finish_car.py` on level 0 of the hi and mid models: every vertex
  in a cell owned (in the stock donor) by an opening part it is not on (bonnet, boot, doors, windows,
  bumpers, wings) gets the stock bone form (0x8000 | own bone, position). i8 on the Coquette: 12,069
  vertices freed in the hi model, 7,826 in the mid. Installed live; not yet seen in game.
- Likely also behind the old "slabs fanned like pages" on open doors and hatches (2026-12-10).
- **Bone form was the wrong fix (00:34 screenshots):** a crashed Coquette's front tore into shards (bone-form
  vertices do not crumple with the cells around them), and a second car still showed bonnet and boot slabs. The
  upload finished at 00:32 and both cars may have been loaded before it, so the slabs are not proven either way.
- `fix_cells.py` now keeps every vertex in cell form: a vertex in a cell of an opening part it is not on
  (bonnet, boot, doors, windows; not bumpers or wings, which only break off) takes the lanes of the nearest
  stock vertex in a body cell. i8 on the Coquette: 3,881 vertices in the hi model (842 paint), 1,614 in the mid.
  Installed 00:42. To read it: no Coquette left in the world before spawning, then open bonnet and boot
  before any crash.
- **00:46 screenshot, body-cell build:** the driver's door opens cleanly (no slabs). The boot still raised black
  panels: the i8 add-on has its hatch paint on the body and only the hatch's black trim on `boot`, so the trim
  alone swung up about the Coquette's boot hinge (a lid hinge, not the i8's roof-line hatch hinge). Profile
  alias `boot -> bodyshell`: the hatch stays shut as one piece. Installed 00:49.

### Online check: other projects and opening parts (2026-12-17)

- Nobody public writes GTA VI vehicle fragments into the running game; no source mentions the damage channel
  (33) or cells. Useful pointers: GTA6-Asset-Info's model notes (a separate `drawskinnedrigidmeshlets`
  technique exists; vehicles have CPU-written per-part GPU buffers), 6to5m `src/model/decode.rs` (16-bit bone
  palettes; its exported doors stay shut), rpf9-explorer (fragment child drawables). GTA V counterpart of
  channel 33: the `vehicle_damage_locals` shaders read a per-vertex damage mask (IgnoreDamageLimits mod).
- Checked against our build: blend indices are skeleton indices (measured on 12 cars, 2026-12-09); only 6
  vertices of the i8-on-Coquette have a bone-form channel 33 naming another bone (shock and indicator slots);
  every meshlet word is 0xFFFF where stock names the bone. Still open: whether the rigid-meshlet path needs the
  per-meshlet bone words for opening parts.

## The detailed i8 (vecarz) on the Coquette (2026-12-17)

- `model_car_groups.py` now maps its Tulip bone names onto the donor's (profile `model_bone_alias`, case,
  a missing `_mesh` child, lens-bone spelling): on the Coquette `boot_mesh -> boot`, `Interior -> interior`,
  taillights -> brake lights. `build_model` passes the donor glTF and alias; the mid model takes the profile's
  `mid.model_transplant`.
- Coquette profile: `model_budgets` (65% / 68% of each slot), `model_transplant` (int_c in 2.3), hinge bones.
  Build `game/custom/i8glb/out/coquette/`: fits in place; doors, bonnet and hatch hinges moved to the i8's
  (doors y 0.946, hatch y -0.980 z 0.874, bonnet y 0.984 z 0.585); damage cells fixed (2,933 + 1,712
  vertices); `open_parts_check.py`: every triangle on one bone, no slivers. Installed 01:01; not yet seen.

## The BMW roundel: the donor's badge texture (2026-12-17)

- Car textures are not in the car archives. Materials name each texture by a 64-bit key
  (`hash64(lower-case name)`), streamed from texture packs: vehicles use `data/ttdb/vehicles/ttdb_vehicles.ttpf`
  (554 MB, 776 textures; read with `openrage-cli ttpf info/export/replace`) and two "loose" packs of 6.5 and
  6.9 GB. Fetched in 8 MB pieces with the game paused (40 s).
- The Coquette's badges (slot 1.3, front and rear on the centre line; 2.4 on the steering wheel) read
  `texture_slot_0` = `hash_FCBEC225D863C67D`, index 759 of `ttdb_vehicles.ttpf`: a 512x256 BC1 emblem sheet
  (two crossed-flag emblems, the COQUETTE script), opaque. TEXCOORD_0 addresses it directly (glTF frame).
- vecarz badges: material `BadgeB`, one mesh of 494 triangles (roundels front, rear and steering wheel, i/8,
  eDrive, wheel caps). **The image embedded in the .glb is upside down compared with the loose PNGs that came
  with it**; UVs match the embedded one (roundel = disc at (0.25, 0.75)).
- Pipeline: map role `badge`; `model_car_groups.py` keeps badge triangles with their UVs (roundels only,
  no wheel caps; front on `bonnet_mesh`, steering wheel on `steeringwheel`); `transplant_groups.py ownuv=1.3:
  0.5,1,0,0` puts them in the left half; `tools/import/badge_texture.py` makes the 512x256 image from the
  embedded atlas; `ttpf replace '#759'` writes a pack of the same size (554,217,472 bytes, so the ampr index
  entry stays). Both uploaded 01:21: the car archive and the pack as a backport at
  `data/ttdb/vehicles/ttdb_vehicles.ttpf`. Untested: whether the game takes a changed texture pack.
  Undo: delete that backport file.
- **In game 01:27 (`game/screenshots/coquette/20261217_0127*`):** the BMW roundel shows (front, steering
  wheel): the game takes a changed `ttdb_vehicles.ttpf` (same size) served as a backport, with no crash and no
  other car affected that was seen. Doors and bonnet open as whole panels. The remaining fault, which the user
  calls the banding: the rear hatch, opened, raises fans of black sheets above the roof.
- Profile `model_bone_alias` now also `boot -> bodyshell`, `boot_mesh -> bodyshell`: the hatch stays shut,
  as on the add-on build. Installed 01:30. Why the hatch fans while the doors and bonnet do not is still open:
  the hatch is long (1.2 m) and mostly black glass, and the Coquette's lid opens far, but a rigid part would
  not fan; partial weights, the damage cells of the boot, and the boot's physics child are the suspects.

## Damage cells are an exact lattice; the hatch spikes (2026-12-17, evening)

**The cells are a trilinear lattice, recoverable from stock data.** `python tools/research/cell_fit.py
game/research/raw/coquette` fits each cell's 8 corners by least squares from its vertices (position from
channel 0, (u, v, w) = channel 33 lanes 1..3 / 65535). On the Coquette almost every cell fits to 0.01 mm
(a few bonnet cells to 1–13 mm), so lanes 1..3 are exact trilinear coordinates. Corners are shared by
neighbouring cells: the body is one deformed 4×6×3-node lattice (cells 0–29, x in thirds, y in fifths,
z in halves), the boot a 4×4×2 lattice shaped to the lid (136–144), the bonnet 4×4 (120–135), bumpers
57–62, wings 114–119. The door cells (151–156, doorcard included) have the same boxes as body cells 10, 11,
16, 17, 22, 23: a second copy of that part of the body lattice. The corners are not stored as float
triples anywhere in the fragment (searched), and root +0xA0 (`lattice`) is empty, so the lattice is either
in `vehicle_damage_info` or rebuilt by the game; it can't be edited in the fragment yet.

**Stock rule, without exception:** every vertex of a part that owns cells sits in that part's own cells
(`tools/research/cell_owners.py <built raw> <stock raw>`): Coquette bonnet 3,971/3,971, boot 6,265/6,265,
doors 5,397 and 5,309 of 5,397 and 5,309 (doorcard cells count as door cells). (An earlier count gave doors
44% in body cells; that was `doorcard_*` read as body.)

**Our build broke it on the bonnet and boot only** (`game/custom/i8hatch/`, the vecarz i8 with the hatch on
`boot`, profile `coquette_hatch`): doors 100% own cells; bonnet 1,505 own, 1,493 in bumper, wing and body
cells; boot 1,329 own, 920 in body cells 1–11. Their parameters are exact for the cell they're in
(`transplant_groups` already writes true coordinates), so the cell choice is the difference.

**What the game drew (screenshots 20261217_0127*, looked at again):** the opened bonnet is several flat
black sheets at different angles (fanned pages), not one panel; the opened hatch is tall black spikes with
their tips up over the rear. Doors open cleanly. So: part in its own cells → clean (doors), part partly in
other cells → torn when it opens (bonnet, hatch). Together with the add-on build (body vertices in bonnet
cells lifted with the bonnet), an opening part's cell carries that part's motion. Test A (Tulip door
vertices put in body cell 16, door opened normally, frames re-checked) shows it isn't the whole story for
doors; how the shader combines bone and cell is still **unknown**. The offline open check
(`open_parts_check.py`, bones only) shows the hatch opening as one rigid panel, so the tearing is made by
data the bone-only check ignores.

Ruled out for the hatch: partial weights (boot slot is `u16x1`), leftover donor geometry on boot or strut
bones (none), glass (the hatch has no glass in the glass slot; glass spans y −0.95..1.02 and sits in body
cells), colour channels (constant on our trim, varied in stock, no link to motion), meshlet words (all
0xFFFF, as on the clean doors). The +0x38 "bone bounds" are 256 collision primitives per bone (quaternion,
offset, bound pointer), not cells; moving them with a hinge (as `move_hinges.py` does) is right.

**Fix in the pipeline:** `fix_cells.py` second pass: every vertex on a part that owns cells in the stock
donor (bonnet, boot, doors with doorcard, bumpers, wings, windows) goes into the own cell nearest to it,
with its exact (u, v, w) by Newton inversion of the fitted lattice; a vertex more than 5 cm outside every
cell of its part (the i8's bonnet is longer than the Coquette's: 710 vertices, up to 22 cm out) takes the
stock bone form instead (own bone and position, rigid with the part). The first pass now also counts
doorcard cells as door cells, which freed 2,534 more body vertices from door cells. `--no-own` turns the
second pass off.

Also found: `finish_car.py` runs `fix_cells.py` before `glass_to_body.py`, so glass is judged while still on
its window bone and then moved to `bodyshell` with the window's cells. Harmless on this car (its glass
landed in body cells), but on a donor whose rear window shares the boot's cells (the Coquette's
`windscreen_r` is a child of `boot`) it would leave body glass in boot cells.

## Car Lab menu page (2026-12-17)

- Our own page in Vice Mod Menu: `tools/patches/vice-mod-menu/0001-Car-Lab-page-for-VI-VehicleMods.patch`
  (apply on commit ae6d9e1, build with `make -o include/natives.hpp` in the payload container). Built ELF:
  `payload/VehicleMods_Menu.elf`. First item of the root menu.
- Spawn Coquette / Tulip / tulip2 (warp in, old car deleted); per part (driver, passenger, rear L/R, bonnet,
  boot): open, open instantly, close, break off; open all, close all; repair, clean, put on ground, freeze;
  lights normal/off/on, full beam, indicators; clock hour and frozen night.
- Native handlers from scripthook-vi `natives_ps5.inc` (its PS5 table matches the menu's own, e.g.
  PLAYER_PED_ID 0x06C7C1D0); argument order as in the scripthook trainer. Works on the player's current
  or last vehicle. Each action writes a `CarLab:` line to klog. Not yet run in game.
- Mod-shop and paint natives (SET_VEHICLE_MOD, SET_VEHICLE_COLOURS) are not named in the native table yet.

## Clock payload (2026-12-17)

- `payload/clock` writes the hour and minute of the game clock (eboot +0x0DCEC6D0, ints [4] and [5]; [0..3]
  read 6 10 7 2019). `OUT=clock08 EXTRA=-DHOUR=8 sh payload/build.sh clock`. mdbg_copyin returns -1 on that
  page; kernel_proc_copyin works. In game: 21:28 -> 08:00, held 2 s later. Not yet checked whether the
  sky and light follow at once.

## Bonnet: no bone form on a cell-owning part (2026-12-17, night)

- In game (the user): with the own-cell build the hatch opens "kinda cleanly", the bonnet still does not.
- Stock coquette_hi gives the bone form to lamps, glass, wheels, driveshafts, exhausts and skin bones, and
  to **no** vertex of a part that owns cells (bonnet_mesh, boot, doors, bumpers, wings: 0). Its bone-form
  lanes are the model position ×8192 + 32768 (0.1 mm). Our build had 698 bonnet_mesh vertices and 12 boot
  vertices in bone form (those more than 5 cm past their part's lattice): the part with many is the one
  still broken.
- Fix (fix_cells.py): such vertices go into the nearest own cell with parameters clamped to 0..1;
  `--bone-form-outside` keeps the old rule. Rebuilt i8hatch: bonnet 2,998 / boot 2,249 / doors 100% own
  cells, no bone form on any of them; open_parts_check PASS. Installed. If ch0 gives the drawn position and
  the cell only the damage offset (test A), clamping costs nothing at rest; if not, the bonnet's front edge
  would be pulled in by up to 22 cm, which would show.

## Interior detail: budgets, vertex/triangle shares, hard edges (2026-12-17, night)

- The user: interiors look stretched and low poly. Cause: the cut thinned the i8 interior to 20–27% (int_a
  36,010 -> 7,135 triangles) to fit budgets of 65% / 68% of each Coquette slot.
- The limit is per geometry, not per row: int_b at twice the budget stopped `transplant_groups.py` with
  "0.2 int_b: 8502 verts / 8994 tris > 7732 / 7680" (slot 0.2's own counts). Spare room in the glass or lens
  slots cannot go to the interior. The Coquette's emptied slots are lamp cases (1.4) and a seat slot (0.6).
- Changes: interior budgets 97% of their slots (both Coquette profiles; the row still fits in place, mid
  too); `model_car_groups.py` gives vertices and triangles their own shares (one shared factor held back
  whichever count had room), drops loose pieces under 2 cm in interior and door-card groups
  (`VIMOD_MIN_PIECE`; 294 interior triangles), and splits interior normals at 60° instead of 35°
  (`VIMOD_SHARP_INTERIOR`; 31k -> 25k corner vertices for int_a).
- Result: int_a 7,135 -> 16,122 triangles, int_b 3,540 -> 7,153, int_c 665 -> 1,475; door cards 3,176 ->
  4,071, lamps 1,402 -> 1,710. 155 rows fit in place; open_parts_check PASS; no bone form on opening
  parts. Renders (old left, new right): scratchpad `int_compare.png`. Installed.

## Donor survey: supercars (2026-12-17)

- `vehicles_cars_super.rpf` (nested 0x8da1975e6486591f in levels_concat.rpf at 196,638,881,904, 92,142,992
  bytes, sha256 5a5e6eee...) downloaded at the main menu in 8 MB pieces to `game/donors/super/`. 456
  fragments, but only two cars: **furia** (`furia_hi` 0xeb5015bffbc30a47) and **tempesta** (`tempesta_hi`
  0x0814dd16a74f787f); the rest are their parts. The menu's other supercars (Cheetah2, Zorrusso, Emerus,
  Thrax, ...) live in other archives. Raw exports: `game/research/raw/furia`, `.../tempesta`.
- Against the Coquette (i8: 4.59 m, wheelbase 2.79 m, 2 doors):

  | car | length | wheelbase | all hi verts | interior verts | largest interior slots |
  |---|---|---|---|---|---|
  | coquette | 4.55 | 2.75 | 150,690 | 34,549 | 2.2 15,414; 0.2 7,732 |
  | furia | 4.46 | 2.65 | 130,363 | 30,566 | 2.4 21,219; 0.5 9,191 |
  | tempesta | 4.38 | 2.58 | 121,434 | 21,600 | 2.4 9,894; 2.5 5,259 |

- Furia's interior slots hold ~30k vertices against the Coquette's ~23k (+30%), but its whole model is 13%
  smaller (less room for the body), and its wheelbase would scale the i8 down by 5%. Tempesta is smaller in
  every way. The Coquette stays the better donor; the lasting fix is letting a row grow.

## A model grows past its donor: packing the physical section (2026-12-17, night)

- The archive patch keeps every table byte-identical, so a row's sections must keep the sizes it states
  (`raw_sections` in `rpf9_import.rs`). openrage moved a grown buffer to the physical section's end, which
  grew the section and the row was "not taken back".
- Measured (`phys_layout`): in stock coquette_hi the 72 buffers (physical pointer at +0x18, length in words
  at +0x08) cover the whole 9,224,832-byte physical section but 172 bytes; our build left 4.07 MB (44%)
  unheld, from emptied and shrunk slots (mid: 2.45 MB of 7.63). Words in the virtual section that look like
  physical pointers but aim past the section's end are data (173 of them).
- openrage patch (tools/patches/openrage/0004): `place` tries the best-fitting hole first; after all
  writes, `pack_physical` merges the buffers into blocks, moves them down in order (start alignment kept up
  to 256 bytes) with every pointer that aims into a block, and cuts the section back to the row's size.
  `transplant_groups.py` no longer stops a slot at the donor's counts (65,536 vertices is the cap).
- Coquette research profile: int_a/int_b/int_c at the source's full detail (35,768 / 13,281 / 2,327
  triangles), door cards 21,050, trim_b 16,042. Packed: hi 7,565,088 of 9,224,832 bytes, mid 6,454,224
  of 7,629,408. 155 rows fit; the export reads back; open_parts_check PASS; no bone form on opening
  parts. Installed; not yet seen in game.

- **In game (recordings 20261217_103632 and _103754, own-cell build with no bone form on the bonnet and
  97% interior budgets):** the bonnet and the hatch both open as single panels, the doors too. The
  own-cell rule is confirmed. Frames in `game/screenshots/yt/frames/`.

## First-person payload (2026-12-17)

- `payload/firstperson`: VI-Patch's first-person camera (group g2) on its own, with Vice Mod Menu's bytes:
  156 bytes of code at eboot +0x08F692E0 (free padding; must read zero) and a 19-byte jump at
  +0x04BBE045 (checked against stock). Sent to the running game: write rc=0. In game: R3 + D-pad Right.
  Also a button in the import UI's Payloads card.

## In game: the packed, grown model loads (2026-12-17, 11:05–11:09)

- Screenshots `game/screenshots/coquette/20261217_110558_*.png` and `_110908_*.png` (converted from .jxr with
  `tools/console/ps5_hdr_shot.py`), build with full-detail interior and packed physical sections:
  - **The game loads a model whose slots grew past the donor's, packed into the same section size.** The
    first-person view shows the full i8 dash, vents, screen, wheel buttons, shifter and seats.
  - Faults seen: two long thin dark lines from roof to floor near the passenger door (stretched triangles);
    the whole interior is one cream colour; the door card is near black.
  - The bonnet opens as one panel. The menu on screen is the stock Vice Mod Menu (discord footer), not ours:
    the import UI server was started before the menu ELF was renamed to `payload/VehicleMods_Menu.elf`.

## Interior lines: not in the model (2026-12-17, midday)

- The two/three thin dark lines in first person (`20261217_110908`, roof to seat, in front of the passenger
  door; lighter over the dark door card, darker over the seat) are **not in any geometry we write**:
  - groups (`game/custom/i8hatch/groups`): longest interior edge 0.60 m; every thin strip is small and
    mirrored left/right (source trim). No connected piece is long and thin and upright.
  - built raw, decoded twice (openrage glTF and `vehfmt`, which reads meshlets and quantised positions
    itself): same triangles as the groups, longest edge 0.79 m (trim_a); mid model the same (its level 1 is
    stock). Meshlet sizes (≤128/128), quantised lanes, cell numbers and bones (all interior on `interior`,
    no weights) match stock's ranges.
  - a Blender render of the build from the driver's head (`open_parts_check --closed` OBJ) matches the game
    view and has no lines.
  So neither the source, the thinning nor the packing makes them; they come from something drawn at run
  time that our readers do not model. The source's `SeatBelt` object (858 triangles, in the interior) is
  not near there. **Open.** Next: one console test that blanks one interior slot at a time.
- New offline check `tools/research/tri_check.py <raw> <groups> <profile>`: every built triangle of each
  `put` slot must be one of its group's (corners within 2 mm, matched per triangle), none missing, no edge
  over 0.8 m; slivers (over 0.3 m long, under 2 mm wide) are reported next to the group's own count. The
  current build passes (13 slots). `import_car.py build` (model route) now runs `open_parts_check` and
  `tri_check` at the end and writes `out/<profile>/checks.txt`; `install` refuses a build whose verdict is
  not PASS.

## Interior colours: channel 24 lane 3 is a material index (2026-12-17)

- Stock slots share shader instances by position: 0.0.2 (door cards, seats) and 0.2.2 (dash, wheel,
  floor) both use instance 2 (`4AA38282`). Its textures in `ttdb_vehicles.ttpf` (#402, #550, #218, #644,
  exported to `game/research/textures/`) are wear and dirt masks, not colour palettes; the rest are in the
  loose packs.
- **Channel 24 lane 3 (glTF COLOR_0.w × 255) picks the material per vertex.** Stock interior values are
  two clusters, 40–57 and 173–206, and each part has its own: seat backs 46/47 (backs 185), seat bases
  186, door cards 173/182/193/195/204, dash 40/180/193, headliner 184, floor 205, steering wheel 42/57/
  190–192, shifter 179/187. Paint uses 0–3 and 61/62; lamps 11/23/203. Lanes 0–2 are 0 on interior
  slots; ch25 lane 0 varies 0–40 (wear or AO, kept).
- Ours: transplant gave each slot the donor slot's most common value, so int_a is all 191, int_b all
  185 (both drawn cream) and the door card (from 2.1's style) (135,88,0,**6**) (drawn near black).
- The source does not split the two tones: its main surfaces are one tinted `InteriorTillingColourZoneA`
  (grey factor 0.19); `InteriorB` is the buttons atlas.
- `transplant_groups.py matid=<m>.<p>:swatch:<axis>:<ids>` or `matid=<m>.<p>:@rules.json` (boxes, normal
  z) sets the index per vertex. Swatch test build (profile `coquette_swatch`, car `i8swatch`): int_a in
  20 strips along x, left to right: 6, 40, 42, 43, 44, 45, 46, 47, 49, 50, 52, 55, 57, 173, 180, 184, 186,
  193, 204, 205 (7.7 cm each). Uploaded 11:3x; one first-person shot reads 20 materials.

## Headlight glow points moved (2026-12-17)

- The sport archive's registry is `hash_9191815442ab1459` (not `286d…`, which is the muscle archive's).
  Coquette entry (lods `coquette_hi` 7076984105906973537, `_mid`, `coquette`): 788 `coronaPositions`
  (model space) and a 19-key `coronaLUT`: value = count << 16 | first, bit 50 set on strips (taillights
  200 points each, DRLs 120, rear indicators 59). Keys are lamp bone hashes.
- `tools/import/coronas.py`: per end and side, maps the stock lamp geometry's box onto the new lamps' box
  and snaps each point to the nearest new lamp vertex (front onto `headlight_l/r`, rear onto
  `brakelight_l/r`, the middle ones onto both sides); plate and interior lights stay. `boundingBox` = new
  drawable box plus the stock margins: (−1.138, −2.340, −0.343)..(1.138, 2.388, 1.042). Writes the XML
  with only that entry changed (786 lines: 784 points, 2 box lines). `import_car.py` (model route) puts it
  in the import folder (`rpf9 import` rebuilds metadata from a changed `.xml`); profile `keep_coronas`
  skips it. Plot of points on the lamps: front on the headlights and DRL ring, rear on the tail lamps.
- Built `i8hatch` with it (11:36): checks PASS; the registry exported back from the built archive differs
  from stock in exactly those 786 lines (float32 rounding of our decimals only). Not yet uploaded: the
  swatch test is on the console first. Night test after: `OUT=clock22 EXTRA=-DHOUR=22`.

## Our menu in game (2026-12-17)

- Import UI restarted (it had been started before the rename and served the stock menu). Game restarted
  with no payloads; `ps5.py send payload/VehicleMods_Menu.elf --wait 15`: the payload's output ends
  "Notify('VI Vehicle Mods menu active: L3 + R3') -> 0", HDR10 detected. klogsrv was closed (port 3232),
  so the confirmation is from the payload's own output stream.

## Swatch result and the two-tone build (2026-12-17, 12:00)

- Swatch shots `game/screenshots/coquette/20261217_1153*`–`_1155*` (pulled over FTP from
  `/user/av_contents/photo/NPXS40087/PPSA38500/<dir>/`): low indices (40–57) draw black / dark grey; the
  high ones beside the screen (173/180/184) draw near white; 185/191 drew cream before. So low = black
  trim, high = light leather.
- **The index is interpolated across a triangle**: triangles spanning two strips showed in-between
  materials as faceted patches. One piece must carry one index. `matid` rules take `"piece": true` (whole
  connected pieces by their centre).
- The swatch car still had the stock glow points (night shots `_1155*`: lamps lit on the i8 shapes, a
  stray glow above the right headlight).
- Build 12:0x: int_a and int_c 45 (black), int_b 45 with the seat pieces 185 (cream; 8,766 of 9,093
  vertices), rules in `tools/import/models/bmw_i8_vecarz_interior.json` / `_trim.json`; plus the moved
  coronas and registry box. Checks PASS; uploaded.
- `import_car.py build --reuse-groups` skips both Blender cuts (most of the 6 minutes) when only
  transplant rules, colours or glow points change.

## Our menu: own look, one payload (2026-12-17)

- Patch `tools/patches/vice-mod-menu/0003-*` (on ae3d07f): the overlay is ours (graphite panel, amber title,
  underline and selection bar with dark text, green ON, on the left of the screen at X 128 instead of the
  right edge; cave stub 5,984 of 6,144 bytes). Pages: Vehicle Spawner, Car Lab, **Game** (clock now, set
  hour, morning, night, freeze clock, frame cap Game/40/60, first person, close game fix, weather fix),
  Display, About (credits Vice Mod Menu and VI-Patch). The clock moved from Car Lab to Game.
- Own settings file `/data/VIVehicleMods/menu.json` (the stock menu's `/data/ViceModMenu/config.json` had
  60 FPS on). Defaults: frame cap the game's own, close game fix, weather fix and first person on. So
  `closefix`, `firstperson` and `clock` no longer need sending.
- Sent 12:2x: "Config: no existing config.json, using defaults", "60 FPS: verified & restored" (turned
  off), close game fix / weather fix / first person "already active", "VI Vehicle Mods menu active".
- Switch view in the menu (patch 0004): VI-Patch's first-person code (g2) flips the camera's view mode
  (+0x98 of the camera object) on a fresh R3 + D-pad Right. The menu's pad hook now ORs
  `SharedState.padInjectMask` (the old padding word, same layout) into the game's buttons;
  "Switch view (1st / 3rd)" (top of the root page and on Game) sets it to R3|Right for 8 menu ticks
  (~130 ms) and turns the patch on if needed. Cleared when the menu starts. Cave stub 6,000 of 6,144 bytes.
  Untested in game; the view-mode natives in the DB are only guesses, so they are not used.

## In game 12:33 (two-tone + glow build)

- Shots `20261217_1233*`. Dash and trim now black; seats not in view. A cream panel shows left of the
  steering wheel: the seat rule (`piece`, centre in a box reaching y 0.36) also caught non-seat pieces of
  int_b. Next: pick the six seat pieces only (backrests 1,732, cushions 1,012, headrests 420 vertices).
- The thin lines are still there (`_123356`): two near-vertical lines in front of the passenger door,
  crossing the window, the mirror and the door card. Not in our data (see above).
- Trunk: red, faceted pieces along both sides of the hatch opening and inside the tail lamps. They are
  the tail lamps' housings and lenses seen from behind: the source has no trunk side liner, so with the
  hatch up their back faces show. They sit on the lamp bones, not the boot, so they do not move.
- The user asks whether adding a new car slot instead of replacing would fix this. It would not: these
  are conversion faults, and a new slot still needs a donor's skeleton, damage cells and shaders. And new
  rows are blocked: rebuilt archive tables are signed (2026-12-16 crash).
- Bonnet open (`_123744`, `_123748`): the lid's underside draws light grey, like bare metal, not dark;
  its front tip ends in torn spikes; seen from the side, the front part twists into dark crumpled sheets
  near the windscreen end. These are probably the ~710 front vertices that lie up to 22 cm outside the
  Coquette's bonnet cell lattice: `fix_cells.py` clamps them into the nearest bonnet cell (no bone form
  allowed on a cell-owning part), and the shot shows that clamping does not hold.

## Online check: adding a car past the slots (2026-12-17)

- Nobody shows a new (add-on) car in GTA VI on any platform yet. PS5 menus (Vice Mod Menu, Leonida Menu,
  Grand Theft Menu) only spawn the game's own vehicles.
- vicerpf (github.com/0x000NULL/vicerpf): rebuilds RPF9 archives, with some added entries, but "Models only
  convert out" and "the PS5 build is not supported". Its Xbox Series 1.0.2.1 mod loader turns the archive
  signature check off in memory; the docs do not say how. That is the same idea as our next step (a payload
  that turns the check off before the car archives mount), on another platform.
- forge9 (github.com/nineforge0/forge9): repacks with the table re-encrypted; "repacked archives are not yet
  shown loading in the game". openrage's loader serves no streamed models yet.
- A paid "add-on and replace" GTA VI car (HighRollerMods, listed for PS5) has no independent confirmation.

## Bonnet fitted to the Coquette's cells, underside dark, top skin turned up (2026-12-17, afternoon)

- Offline open render of the 12:33 build (`open_parts_check` OBJ, Blender, camera as in `_123748`): the
  bonnet opens as one clean panel with its inner frame. So the game's tearing is not in our triangles; it
  comes from the cells.
- Bonnet against the stock bonnet lattice (cells 120–135, fitted by `cell_fit`): lattice y 0.55..2.12, i8
  bonnet y 0.98..2.33. 1,047 of 3,080 bonnet vertices more than 2 cm outside (698 over 5 cm, at y
  2.10–2.31: the nose); the boot had 14 hatch vertices up to 17 cm outside; doors 0. The lattice is the
  game's (not in our fragment), so it cannot be stretched; and stock gives no bone form to a cell-owning
  part. So the part is trimmed to the lattice.
- Underside: the source bonnet is one closed shell, all in the paint group (ch24 = 0). Stock Coquette puts
  the bonnet's underside in trim slot 1.1 (882 of 1,187 bonnet vertices there face down).
- Top skin: the middle of the i8's bonnet top faces **down** (0.74 m² down against 0.45 up, the sides up).
  That matches the recordings `20261217_1036*`: the shut bonnet's centre drew dark while the wings were grey.
- New `tools/import/fit_parts.py <groups> <stock raw>` (profile `"fit_bonnet": true`, runs after the cut,
  hi and mid, also with `--reuse-groups`; idempotent):
  1. a bonnet or boot triangle with a corner over 2 cm from its part's lattice goes to `bodyshell` (same
     group): paint 1,551 of 4,906, trim 25, badge (the roundel) 24, hatch trim 26;
  2. a bonnet paint triangle with bonnet paint over it (vertical ray, 3 mm) goes to `trim_b` as
     `black@b.bonnet_mesh`: 1,294;
  3. a remaining top triangle facing down is turned over (own corner copies, normals negated): 1,719.
- New offline check `tools/research/lattice_check.py <built raw> <stock raw>` (2.5 s): every vertex of a
  cell-owning part within 2 cm of its part's lattice. In `import_car.py`'s offline checks; the 12:33 build
  fails it (bonnet 1,047, boot 14), the new one passes (all three checks PASS).
- Installed ~13:2x. To look at: shut bonnet the same grey as the wings (no dark centre); opened bonnet
  without spikes or twist, underside dark; the nose strip in front of the cut stays on the body when it
  opens.

## Archive signature check: a candidate switch in the PS5 eboot (2026-12-17)

- vicerpf-modloader (github.com/0x000NULL/vicerpf-modloader, `vicerpf_mods.cpp`), Xbox 1.0.2.1: "Mounting an
  archive runs `check = !(device->flags & 1)` and, when set, fails the open unless chunk 6 verifies." Pattern
  `8A 42 08 A8 01 0F 94 C2 E9` (mov al,[rdx+8]; test al,1; sete dl; jmp), RVA 0x8EC200; it writes
  `sete dl` -> `xor dl,dl` in memory. Check: RSA-2048 PKCS#1 v1.5 / SHA-256 (vicerpf docs/FORMAT.md).
- PS5 eboot (`game/eboot.bin`, 01.002.001): the same RSA public key (DER SubjectPublicKeyInfo) is at file
  0x9E82F90 (VA 0x9E7EF90); one pointer to it at VA 0xABFE7D0 (a table of {ptr, ptr, 8} rows).
- Candidate switch, function at text 0x2DFA7C0: `0x2DFB16C test byte [rcx+8],1; sete al;
  mov [rbp-0x1C8],eax; jmp back` (device->flags +8, as on Xbox), taken when `[rax+0xB50]` (the device) is
  set; a second path at 0x2DFB17E sets the same flag to 1 when `[rax+0x1D4] != 0`. `[rbp-0x1C8] != 0` skips
  to 0x2DFB065 inside a loop over `[r14+0xB8]` items. Not proven to be the check.
- Test plan: a payload (closefix-style, bytes checked first) writes 0x2DFB170 `0F 94 C0` -> `30 C0 90` and
  0x2DFB17E `B0 01` -> `B0 00` before the car archives mount (~56 s), then the stale-table sigtest archive
  goes on the console. The game starts and shows the i8 -> this is the switch.
- Review of the candidate (2026-12-17, afternoon): the key (DER header `30 82 01 22 30 0d 06 09` at file
  0x9E82F90) and the bytes at 0x2DFB16C..0x2DFB186 are as noted. Addresses are VAs; file = VA + 0x4000
  (text segment at file 0x4000, VA 0). The flag's only reader is 0x2DFA921 inside the per-item loop over
  `[r14+0xB0]` (count word `[r14+0xB8]`, item flags `+0x6C` bits 0x20/0x40): flag != 0 **skips** the item
  (jmp 0x2DFB065). So bit 0 clear -> flag 1 -> skip; the planned patch (flag always 0) makes every item go
  through the body (calls 0x2DBD370, 0x61F770, 0x6249B0, ...), the opposite of "skip the check" unless the
  body is not the verify. No RSA/SHA call is visible in the function; it reads like a per-entry
  load/request loop, not the mount. The SHA-256 DigestInfo prefix (`3031300d0609608648016503040201050004
  20`) is not in the eboot as bytes. Before any test: find what 0x2DBD370 and the loop body do, or trace from
  the mount path (where the archive's table is read and its chunk 6 signature parsed) instead of the flag.
- Crash-log test, first try (2026-12-17 13:1x): stale-table `sigtest` muscle archive uploaded, klog to
  `game/research/sigcrash/klog_20261217.txt`. The only crash in it is the **close** of the running session:
  KillApp at 13:14:30, then `# exception: 0xa0024301 (SYSTEM_SUSPEND_BLOCK_TIMEOUT_ASYNC)`, "Async exception
  from GPU/system. No thread information" at 13:15:11 (the close-game hang; the menu with its close fix was
  not sent). No game launch after it up to 13:28, so the signature crash is not captured yet. The system
  deletes the coredump (`devlog/system/sce_coredumps.0/...`) after it is written. Second capture running:
  `klog_20261217_launch.txt`.
- **Crash read (2026-12-17 13:29, `klog_20261217_launch.txt`):** the stale-table archive crashes the game
  with **SIGSEGV** (user read, page not present, address 0x118F700000), not a deliberate abort. eboot text is
  mapped at 0x400000: rip 0x8802C67 = eboot VA **0x8402C67**, in a function starting near 0x8402AD0.
  The faulting loop (0x8402C60..0x8402C6D) walks 24-byte records `cmp [r10], r9; r10 += 0x18` with **no end
  check**, looking for the 64-bit key r9 = 0x4EAA16DD829995BC; it runs off the buffer because the key is not
  there. Backtrace (eboot VAs): 0x403DD80, 0x67077CA, 0x670608F, 0x6F142D5, 0x6717828, 0x3FC4F67,
  0x449BD9C, 0x449AB23, 0x4498849, 0x44987F8, 0x183A6F5, 0x4495F90, 0x4198C05, 0x43667CF.
- r9 is not the name hash (murmur3 x64 low, case folded; matches the stored old entry hash) of
  `tulip_spoiler_mu_01_hi`, `vimod_probe_hi`, their stems, `tulip*`, nor of path/extension variants, nor of
  the table bytes. No 8-byte copy of it in either archive (the table is enciphered: 160,221 of its 160,832
  bytes differ after a one-name rename).
- Reading: the crash is a lookup of something that is no longer found after the rename, not an RSA refusal.
  So it does **not** show that the signature is checked; the 2026-12-16 conclusion ("signed tables are
  enforced") is not proven by this test. A cleaner test changes the table without changing any entry's
  name (e.g. one entry's flags or a padding byte), so a crash can only come from a check.
- Muscle archive restored to `i8/out/tulip2` after the test.
- **Why the first test is not clean:** openrage's `rename` keeps the row in place, and the muscle table's
  rows are sorted by the 64-bit name hash (no name32 column there). `vimod_probe_hi` (0xEBCC12E2…) landed
  between 0xEA763B8A… and 0xEA7F346E…, out of order; a sorted lookup that misses can then run off the end.
  Also: the registry may still name the old hash (a mod part), and openrage's names heap is opaque (a
  rename to the entry's own name changes nothing: names are not stored). Body replace zeroes the entry's
  `0xb6f5` content hash, so it is no cleaner.
- **Test 2 (`game/research/exp/sigtest2/`, uploaded 13:3x):** `tulip_spoiler_mu_01_hi` renamed to
  `vimod_probe_709_hi` (0xEA6C4657AA1CFE65, chosen to sit between its neighbours 0xEA61F2EB… and
  0xEA7F346E…), on the Tulip 2 build. Same size; bytes differ only in the table (file 0x10600..0x37A3F).
  Reading: game starts and runs past ~56 s -> the table signature is not enforced on this route (new rows
  may be possible). Crash -> either the check or the missing old hash; compare the rip with 0x8402C67.
  Undo: re-upload `game/custom/i8/out/tulip2/vehicles_cars_muscle.rpf`.
- **Test 2 result (13:37, `klog_20261217_test2.txt`): same crash** — rip 0x8802C67 (VA 0x8402C67), same
  r9 = 0x4EAA16DD829995BC, same backtrace. Sort order was not the cause.
- **What the crashing function is** (VA 0x8402AD0): a per-entry read from the archive table's column store.
  `[rdi+0x48]` holds 24-byte column descriptors {u64 id, …, +0xC data offset, +0x10 stride}, `[rsi+0x20]`
  their count, `[rdi+0x50]`/`[rdi+0x60]` the entry -> row maps (u8 or u16 by `[rsi+0x2C]`, 0xFF/0xFFFF =
  none). For entry `si` it tries column **0xBA180AFB232D1B4B** (openrage `GROUP_ENTRY_ROW_20`, the
  headerless-resource rows) and returns byte +0x10 of the row; if the column or the row is missing, column
  **0x33F70DFAF2C50989** (`GROUP_ENTRY_ROW`, 24-byte rows), byte +5; else column **0x4EAA16DD829995BC**
  (unknown to openrage), byte +0xE, searched with no end check -> the crash. So some entry of our rewritten
  table has no row in either row column (or the 20-byte column is not found), and the muscle archive has no
  0x4EAA column to fall back on.
- So the game **parsed our rewritten table** and failed on its structure; no RSA refusal is involved here.
  Either the signature is not checked on this route, or it is checked later. The fault is most likely in
  how openrage's `rename` rewrites the entry -> row maps or the 20-byte row column. Next: decode both tables
  (stock and renamed) column by column and diff the row maps and column descriptors.
- Muscle archive restored to `i8/out/tulip2`.
- **Tables decoded (`rpf9 list --groups`, `game/research/exp/sigtest2/groups_*.txt`):** stock and test 2
  have the same 7 columns with the same counts, widths and offsets: 0x33F7 (24-byte rows) 1, name64 3,495,
  dependencies 131, name32 18, **0xBA18 (20-byte rows) 3,494**, 0xD07A 3,410, content hash 0xB6F5 3,495
  (external). 3,494 + 1 rows cover all 3,495 entries. The only entry that differs is row 3170's name64.
  No row is broken in openrage's reading.
- New reading of the crash: the function at 0x8402AD0 gets an entry index (`si`) and does not check it.
  If the caller looked an entry up by hash and got "none" (0xFFFF), both row maps give no row and it falls
  through to the 0x4EAA search. Both tests removed the hash of `tulip_spoiler_mu_01_hi`, which the
  registry (CVehicleModResourceData lods) or a mod-kit list asks for at start -> same crash both times.
  So the rename itself is the confound; the signature is still untested.
- Clean test still needed: change the table while every hash stays. Options: (a) a one-cell change that
  is not a hash, e.g. the content-hash (0xB6F5) cell of one unused mod part set to 0 (needs a small
  openrage change: rewrite in place with that cell only); (b) swap two names' bodies (hashes stay, rows'
  offsets swap) through the loose form.
- **Test 3 (13:45, `klog_20261217_test3.txt`, `game/research/exp/sigtest3/`):** openrage test hook
  `rename --name @zerohash` (patched in `gta6_container_write.rs`): only entry 3170's content-hash cell
  (0xB6F5, external) set to 0; every name, hash and column identical (`--groups` diff empty), 4,600 cipher
  bytes differ at file 258,240..262,863. **Same crash** (rip VA 0x8402C67, r9 0x4EAA…, same backtrace).
  Three different one-cell table changes (name64 out of order, name64 in order, content hash) crash the
  same way, so the cause is the changed table itself: most likely the signature fails, the entries are
  not taken, and the later lookup reads a missing row.

## The signature check found and turned off (2026-12-17, 13:5x)

- Key loading: the RSA key's DER (file 0x9E82F90, VA 0x9E7EF90) is one record of a key list at VA
  0x9ED4830 (records {u64 type/id, ptr, size}: 0x10F4, 0x10F4, 0x17A, 0x17A, then the key 0x126 bytes).
  A guarded static init at 0x1CC2F84 builds a key ring from the last record (global 0xE062DD0); 0x1CC2F20
  (verifier vtable slot +0x10) looks a key up by `(id << 32) | 0x05000000` and loads it (0x8478460).
- Verifier object: vtable **0xA396AD8**, verify() = slot +0x18 = **0x840B5E0**:
  `call <rsa 0x2122360>(6, 3, sig, digest...); test eax,eax; sete al; ret`. Its only users:
  0x1CC0A89 (in 0x1CC0800, a streaming SHA-256 state machine: hash as data comes, then verify a 256-byte
  signature at `[rbx+0x80]+4` with key id `[rbx+0x80]`) and 0x1CC257A (in 0x1CC1F90, digest length 0x20).
  A failed verify returns quietly; the entries are then not usable and the 0x8402C67 lookup crashes later.
- Payload `payload/sigoff` (send before starting the game; waits for eboot.bin, checks 16 bytes, writes
  within ~20 ms of the process appearing): +0x0840B62D `0F 94 C0` (sete al) -> `B0 01 90` (mov al,1).
- **Result:** with test 3's changed table (one content-hash cell) on the console, sigoff sent, game
  started 13:51:25: **no crash** after 2 minutes (it crashed at ~40 s three times without the patch).
  The changed archive mounts. Next: add new rows (a new car) to the archive.

## First new car: a registry clone (2026-12-17, 14:0x)

- A car's identity is its 64-bit name hash: the menu spawns by it (`SpawnVehicleByModel`, archetype map
  at eboot +0x0E561800, keyed by name64). The registry (`hash_9191815442ab1459`, sport archive) has per car
  a `CVehicleResourceData` (name, wheelData, `modelIndices` = 4 values like wheelData, probably the wheel
  models) and a `CVehicleModResourceData` (name, lods, box, coronas). Handling is keyed by joaat(name)
  (`hash_93DB5464` = `hash_067BC037` for coquette); vehiclelayoutsets, modelsets and towing name the h64.
- Test car `vimodi8` (h64 0xBC5F9597CE5BF9C5): both Coquette entries copied with the new name, lods
  unchanged (the Coquette's three fragments). Registry XML -> body with openrage `rpf9 import` plus our
  `VIMOD_DUMP_BODIES` (353,312 bytes, 13,648 more than the row), written with `rpf9 replace` plus
  `VIMOD_STORE_AS_IS=1` (skips a read-back check that does not know SPIN bodies). Archive 370,647,856
  bytes (+353,312): `game/research/exp/newcar/`; `ampr_emu.index` updated to that size. Read back: the
  export holds both new entries.
- Menu: `vimodi8` in the spawner list and a "Quick: vimodi8 (new car)" item in Vehicle Spawner
  (`payload/VehicleMods_Menu.elf`; previous build kept as `.before-vimodi8.elf`).
- Order on the console: close game, send `payload/sigoff/sigoff.elf`, start the game, send the menu.
- **Result 14:1x: "Unknown model: vimodi8".** The game mounted the bigger sport archive (no crash, sigoff
  on) but made no archetype from registry entries alone. Not the car list: `vehiclelayoutsets`,
  `rendertargetpresets`, `referencedconditions`, modelsets, towing (they only reference cars), the sport
  archive's 11 PRD0 metadata entries, `vehicle_assets_metadata.rpf` (fetched at the main menu from
  levels_concat @190,407,335,888, 131,072 bytes: one map-types entry for vehicle props). No car hash is in
  the eboot. Every car has a fragment named exactly as the car (its low LOD, `coquette`).

## Second new car: `vimod590`, with its own fragments (2026-12-17, 14:2x)

- Three blanked Coquette mod-part fragments renamed (rows 426 `coquette_bumf_offr_04_mid` -> `vimod590_hi`,
  1115 `coquette_roof_scoop_histr_05_hi` -> `vimod590_mid`, 871 `coquette_bonnet_01` -> `vimod590`); the
  name was searched so each hash keeps its row between the same neighbours (fragment rows are sorted by
  name64; other kinds follow in their own runs). Their registry mod entries now point that LOD at another
  blanked fragment (0x021e438a18a2d986).
- Bodies: the i8 build's `coquette_hi` / `_mid` and the stock `coquette` copied in. openrage changes
  (all in `third_party/openrage`, to turn into a patch): `rpf9 replace --resource` takes a `VIMODSEC`
  file (u64 virtual length, u64 physical length, the raw sections) and, in an archive with no
  chunk-record column, stores the row raw (zero slot, virtual, physical; uncompressed chunks; the 20-byte
  row from `gta6_form_h::row`). Read back: the new `_hi` row's body is byte-identical to `coquette_hi`'s.
- Registry: Coquette's two entries copied as `vimod590` with lods vimod590_hi/_mid/vimod590 (from the i8
  build's registry, so with the moved glow points). Archive `game/research/exp/newcar2/final/`
  389,077,280 bytes; index updated. Menu: "Quick: i8 (new car, vimod590)".
- **Result 14:3x: "Unknown model: vimod590"** as well. Own fragments named like the car (renamed rows,
  sort order kept) plus registry entries are not enough either. Still not the source: the 11 PRD0
  entries (no 32- or 64-bit hash of `coquette`, `_hi`, `_mid`); a joaat search of the menu's 254 car
  names over data/common/packs finds only `vehiclehandling` (248), `vehiclemodelsets_scenario` (235)
  and a decision tree. The registry's per-car `hash_93026EFB` (Coquette `hash_DC6F5682`) is not a
  handling name. The registry's parser descriptor is at VA 0xA7D1D48 (hash 0x70A06C31, size 0x38),
  reached only through generic parser getters (0x892720).
- Next: read the running game's archetype map (eboot +0x0E561800, buckets of 0x58 bytes: count +4, keys
  +8, values +0x18 = u32 model index) with a payload, take the Coquette's archetype object and its
  vtable, and trace from that class's constructor/factory back to the data the game builds cars from.

## Where cars are defined: `vehicle_metadata.rpf` (2026-12-17, afternoon)

- Payload `payload/archdump` (read-only): the archetype map has 10,007 buckets; 53,766 fixed entries
  (sorted keys/values per bucket) and 42,424 dynamic. Cars are **fixed**: coquette value 0x0B008A85,
  tulip 0x0B004882 (53,504 of the fixed entries carry source 0x0B00). `coquette_hi`, `vimod590`,
  `vimod590_hi` are not archetypes.
- `data/packs/base/data/vehicles/vehicle_metadata.rpf` (nested in packs_concat.rpf @718,363,216,
  185,378,656 bytes; fetched at the main menu to `game/donors/vehicle_metadata/`): 1,961 headerless
  metadata (type 0x0B) + 1 resource. The resource `0xFBDBCF412C1E487F` is a `CDefinitionFileContent`
  (base `export/data/vehicles`, ext `rsc.meta`): folder list (377), `InfoFiles` (327 car names),
  `FileTypes` lights `Folders`, `InfoPacks` (pack `hash_31EF8F32` listing cars), the vehicle archive
  names, and `common_vehicle` / `lights_and_vehicleinfo`.
- Entry names are `<car>/<type>`: `coquette/vehicleinfo` 0xD0365E2C71AC2829 (119,472 bytes, PRD0,
  virtual only, w4 = 3), `coquette/lights` 0x7E2DAEB46DBD0FAB (3,040), `lights_and_vehicleinfo`
  0x6C515F365F7BDF08 (25.9 MB pack). Rows sorted by name32. The vehicleinfo holds h64("coquette") 12x
  (name at 0x78E0, an array of 0xF0-byte records from 0x8058, 0xC318), joaat 25x, the string once
  (0xC690); no LOD names.
- New car `vimod590` (`game/research/exp/newcar3/final/vehicle_metadata.rpf`, 143,951,088 bytes; the
  stock archive had ~41 MB of free space, every old body identical after re-layout):
  `vimod590/vehicleinfo` = Coquette's with h64 and string renamed (joaat kept, so handling and audio stay
  the Coquette's), `vimod590/lights` = copy, `vimod590` added to the folder, InfoFiles and lights lists.
  openrage: `rpf9 add` stores raw rows where there is no chunk-record column; `list --json` shows each
  headerless row (w0, w4, pages, type). Index adds
  `/app0/data/packs/base/data/vehicles/vehicle_metadata.rpf`.
- **Test 17:0x (vehicleinfo + lists): "Unknown model: vimod590".** klogsrv was not running, so no
  proof the loose `vehicle_metadata.rpf` was read. Structural finding: the `InfoPacks` pack list (329)
  equals `InfoFiles` (327) but for case, and the pack `lights_and_vehicleinfo` holds the Coquette's
  vehicleinfo data (relocated). So the game most likely reads car definitions from the pack only.
- Test now on the console: the same archive with `<InfoPacks/>` emptied (`game/research/exp/newcar3/
  nopack/`, 143,920,128 bytes), so the game must read each `<car>/vehicleinfo` itself. Every car
  working + vimod590 known -> the loose route works; cars broken or a crash -> definitions must go into
  the pack.
- **Test 17:0x with ShadowMount+ actually running** (the earlier two ran on stock files: no AMPR_EMU
  lines, system libSceAmpr): Coquette fine, "Unknown model: vimod590". Payload `payload/memscan`
  (read-only scan of the game's readable memory): the string `vimod590` 3x next to `coquette` (the
  index's three name lists, parsed), h64(vimod590) 7x (registry), no copy of the vehicleinfo (it holds 12
  and the string). So loose `<car>/vehicleinfo` files are not read; definitions come from the pack
  (`hash_BDA5F9F5` list: `common_vehicle`, `lights_and_vehicleinfo`), whatever `InfoPacks` says.
- Test now: a second pack `vimod590_pack` = `lights_and_vehicleinfo` with h64(coquette) (12x) and
  `coquette\0` (1x) replaced by vimod590's (same length, layout unchanged), added as an entry and to the
  `hash_BDA5F9F5` list after `lights_and_vehicleinfo`; `InfoPacks` back. Archive 169,837,904 bytes
  (`game/research/exp/newcar3/pack/`). It defines the other 328 cars twice: watch for a crash.
- **RESULT 17:0x: "Spawned: vimod590". The first new car in GTA VI on PS5.** Needed together: the
  signature check off (`payload/sigoff`), the car's three fragments and two registry entries in its
  vehicle archive (sport), and its definition in a pack listed in `vehicle_metadata.rpf`'s
  `hash_BDA5F9F5` (here a renamed copy of `lights_and_vehicleinfo`), with the name in the index lists,
  all served by ShadowMount+ / ampr_emu with `ampr_emu.index` sizes updated.
- **In game (shots 20261217_170814/_170817):** vimod590 spawns and drives, but is drawn with its low LOD
  (blocky, hexagon wheels). The renamed rows kept the mod parts' dependency lists (16-20 keys against
  coquette_hi's 59) and column 0xD07A (4 floats per resource row). openrage test hook
  `rename --name @copyrow:<0xHASH>` (the entry shares the dependency and 0xD07A rows of another entry);
  `list --json` now also prints `deps` and `d07a`. Applied to vimod590_hi/_mid/vimod590 from
  coquette_hi/_mid/coquette: `game/research/exp/newcar2/final2/` (same size, 389,077,280). Uploaded.
- **In game 17:57 (`20261217_175721`): still the low LOD** after the dependency/0xD07A copy. klog shows no
  read errors. The renamed rows have no name32 (nor do coquette's LOD rows); bodies sit past the stock end
  of the archive (370-388 MB), content hash 0.
- Test now (one change): vimod590's registry lods = coquette_hi, coquette_mid, vimod590
  (`game/research/exp/newcar2/lodtest/`). Detailed -> our renamed hi/mid rows are not loadable; still
  blocky -> the car never asks for a hi/mid model.

## 2026-12-17: W Motors Lykan HyperSport on the Coquette

Model: `2015_w_motors_lykan_hypersport.glb` (same exporter layout as the vecarz i8), map
`tools/import/models/lykan_hypersport.json`, build `game/custom/lykan/out/coquette_hatch/`, installed.

- Wheelbase 2.626 m -> 2.753 m (scale 1.048). 130k triangles; paint fits its slot whole (11.6k), doors 1.7k paint each.
- The front clip (hood with both front wings) and the rear deck (engine cover with rear wings) are each one
  loose piece, so there is no bonnet or boot to open: the map's bonnet and boot rules never match. Doors open
  (hinges moved 0.68 m forward to the door's front edge); the side intakes are on the doors and swing with them.
- Badges dropped (the badge code picks the i8's BMW roundel); the badge slot is left empty, and
  `tri_check.py` now accepts an empty slot with no group file.
- Front lamp lenses thinned hard (272 -> 54 triangles per side; the Coquette's lens_f slot is small).
- Offline checks PASS. **Seen in game 2026-12-17 20:40** (`~/Videos/GTA6 mods/20261217_203959_00540485.webm`): spawns as the Coquette, drives, a door opens. Pale wedges show at the side window behind the door glass.
- The crash on the restart before was the experimental `vehicle_metadata.rpf` (vimod590, needs sigoff), not the Lykan: renamed to `.rpf.off` on the console and dropped from `ampr_emu.index`. A stock Coquette after a console restart meant ShadowMount+ was not loaded.
- Both cars at once (2026-12-17 21:00): the detailed i8 rebuilt on the '72 Tulip (`i8tulip`, `--donor tulip`,
  `vehicles_cars_muscle.rpf`) next to the Lykan on the Coquette. Offline checks PASS; lattice WARN (boot up to
  77 cm, bonnet 11 cm, doors 15 cm past their stock lattice: expect hatch or bonnet twisting when opened). This
  replaced the GTA V add-on i8 that was on the Tulip 2. Not yet seen in game.

## Vehicle Forge / Vise Forge (zexrox, PC): what carries over to PS5 (2026-12-19)

- Repos cloned read-only to `d:/tmp/forge/` (vehicle-forge GPL-3.0-only, vise-forge MIT). They run the
  **Xbox Series 1.0.2.1** title on Windows under the "Vodka" runner and add a car **next to** its donor
  (Phoenix), with its own name and handling, spawned through the Vise menu.
- **Same data as ours:** our PS5 `common.rpf` row 173 `changesets/ccs_core_vehicle_nonrpf.meta` (1,590
  bytes) decrypts to SHA-256 `419b78c9…38a3`, exactly their pinned Xbox `XML_EXPORT_SHA`. Copy at
  `game/research/forge/hash_045d1fc0b029af8e`. (Extract by hash: `rpf9 extract … --entry 0x045D1FC0B029AF8E
  --decrypt --exe game/eboot.self.bin`; the path form finds no entry.)
- **Their add-on route, three parts** (`vehicle_runtime/startup.py`, `reference_host.py`, vise-vfs):
  1. Car definition: the 26,083,328-byte type-0x7a "startup body" (`lights_and_vehicleinfo`, our 25.9 MB
     pack in `vehicle_metadata.rpf`) gets the new car (`research/startup_family.py: extend`), is
     zopfli-compressed and padded to the **same stored size** (9,105,758) and written **in place**, so
     the archive table does not change. (Our vimod590 added a second pack, which changed the table and
     needed sigoff.)
  2. Model files served loose: `<car>.zft`, `_hi`, `_mid` (RSC8 0x62 fragments) and
     `<car>_vehicleinfostr.zmt` (+ optional `_handlinginfo.zmt`) under `common:/sdk_addons/`. The
     changeset above gets one `STREAMING_FILE` item per fragment and its `HANDLING_FILE` points at an
     extended copy. A hook on `rage::fiDevice::GetDevice` (Xbox RVA 0x968490) sends those paths to a loose
     device.
  3. In-game registration: a hook on `strPackfileManager::RegisterStreamingFile` (0x258E220) plus
     `RawStreamer::sm_Instance` (0x7BC7FC0), `GetStreamingModuleByTypeId` (0x55AEC90), `MakeStrIndex`
     (0x4D9EDB0), the fiCollection registry (0x98D4B30) and others register the loose files with the
     streamer, like FiveM's `stream/` folder.
  No part adds rows to a signed table, so **no signature check off**.
- **What PS5 needs:** the same calls at PS5 addresses, in a payload in the game (as the menu and
  scripthook-vi already are). Their addresses are Xbox (MSVC) only, and the PS5 eboot has almost no
  strings, so each function has to be found by structure.
- Start: PS5 `RawStreamer` name string VA 0x9C68F15. Its only user is the `GetName()` method at
  **0x84183A0** (`lea rax,[str]; ret`). That method appears in two vtables, at **0xA3DD088** and
  0xA3DD1C0 (found from the RELA entries: R_X86_64_RELATIVE, addend = the method). The relocation table
  at file 0xABED058 has 622,349 entries; a numpy copy is in the scratchpad (`rela.npy`). Vtable bounds are
  not yet known (no gaps; Itanium has two destructors to MSVC's one, so slots may move by 8).
- Their mesh compiler (GLB to Xbox fragment 0x62 and textures) targets Xbox GPU formats, so we keep our own
  transplant pipeline for the PS5 resources. Textures may be worth a later look (`texture_dictionary/`).

## A new car without the signature check: PS5 addresses and the in-place pack (2026-12-19)

Goal: the Xbox 1.0.2.1 route of Vehicle Forge / Vise Forge (previous section) on PS5. Static work on
`game/eboot.bin` with `tools/research/eboot.py` (segments, the 621,613 R_X86_64_RELATIVE relocations,
capstone); the console was not touched.

- **RawStreamer vtable** 0xA3DCE90 to 0xA3DD2A0: 131 slots, no RTTI (two zero words before it).
  `GetName` (0x84183A0) is in it twice, at +0x1F8 and +0x330. Object 0x27C0 bytes. Loose-file entries:
  page table at +0x25A8 (64 pages of 1,024 entries of 48 bytes), count +0x27A8, name map capacity
  +0x27B0, buckets +0x27B8. Entry: +0 `RSC8` magic, +4 version byte and flags (bits 8 to 12), +8 packed
  resource info (two u32), +0x10 a qword, +0x20 the path (copied), +0x28 type byte (0xFF: from the
  extension). Handles: bits 10 to 15 page, 0 to 9 index.
- **Slots: PS5 = Xbox - 8** (checked by what each one does):

  | Xbox | PS5 | PS5 function | does |
  |---|---|---|---|
  | +0x2A8 GetEntryIndex | +0x2A0 | 0x135C470 (calls 0x135C480 with type 0xFF) | lower-cases, `\` to `/`, looks the path up; adds it when missing |
  | +0x2B0 Hash32 | +0x2A8 | 0x8418230 | joaat of the base name (no folder, no extension) |
  | +0x2B8 Hash64 | +0x2B0 | 0x8D8BD0 | 64-bit name hash, same shape |
  | +0x2C0 FileTypeId | +0x2B8 | 0x1CC0CF0 | type byte, or from the extension (0xFF unknown) |
  | +0x2E8 Size | +0x2E0 | 0x84180D0 | from the resource info when `RSC8` |
  | +0x308 IsResource | +0x300 | 0x8418120 | `RSC8` and version not 0 |
  | +0x318 ResourceInfo | +0x310 | 0x8418200 | entry +8, returned in rax (System V; MSVC used an out-pointer) |

- **RawStreamer::sm_Instance = 0xE758090** (InitClass 0x4010EB0: refcount 0xE066090, new 0x27C0,
  constructor 0x4010F00, the only code reference to the vtable).
- **GetEntryIndex** (0x135C480) adds a loose file: when the path is not in the map it calls
  **fiDevice::GetDevice(path, 1) = 0x1C9D9E0** (the Xbox hook target 0x968490's twin; null: returns
  0xFFFF), the device's vt+0x148 (canonical name, 0x100 bytes), takes entry `count++`, lets the device
  fill the header (vt+0x1A8), and stores the path and type.
- **RegisterStreamingFile = 0x8ADCB80**, `u32 f(u32 handle)`: the stream index comes back in eax (Xbox:
  out-pointer). Collection = registry **0xE758088** -> table (+0x10 for id < 1000, +0x20 for id >= 1000)
  [handle >> 16]; a wrapper whose vt+0x78 is 0x55CAB0 is unwrapped to its +0x58. Then FileTypeId (0xFF:
  fail), module = **module table 0xE555D70**[type] (GetStreamingModuleByTypeId is inlined), for resources
  ResourceInfo against the module's version (+0x2C), Hash32, Hash64; key {3 or 4, hash}; module
  vt+0x18 finds the slot (0x3FFFFF: none), vt+0xE8(hash32, hash64) adds one; **stream index = local +
  module+8**; the **handle table** (pointer at 0xE7C3600)[index] = handle; resource bit in 0xE7C3618;
  module vt+0x10(local, size). So on PS5 the function finds or adds the slot itself.
- **Extensions by type id** (table 0x9ED4220): 0 rpf, 1 pmf, 2 pdr, **3 pft** (fragments; Xbox .zft),
  4 pdd, 5 ptd, 6 pbn, 7 pbd, 8 ppd, 9 pbs, 10 psd, **11 pmt** (Xbox .zmt) ...
- **The pack is stored uncompressed on PS5**: `lights_and_vehicleinfo` (0x6C515F365F7BDF08) spans
  25,886,736 bytes = its virtual size + 16, ending in 20,912 zero bytes. Xbox recompresses it and pads to
  the stored size; here there is no slack, and the row's size and compression are in the signed table.
  So a definition can only change in place: give a spare car's definition the new name.
  `tools/research/rename_car_inplace.py`: `italirsx` (Grotti, 12 hash uses like the Coquette) ->
  `vimod590`: 12 h64 and the name in the pack, 2 names in the definition index (0xFBDBCF412C1E487F, after
  a flag byte such as 0x84). **File test passed**: same size, table bytes identical, `openrage rpf9 list`
  row-for-row identical (1,962), the index re-exports with `vimod590`.
  `game/research/exp/inplace/vehicle_metadata.rpf`. Not on the console.
- `payload/streamprobe` (read-only, built): compares the first 16 bytes of each function above with
  the eboot, follows sm_Instance and lists its loose entries, the registry's first collections, the
  module table (type, base, version, find/add) and the handle table. Not run yet: the game was not
  running.
- **Next (step 4)**, through our menu's RPC (`Invoker::CallEngine`, main thread): path into the game heap
  (allocator 0x5D0100(size, 1), as GetEntryIndex uses), `idx = 0x135C470(raw, path)`, then
  `RegisterStreamingFile(idx)` (collection 0 = RawStreamer: streamprobe shows table[0]), then check
  modules[3]'s find with h64("vimod590_hi"). Files `vimod590.pft`, `_hi.pft`, `_mid.pft` as /app0
  backports listed in `ampr_emu.index`. Open: (a) whether the car's archetype, made at startup from the
  pack, takes fragments registered later (Vise Forge registers during the startup mount); the rename
  alone answers part of it ("Unknown model" or a car with no model); (b) standalone RSC8 `.pft` files from
  our builds (openrage writes rows inside archives; a loose file needs the RSC8 header and PS5 page
  compression); (c) other files that name `italirsx` by h64 (its vehicle archive's registry) may
  complain once it is renamed.

### streamprobe, first run (2026-12-19, 07:00)

- First send: every function "DIFFERS", and every read came back zero. The probe had taken pid 172, a
  homebrew app that also runs as `eboot.bin`. Its reads succeed, but its bytes don't match the game's
  (0xCC at +0, other code up to about +0x2000000, zeros after +0x4000000). The game was not running.
  None of the addresses is in doubt: all 13 function heads in the probe match `game/eboot.bin`.
- Fix: the probe now checks every `eboot.bin` process and takes only the one whose code at
  RawStreamer::GetName matches. It prints `candidate pid N base B is the game / not the game`, and
  `game not found` when nothing matches. Run again with the game started.

## A downloaded .glb made ready for the map: `prepare_glb.py` (2026-12-19, afternoon)

- Test model: `bmw_m3_competition_g80.glb` (Sketchfab, 139 MB). 1,630,054 triangles in 93 objects of
  about 22k each, cut by vertex count, not by panel (most objects span the whole car). Objects
  `model_N_Material.0xx_0`, no part names, no hub empties, 75 units long. **Every triangle sat on
  vertices of its own: 1.63M loose pieces**, so the map's scan (faces joined by edges) could not tell
  a door from the body.
- `tools/blender/prepare_glb.py` (headless Blender): scale to a length (4.794 m), front +Y, ground at 0;
  weld 0.1 mm (4.88M -> 1.04M vertices, 59,075 loose pieces); tyres = pieces touching the ground, one
  group per corner; hub = the group's middle; every piece inside that wheel's circle moves to an object
  under an empty `wheel_lf/rf/lr/rr`, with its mesh relative to the hub. M3 result: hubs at y +1.319 and
  -1.530, x ±0.79, z 0.34; **wheelbase 2.849 m** (real 2.857), tyre 0.68 m; 84k faces per wheel.
- Thinning: a plain collapse to 300k turned the windows into a mottle of triangles (the glass is
  two close layers; renders in the scratchpad). Now: planar dissolve first (0.5°, 1.29M -> 905k), the 14
  see-through objects (alpha BLEND: Material.026, .018, .022) and the 13 objects under 4k triangles stay
  whole, the big opaque objects collapse to ratio 0.452. Body 300k without glass, glass 266k (the build
  fits it to the donor's 2.3k-triangle glass slot itself), wheels thinned to 34k (the build leaves them out).
  Renders: smooth body, clean glass, wheels on their hubs.
- Output: `~/Downloads/bmw_m3_competition_g80_ready.glb` (18.5 MB), to import as a detailed model.
- The web UI's Validate checks none of this before mapping (no triangle count, length, hub empties or
  piece count). Next: a model report when a file is dropped in Import, with a Prepare button that runs
  this script.

### Web UI: model check and Prepare model (2026-12-19, 13:20)

- `tools/import/model_report.py` (standard library, under a second): reads the glTF JSON and node
  transforms. Reports body triangles (glass, alpha BLEND, and meshes under hub empties not counted),
  length (glTF is Y up), welded or not (vertices >= 2.5 x triangles), hub empties (empties with
  children named wheel/whl/tyre/tire/hub). Raw M3: four warnings. Prepared M3: all ok. Sample coupe:
  all ok. Lykan .glb: 0.045 units long (its map sets the scale).
- `GET /api/report?name=<car>` and a "Model check" card at the top of step 3. When a check fails it
  shows **Prepare model** with an optional real length. `/api/run` action `prepare` runs
  `tools/import/prepare_model.py <car> [--length]`: prepare_glb.py to `game/custom/<car>/<model>_ready.glb`,
  points the car at that file, and scans it. When the four `wheel_*` empties are there, the map picks
  them by itself. Validate (step 4) also lists the model's warnings.
- Tested on a second server (port 8777) with the raw M3: 183 s from button to scan, 61,402 pieces,
  wheels picked, size 4.79 x 2.05 m. Screenshots checked with headless Edge. The UI on 8765 runs the old
  code until it is restarted. Test car `game/custom/m3test` kept (prepared and scanned, no map yet).
- 13:35: a fresh import of the raw M3 uploaded fine, but no car was made from it (Create car not pressed;
  the only prompt was a toast). Step 3 kept showing the selected car, `m3test`, with its `_ready.glb`.
  Now the Import page runs the model check on the dropped file or typed path (`/api/report?path=`),
  before the car exists, and puts "Next: check the name and press Create car" by the button.

### A second download: a GTA-style rig in a .glb, and the front (2026-12-19, 13:40-14:10)

- `bmw_m3_competition.glb` (45 MB, a widebody M3 with a wing; Sketchfab of a GTA V-style car, `pbbmwm3`):
  - skinned meshes on 6 skins, bones named chassis, wheel_lf, hub_lf, bumper_f, steeringwheel;
  - **the car twice**: `pbbmwm3` (530k triangles) and the low-detail `pbbmwm3.001` (57k), plus
    mod-shop parts (`_bonnet1` 49k, `_roof3`, `_spoiler2`) on top of the body;
  - **left wheels only** (`wheel_lf.child`, `wheel_lr.child`): GTA copies them to the right in game;
  - six `Icosphere` helper meshes, one 2 m across inside the car down to z 0 (it set the ground).
- The web page in the user's screenshot (empty map name, no side panel) was a tab still running the
  code from before the server restart. A fresh load worked.
- `prepare_glb.py` now:
  - drops Blender default primitives with under 500 triangles (Icosphere, Cube, Plane...);
  - drops a second copy of the car: sibling *groups* (never single meshes: chunk names like
    `model_7_Material.012_0.004` also end in .00N, and the first try dropped 30 body chunks of the first
    M3 that way) named x and x.001, each over 60% of the car's length, keeping the most triangles;
  - bakes armature deformation into skinned meshes and gives instanced meshes their own data;
  - `--front=auto`: front and rear bone/empty names (bumper_f, headlight, steer, wheel_lf / bumper_r,
    taillight, exhaust, wheel_lr) decide; without names, red materials in the end 20% of the length are
    the tail lights; else +Y. **The first M3 had been prepared backwards** (its tail lights are at +Y; in
    the renders, +Y is the right side of the image). It now says "front faces -y", wheelbase 2.849 m.
    The build places the car from the hub positions after `turn_z_deg`, not the wheel names, so a turn of
    180 in the map would also have worked;
  - tyres must look like tyres (z min under 6 cm, 25 cm to 1 m long, at least 25 cm high); a corner with
    no tyre takes the other side's hub mirrored (the donor's wheels are used anyway).
- Widebody result: front +y from 22 front and 24 rear names, bones baked into 217 objects, LOD copy
  dropped, hubs at y +1.50 and -1.17, wheelbase 2.672 m (scaled by its length, which includes the wing and
  diffuser; the build rescales to the donor's wheelbase anyway), body 300k + glass 44k, 9,944 pieces.
  Mod-shop parts are still in it: give them the role "drop" in step 3.
- Model check: hub empties count only at four distinct corners, or when named exactly wheel_xx / hub_xx
  (mirrored hubs have no children); a "car in the file more than once" warning. The car remembers the
  download (`original` in project.json) and Prepare always starts from it. Prepare has a Front choice
  (auto, +Y, -Y, +X, -X).
- Both cars prepared again through the UI (37 s and 64 s), both "Ready to map", wheels picked.
  `~/Downloads/bmw_m3_competition_g80_ready.glb` replaced with the corrected one.

### m3-competition map, made for the user (2026-12-19, 14:20)

- Validate showed "No piece of the model is paint", no bonnet, and 78 generic material names
  (`Material.032`, `3erg20_stitch_WHEEL.001_N`, `3erg20_screen2.001_N`). Roles were set from each
  material's colour, alpha, emission and place in the scan: `Material.032` (whole outer body, 71k) and
  `Material.001` (lower body and arches, 30k) paint; `Material.011`, `.058`, `.060` (alpha BLEND) glass;
  `_29` (under the bonnet, 31k) engine; emissive `screen2` at the ends lamps, in the cabin interior;
  cabin stitch materials interior; `Material.051` (exhaust tips) chrome; the brake/tyre bits left at the
  left wheels (`Material.028`, `.039`, `.045`, `.064`, `_41`) drop; the remaining 16 black.
- Material rules match by substring, so `…WHEEL.001_2` would also catch `_20`..`_29`. Rules are written as
  `|<material>` (the material starts after the object name) and sorted longest first.
- The "mod-shop parts" were wrong to drop: `bonnet1` (carbon, vented), `roof3` (roof scoop) and `spoiler2`
  (wing) are the model's only bonnet, roof and wing. Only `chassis1` (an emissive underglow strip,
  Object_29/32) is left out.
- The bonnet is cut into 8 strips, each under 0.6 m wide and off centre, plus 12 vents, so no single piece
  matched the bonnet rule. New map field **`bonnet.objects`**: objects that go to the bonnet whole,
  in both `model_map.part_of` (editor) and `model_car_groups.part_of` (build). Here Object_14/17/20,
  role black (the i8 map already built a black-trim bonnet). Result: bonnet 23 pieces, doors 526/317,
  boot 718, mirrors 9/9; paint 106k triangles. Validate: only the interior-colours note.
- 14:30: the user's first Build of m3-competition stopped in `transplant_groups.py` (`pieces`): **No module
  named 'scipy'**. `start.cmd` makes `.venv` with numpy only. The old UI ran on the system Python, which
  has scipy, so this never showed. Now scipy is in `requirements.txt`, the start scripts check
  `import numpy, scipy`, and the doctor lists scipy as required. Installed into `.venv` (1.18.1).
- 14:40: next Build failure, in the mid pass: `AssertionError: ('paint', 8164, 5210)`, budget 8051:10753.
  The paint is many tiny loose bits; Decimate cannot merge separate pieces, so thinning stops short of the
  vertex budget. `model_car_groups.py` now leaves out the smallest bits by area until the group fits and
  reports it (`drop_smallest`; connected pieces in numpy, since Blender's Python has no scipy; the first try
  with scipy failed there). Here: 37 bits, under 0.001 m2. Build m3-competition (reuse the parts, 481 s):
  hi paint 9,037 tris / 11,834 verts, mid paint 5,170 / 8,049, 156 rows fit in place, **checks PASS,
  triangle check PASS**. Not installed yet.
- **15:56, in game:** m3-competition (widebody M3 on the Coquette) recorded by the user
  (`~/Videos/GTA6 mods/20261219_155631_00760388.webm`, 60 s, pulled during play with
  `pull_recording.py get`). Whole body with wing, arches, splitter and vented bonnet; the donor's wheels in
  the arches; glossy black paint (the gold patches are the shop signs reflected); tinted glass with the
  cabin visible; a door seen open. Not yet seen: the bonnet opening, another paint colour.
- 16:22: the map editor's 3D view of m3-competition was full of holes: `map_scan.py` kept every n-th
  triangle of each piece to stay under 80,000 for the preview (84k of 350k shown). Raised to 250,000:
  250,350 of 350,211 shown, scan file 13.7 MB, scan 10 s; the view is nearly solid. Only the preview
  changes: classification and the build always use every triangle. Other cars need Scan model again.
  A cleaner fix (a slimmed preview mesh instead of skipped triangles) is still open.

## Next: two pathways, Guess roles and car recipes (plan, 2026-12-19)

- **Developer pathway** (today's flow), plus a **Guess roles** button in Map parts. It sets material roles
  from each material's colour, alpha, emission and place, as done by hand for m3-competition: the biggest
  glossy material wrapping the car is paint; alpha BLEND is glass; emissive materials at the ends are lamps,
  in the cabin interior; materials in the cabin box are interior, under the bonnet engine; bits left at the
  arches are dropped; the rest black. Rules as `|<material>`, longest first.
- **Beginner pathway: car recipes.** A recipe is the model's download link, the SHA-256 of the exact file,
  the prepare settings, the finished map, the donor and "tested in game" notes. Never a built archive (it
  holds Rockstar data) and never the model file (licences). The user downloads the model, the tool checks
  the hash, then prepares, builds and installs in one go; on a mismatch it opens the developer pathway with
  the recipe's map. "Share as recipe" exports a working car. First library: m3-competition, m3test (first
  M3), Lykan, sample coupe.
- Still open from Part 2: run streamprobe with the game in play, then the vimod590 rename test.

## Guess roles: material rules from look and place (2026-12-19, evening)

- `tools/import/guess_roles.py <car> [--compare] [--write]` (standard library, about a second): reads the
  map editor's scan and the glTF's own materials (base colour and alpha, alpha mode, metallic, roughness,
  emissiveFactor). Works in the map's model frame, on the pieces the build keeps (dropped objects and wheel
  children left out; Prepare model's `wheel_lf/rf/lr/rr` are used when the map has no wheels yet). In order:
  1. **name words** (CamelCase split, matched at word starts): paint, lens, glass/window, light/lamp,
     interior/seat/dash/belt, engine/motor, chrome, calliper/brake/tyre (drop), base/underbody (underside),
     grille/carbon/badge (black), coloured (accent). "WWMotors_…" must not read as motor: hence word starts;
  2. **glass**: alpha BLEND with base alpha under 0.9 and no glow;
  3. **glowing** (emissiveFactor over 0.05): lamp if more of it lies in the end fifths than in the cabin, else
     interior;
  4. **paint**: the biggest material that wraps the car (85% of length, width and height) and is glossy
     (metallic >= 0.3 or roughness < 0.5), plus materials with the same look (colour within 0.03,
     roughness 0.12, metallic 0.15) spanning half the car. m3-competition: `Material.032` + `Material.001`;
     first M3: `Material.001` (blue, metallic 0.91 although roughness 0.87);
  5. **drop**: 80% of its triangles in pieces within 1.2 tyre radii of a hub, on the outer side;
  6. **engine**: half of it in the bay (in front of the cabin, below 75% of the height) *and covered from
     above*: a height map of the car's top (5 cm grid, from the scan's preview triangles, see-through
     materials left out). Without the cover test the vented bonnet strips (`Object_14`, 16.7k) and vents were
     "engine";
  7. **interior**: half of it in the cabin box (rear hub - 0.15 to front hub - 0.35, inside 80% of the
     half-width, not a slab at roof level), under 30% at the ends, and not wrapping the car (a trim material
     all round the car, `_4`, 35k, is black; the first M3's `Material.004`, 34% at the ends, is black);
  8. black.
- Against the hand-made maps (`--compare`, share of triangles with the same role): **m3-competition 91.6%**
  (62 of 73 materials; the rest are black-vs-interior calls, the exhaust chrome, and `Material.048` at the
  front, hidden under the bumper, called engine); **Lykan 99.4%** (13 of 16; Red_glass glass vs lens, two
  tiny badges black vs drop); **sample coupe 100%**. First M3 (no map): glass 266k in three materials, blue
  paint, lamps front and rear, interior in the cabin, no engine. Side and top views coloured by role were
  checked by eye.
- Rules are `|<material>`, longest first. `merged()` / "Use these" keeps rules for single objects
  (`Object_14|`) first, then the guesses, then the word rules ("paint", "glass", ..., "" -> black); a rule
  that is exactly a guessed material name (set from the "In this model" list) gives way.
- Web UI: **Guess roles** button under the Materials rules (once scanned); `POST /api/guess {name, map}`
  guesses for the map being edited (unsaved scale and wheels count). It lists each material with its
  triangles, the reason and a role menu to change; **Use these** puts the rules in, switches the 3D view to
  Materials colours and leaves the map unsaved. Tested on port 8777 with headless Edge (CDP): 8-9 s for the
  first M3 (its scan is 33 MB). m3test's map not saved.

## Car recipes: the beginner pathway (2026-12-19, evening)

- **Format and place:** `recipes/<id>.json`, documented in `docs/recipes.md`: the model's page, title,
  author and licence (from the glTF's `asset.extras`, which Sketchfab writes), file name, size and
  **SHA-256**, the Prepare settings, `expect` (the prepared model's scan: pieces, triangles), donor, build
  options, `tested` (in game, when, notes), `made` (date, car, commit) and the whole map. Never a built
  archive, never the model; `bundled` only for a model tracked by git (the sample coupe).
- `tools/import/recipes.py` (list, check, cook, share). **cook**: hash check, car folder, map written as
  `models/<car>.json`, `project.json` (with `recipe`), `credits.json`, Prepare model with the recipe's
  settings, piece count against `expect`, Build, optionally Install, in one job. A hash mismatch stops it,
  unless `--start-only` (the developer fallback: stop after Prepare, the recipe's map as the start). A piece
  mismatch with a matching hash stops before the build with exit code 3 (the UI then opens Map parts).
- Prepare model now writes its settings to `project.json` (`prepare`); `project.save` and `/api/project`
  keep `original`, `prepare` and `recipe`.
- **The first cook was wrong:** m3-competition and the first M3 had been prepared with a typed length of
  4.794 m (the real M3), which nothing recorded. Without it the widebody stays 4.40 m: 10,093 pieces instead
  of 9,944, other object boxes. The piece check caught it. Both recipes now say `length: 4.794`.
- **Second cook of m3-competition from `~/Downloads/bmw_m3_competition.glb`: 9,944 pieces as recorded,
  checks PASS, triangle check PASS, and `vehicles_cars_sport.rpf` byte-identical to the build tested in game
  at 15:56** (370,294,544 bytes, `cmp` no difference). About 14 minutes. Test car removed afterwards.
- First library: **m3-competition** (tested in game), **lykan** (tested 2026-12-17, no prepare step),
  **m3-g80** (the first M3: map from Guess roles on the starter boxes, `models/m3test.json`, validates with
  only "no bonnet piece"; not built), **sample** (bundled, not seen in game).
- Web UI: **Car recipes** page (nav, and an "Easiest: a car recipe" card on Import): recipe cards (tested
  chip, author, licence, notes, Download page link), then four steps: download, drop or path (a file in
  Downloads with the right size and hash is found by itself), hash check, Make the car (name, donor, "Install
  when built" ticked). On a mismatch: **Open in Map parts with this recipe's map**. Play page: **Works in game?
  Share it as a recipe** (seen-in-game text and notes). Tested on port 8777 with headless Edge: list, match,
  mismatch, the fallback (Lykan recipe with the M3 file: landed in Map parts with the map `lykan-2`, removed
  after), share through the API to a throwaway id.
- Encoding: edit scripts that open files without `encoding="utf-8"` use cp1252 here. One such edit put a
  bare 0x85 byte ("…") into ui.html in the Guess roles commit, and a failed write truncated ui.html (restored
  from git). Fixed; open files as UTF-8 in edit scripts.

### ford_mustang_gt3 imported (2026-12-19, 17:00)

- `ford_mustang_gt3.glb` (Sketchfab, VTX, CC-BY-NC-SA-4.0), car `ford_mustang_gt3`, no map yet. 358k body
  triangles + 17k glass, 85 objects, 39 materials (generic `mat_5xx` plus some named: Window, Glass_Yellow,
  Plastic_black_material), no hub empties. Drawn from its vertices: straight along the file's Z axis, wheels on,
  wing at -Z, 2.10 m wide, 1.45 m high, 5.06 m long (with the wing).
- **The model check's size is wrong for this file:** it says 5.57 x 3.48 x 2.08 m. `model_report.facts` takes
  each mesh's accessor min/max box through the node transforms; rotated nodes blow the box up. Prepare model
  measures the real vertices, so it is not affected. To fix: report from the vertices, or say "about".
- Prepare (user, 17:0x): 266,506 triangles + 6,612 glass, wheels found, 11,908 pieces. Front: "no part names
  or tail lights tell it, so +Y is taken". **Backwards:** the white glowing headlights
  (`AR3DMat_PBR_Light_Cool_White`) and the yellow lenses (`Glass_Yellow`, GT3 race headlights) sit at y -1.9;
  the wing is at +Y. Prepare again with Front -Y. Idea for `--front=auto`: white glowing materials at one end
  are the headlights.
- The Guess roles button was missing in the user's UI: the server on 8765 runs the old code (no
  `/api/guess`), while it serves the new page. Restart needed.
- Guess roles fix: `Light_grey_metallic_plastic` read as a lamp ("light"); colour words after "light" now
  don't count. Mustang: now interior (98% in the cabin). m3-competition, Lykan, sample unchanged.
- **Front -Y never worked from the UI:** `prepare_model.py --front -y` makes argparse read "-y" as an option
  ("expected one argument"). ui.py and recipes.py now pass `--front=-y`. Also the Prepare row was hidden
  once the model check passes, so a backwards car could not be prepared again: a car that remembers its
  download now shows **Prepare again**, with its last front and length filled in.
- Mustang prepared again with front -Y (through the user's UI, server restarted twice for the fixes):
  wheelbase 2.776 m, 11,907 pieces, 266,494 triangles; headlights now at +Y.
- The user never found Guess roles: it sat under the Materials rules, a scroll down in the side panel. Now also
  a **Guess roles** button in the map toolbar (by Scan model / Save map) that opens the guesses. Checked with
  headless Edge on 8765 (read only: guesses shown, nothing saved).
- Mustang Guess roles (front -Y prepare): paint `mat_607` (textured livery body, 61k; the build paints one
  colour, so the livery goes), interior 16 materials (roll cage and cabin, 99-100% in the cabin box), glass
  `Window` + `Glass_Yellow`, lamps `AR3DMat_PBR_Light_Cool_White` (headlights) + `mat_306` (glowing, rear),
  drop `mat_804` (rear-left brake bits), the rest black. `mat_572` (16k, white metal, all over the car) is small
  hardware: black is right. Side and top views checked. The starter boxes find doors (1,121 pieces), mirrors
  and boot (1,263, wing included) but no bonnet yet. Not saved by the user yet at 17:2x.
- The user's browser kept showing the old page (no toolbar button): ui.py sent the page without Cache-Control. Now `no-cache`; server on 8765 restarted (idle).
- 17:3x: user saved `models/ford_mustang_gt3.json` with all 35 guessed roles (100% as guessed). Parts: doors 718/403 pieces, mirrors 5/1, boot 1,263 (wing included), bonnet 2 small pieces, body 8,648. Validate: no errors, only the interior-colours note. Next: Build.

## Menu remote: the web UI drives the in-game menu (2026-12-19, evening)

- The user wants to use the controller less. The menu is a payload process that reads the pad from the game
  and draws through shared memory, so a TCP server in the payload can drive it.
- Menu patches (third_party/vice-mod-menu-ps5, exported to `tools/patches/vice-mod-menu/`):
  - **0005**: the vimod590 spawner entry that was in the deployed ELF but never committed;
  - **0006**: `src/remote.cpp`, port **9045**, one text command per line, a one-line JSON reply: `state`,
    `up/down/left/right/select/back/home/open/close`, `pick <n>`, `set <n> left|right`, `spawn <model>`.
    `MenuUI::Tick` runs under a mutex; remote presses are injected as one-tick presses; a command waits two
    menu ticks and answers with the new page. While the PC asked within 3 s the pages run even with the overlay
    closed, and then the controller does not drive the menu (it stays the game's). Snapshot writes with the
    overlay closed are limited to 4 a second.
- Built in `evo-player/ps5-dev:llvm18-sdk-v0.42` (`-Wdeprecated-volatile`: no `++` on a volatile). Old ELF kept
  as `payload/VehicleMods_Menu.before-remote.elf`. Sent with the game running: "remote control on port 9045".
  From the PC: `state` 0.06 s, root page listed, `pick 3` opened Game (clock 08:46, set hour, ...), `back` home,
  overlay hidden throughout.
- Web UI: `GET/POST /api/menu` (commands checked against a pattern) and a **Menu remote** page (nav, and a
  button on Play): connection and TV state, Back / Home / Show on TV, the menu's current page live (polled every
  1.5 s while the page is open), click to open or press, ◀ ▶ for values, Spawn a car (Coquette, Tulip,
  vimod590, any model name). Tested on 8777 against a local stand-in of the protocol; user's server restarted.

## The Mustang is black in game: faces inside out (2026-12-19, 17:40)

- Screenshots 17:36-17:40 (`game/screenshots/mustang/`, from the console's photo folder, converted with
  `ps5_hdr_shot.py`): the Mustang GT3 shape is right (wing, splitter, vented bonnet, wheels in the arches),
  but the body is black in sunlight every spawn, with only glossy highlights. The Lykan (2026-12-17 shot)
  spawned silver and bronze: the paint colour itself works.
- The built paint group's normals: **89% of the Mustang's paint area faces into the car** (winding and normals
  agree, both inward). Lykan 12%, m3-competition 35%, i8 30% (inner panels, arch insides). All three source
  models mark their materials `doubleSided`, so viewers show both sides and the authors' face directions
  were never checked; the game draws one side and lights by the normal.
- `model_car_groups.py`: `face_out()` after thinning, for paint, glass, lamps and lens groups (not cabin, door
  cards or trim, which face in on purpose). Outward = away from the car's centre line (ends rounded off,
  the whole car's extent from all kept pieces). A group turns as a whole, winding and normals, only when over
  70% of its area faces in; piece by piece was tried and would have turned two-sheet glass and the
  Lykan's inner panels. On the saved groups: Mustang paint, paintdoor, glass, lamps, lens_f, lens_r turned;
  Lykan, m3-competition, i8 unchanged.
- Rebuilding ford_mustang_gt3 (full, through the user's UI).
- First rebuild: paint and glass were not turned. The in-loop test used the car's extent from the pieces in
  the model frame, but the groups are already in the donor frame by then. Now a pass after all groups are
  written, with the extent of the saved groups. Second rebuild (17:5x): paint, paintdoor, glass, lamps,
  lens_f, lens_r turned on hi and mid; paint 89% -> 10% inward (the 10% are pieces meant to face in);
  checks PASS, triangle check PASS. Installed through the user's UI. Waiting for the user's look in game.
- **Check:** Validate (`project.facing_in`, from the scan's preview triangles, about 0.5 s) reports paint, glass
  and lamp groups whose area faces into the car past 70%, and says the build turns them. Mustang: paint 83%,
  glass 92%, lamps 89%. m3-competition 35/48/38%, Lykan 13/46/24%: not flagged. **The bundled sample coupe:
  paint 81% inward** (`make_sample_car.py` winds its faces backwards), never seen in game; the build now turns
  it too.

## Menu sent before the game: close game fix and skip intro logos at start (2026-12-19, evening)

- The user wants whatever is sent before opening the game to give the close game fix and skip cutscenes by
  default. VI-Patch (and so the menu) has **skip intro logos** (g5, two patches at 0x04477F43/0x04477F50) but
  no story cutscene skip. The close game fix was on by default; skip intro was off and only applied from a
  saved settings file. And the menu attached only within 30 s of being sent, too late for the logos.
- Menu patch **0007**: when GTA VI is not running, the menu waits for it (quiet process poll, up to 30 min,
  notification "start GTA VI now"), then `Injector::PatchAtStart` writes skip intro logos and the close game
  fix as soon as eboot.bin is mapped (each patch only over its expected bytes, up to 5 s for the pages), waits
  60 s for the game to load, then attaches the menu (up to 120 tries). Sent with the game running, it patches
  at once and attaches as before. Skip intro logos is on by default under a new settings key `skipIntroLogos`
  (the old `patchSkipIntro: false` in saved files is ignored) and applied from the settings every time.
- Note: the menu ends earlier processes named `payload.elf` (upstream behaviour). After this send ftpsrv,
  klog and ShadowMount+ (port 10101) were still up.
- Play page: "Send the menu" now comes before "GTA VI started" in the list, with the reason.
- Sent 18:1x with the game closed: "waiting for GTA VI to start". Waiting for the user to start the game.
- **18:2x, bug:** sent with the game already running, the menu said "start GTA VI now" and kept waiting.
  `GameRunning()` matched only the title id PPSA38500; under ShadowMount+ the game is found by its `eboot`
  process name (as `FindGameProcess` does). Menu patch **0008**: the same name test, plus the full search
  every 3 s as a last resort. Sent again with the game running: attached, "menu active", remote on 9045,
  `/api/menu` answers. The before-the-game path (logos skipped) is still to be seen by the user.
- UI and docs now say "send the menu, then start the game": Play page header, the list (Menu sent before GTA
  VI started; the menu step is done when it answers on port 9045 with the game running, or "waiting for the
  game" before it), the flow's next step ("Send the menu first, then start GTA VI"), Menu remote's hint,
  GETTING_STARTED, TROUBLESHOOTING, README. `/api/flow` has `menu_live` (port 9045, 0.4 s, only while the
  game runs). Checked on 8777 with headless Edge; the user's server restarted.

## Next: a new car slot, by renaming a spare car (plan for a new session, 2026-12-19, evening)

- The user's idea: duplicate an existing car under a new name, spawn it, then replace it bit by bit. Done on
  2026-12-17 as `vimod590` (a Coquette copy: new rows plus a renamed pack): "Spawned: vimod590", but drawn with
  its low LOD only, and it needed the signature check off, which the user has dropped. The way without it is
  the **in-place rename** (section "A new car without the signature check"): `italirsx` -> `vimod590` inside
  `vehicle_metadata.rpf`, same size, table bytes unchanged (`game/research/exp/inplace/vehicle_metadata.rpf`,
  `tools/research/rename_car_inplace.py`). It gives a car of its own name in exchange for the Italirsx; a car
  in addition needs runtime registration (step 4) or the signature check.
- Order, each step its own test, the user watching for anything that touches the console:
  1. `payload/streamprobe/streamprobe.elf` with the game in play (read-only): check the RawStreamer, module
     table and RegisterStreamingFile addresses against the running game.
  2. The renamed `vehicle_metadata.rpf` on the console (as a backport listed in `ampr_emu.index`, only with the
     game at its main menu or closed; take it off again, renamed `.off` and out of the index, before the user
     restarts if it fails). Spawn `vimod590` from Menu remote (`spawn vimod590`; it is in the menu's list):
     an Italirsx under the new name = the rename works; "Unknown model" = the definition also lives elsewhere
     (check italirsx's registry in its vehicle archive by h64).
  3. Then the italirsx slot is ours: its fragments (in its vehicle archive) take our model the way the
     Coquette's do (a donor profile for italirsx), so the Coquette goes back to stock.
- New since the plan: the menu now has a remote control (port 9045, `tools/import/ui.py` `menu_command`),
  is sent before the game (close game fix and skip intro logos at start; menu patches 0005 to 0008), and
  `Invoker::CallEngine` is the way for step 4's RPC. Build: the build turns inside-out paint, glass and lamp
  groups (`face_out`), Validate reports them.

## Renamed spare car: streamprobe in play and the step-2 upload (2026-12-19, 14:1x)

- **streamprobe, second run (14:1x):** "game not found" again, with no `candidate` line at all. Cause 1: the probe
  took only processes named exactly `eboot.bin`; under ShadowMount+ the game's process name can differ (the menu
  had the same bug, patch 0008). Fixed: every process (pid >= 10) with an `eboot.bin` module is a candidate, the
  one whose code at RawStreamer::GetName matches is the game, and each line names the process. Cause 2: the game
  was not running. The rebuilt probe listed 24 candidates (payload.elf x2, shadowmountplus, klogsrv, ftpsrv,
  kstuff, pldmgr, elfldr, Sce* daemons, SceShellUI), none the game. The menu's remote on 9045 answered anyway: it
  runs as `payload.elf` and waits for the game (patch 0007), so an answer on 9045 does not by itself mean the
  game is up. Step 1 waits for the game to be in play.
- **Stale index row found:** the console's `ampr_emu.index` (185 files, Dec 17 15:00, same as `game/ampr_emu.index`)
  lists `vehicles_cars_sport.rpf` at 389,077,280 bytes (the sigoff `newcar2` build), but the backport file is
  370,294,544 (stock size, the Mustang build of 12:29). It loads, but the index claims 18.8 MB that is not there.
  The backport folder also holds `vehicle_metadata.rpf.off` (169,837,904, the sigoff pack test, not in the index)
  and `common.rpf.off`.
- **Step 2 prepared, not uploaded** (`game/research/exp/inplace/console/`): `ampr_emu.index` (186 files: sport at
  370,294,544, plus `/app0/data/packs/base/data/vehicles/vehicle_metadata.rpf` = 185,378,656);
  `ampr_emu.sizefix.index` (185, only the sport size fixed: the one to put back if step 2 fails);
  `ampr_emu.before.index` (the console's copy). Archive `game/research/exp/inplace/vehicle_metadata.rpf`
  sha1 7a2e27bb... Note: run `add_ampr_index_entry.py` from Git Bash with `MSYS_NO_PATHCONV=1`, or `/app0/...`
  turns into `C:/Program Files/Git/app0/...`.
- **Step 2 uploaded (14:20, game closed):** the renamed `vehicle_metadata.rpf` (185,378,656) to
  `backports/PPSA38500/data/packs/base/data/vehicles/` and the 186-file `ampr_emu.index` (20,736 bytes). Listing
  checked: both sizes right. Next start of the game reads them; then streamprobe (step 1) and `spawn vimod590`.
  If the game crashes or the cars break: rename the archive to `.rpf.off` and put `ampr_emu.sizefix.index` back.

### Step 2 result: crash at start (2026-12-19, 14:2x)

- **The game crashed about 60 s after start**, before any spawn (ShadowMount+ `debug.log`, console clock 19:54):
  SIGSEGV, page fault reading 0x11A74B304F, RIP 0x3E397AD (VA 0x3A397AD; the log adds 0x400000), backtrace
  0x2188867 (VA 0x1D88867, after `call 0x1D889D0` in the function at 0x1D887A0). Taken off at once:
  archive renamed `vehicle_metadata.rpf.inplace.off`, `ampr_emu.sizefix.index` (185 files) put back.
- What crashes (function 0x3A39760): `edi & 0x3FFFFF` is a streaming slot; 0x3FFFFF ("none") becomes
  0xFFFFFFFF and is still used: `byte [bitset + idx >> 3]` with the bitset pointer at 0xE758078, next to
  RawStreamer::sm_Instance (0xE758090) and the collection registry (0xE758088). So a *resource* lookup came
  back "none" and the code does not check for it.
- `italirsx` is named in many other places: in the decompressed `data.rpf` entries (`game/ampr/dataex/data`)
  its h64 is in 7 entries (0x03077EDFD3CB2562 44x, 0x28C568790A41C4AC 24x, 0x54C819100A6480BB 16x, ...). Every
  car is (a census of all 327 InfoFiles names over data/packs/script/common: only trains, aircraft and odd
  vehicles have no h64 use in the raw archives, and in the decompressed entries even sovereign107, ragno and
  comet7 have 15-37). So picking another spare car does not avoid outside references.
- More likely cause, given the streaming slot: the sport archive's **registry** (`0x9191815442ab1459`, stored
  uncompressed, 339,664 bytes at 369,885,184) still names `italirsx` (3x by h64), so the `vimod590`
  archetype from the pack has no registry entry, and its model resolves to "none".
- Test 2b prepared: `tools/research/rename_registry_inplace.py` swaps the h64 in the registry in place
  (LOD names stay `italirsx_hi/_mid/italirsx`). Applied to the build on the console (ford_mustang_gt3; checked
  against the console file at three ranges where the three same-size builds differ):
  `game/research/exp/inplace/sport/vehicles_cars_sport.rpf`, 370,294,544 bytes, 24 bytes changed, all inside
  the registry. If 2b still crashes, the outside references (data.rpf) are the cause and the rename route
  needs those changed too (compressed entries: same-size recompression, the Xbox way).
- **Test 2b on the console (14:59):** renamed-registry sport archive (the first upload was stopped partway: full
  size but the end not written, found by reading ranges back; uploaded again, 4 ranges incl. the registry and
  the last MB match), `vehicle_metadata.rpf` switched back on, 186-file index (read back, identical). Waiting
  for the user's start. Undo if it crashes: `vehicle_metadata.rpf` -> `.inplace.off`, `ampr_emu.sizefix.index`
  back, and the Mustang sport build (`game/custom/ford_mustang_gt3/out/coquette_hatch/`) back.
- Note: a stopped FTP upload can leave a full-size file with an unwritten end; check ranges, not the size.

### Test 2b result: the same crash, a little later (2026-12-19, 15:0x)

- The user saw the loading screen this time, then the crash: same RIP 0x3E397AD, same backtrace 0x2188867,
  fault 0x11A74B308F (was ...304F). So the registry was not the (only) cause. Taken off: `vehicle_metadata.rpf`
  -> `.inplace.off`, `ampr_emu.sizefix.index` back, the ford_mustang_gt3 sport build back (4 ranges read back).
  The console is the normal Mustang setup again.
- Left: the outside references. `data.rpf` entries that name `italirsx` by h64 (openrage list with
  `--exe game/eboot.self.bin`; `--keys game/keys.snapshot` alone is masked):

  | entry | name | stored / real | uses |
  |---|---|---|---|
  | 0x03077EDFD3CB2562 | data/ai/vehiclelayoutsets | 1,497,152 / 1,497,144, plain | 44 |
  | 0x28C568790A41C4AC | data/ai/vehicletowinginfo | 1,990,128 plain | 24 |
  | 0x353FCB29CF699413 | data/ai/vehiclemodelsets_population | 72,784 / 1,705,008, cipher | 7 |
  | 0x54C819100A6480BB | data/ai/vehiclemodelsets_custom | 210,320 / 3,042,592, cipher | 16 |
  | 0xA9B703374090DBE0 | data/ai/entityinteractiondata | 1,722,208 / 9,723,536, cipher | 2 |
  | 0xAA7997C3187B98B9 | data/rendertargetpresets | 13,952 / 31,096, cipher | 1 |
  | 0xC76F024E19456701 | data/ai/vehiclemodelsets_scenario | 58,208 / 948,816, cipher | 1 |

  The two plain ones can be renamed in place like the registry. The five model-set style entries are
  compressed and encrypted: a rename there needs decompress, swap, recompress to at most the stored size,
  pad, encrypt again (the Xbox way), with `data.rpf` (121.7 MB) as one more backport. The population model
  sets are the likeliest crash source (resolved while the world loads).

### Test 2c built: every outside reference renamed (2026-12-19, 15:1x)

- openrage already does same-size body edits: `rpf9 extract --entry <hash> --decrypt` gives an entry
  decompressed, `rpf9 fits --from <folder>` says whether each fits, `rpf9 patch --from <folder>` writes a copy
  with every table byte-identical (recompressed, padded, encrypted again). Needs `--exe game/eboot.self.bin`
  and `--names game/names`.
- **`data.rpf`** (`game/research/exp/inplace/data/data.rpf`, 121,714,736, same as stock): h64 italirsx ->
  vimod590 in the 7 entries (95 uses), all "fits in place", 7 chunks changed; layoutsets, population and
  scenario model sets read back identical to the edited files.
- **`common.rpf`** names the car as text (XML meta): vehicle recipes `hash_247939e0c7e03c72` and lights
  `hash_29323b83163902b8` (`<vehicleName>`/`<vehicleModelName>` 9x each), `discoverablecollections.meta` (1),
  the two performance metas (`key="italirsx"`). Only exact model-name values changed (`>italirsx<`,
  `"italirsx"`); recipe and preset *names* (`ITALIRSX_AMBIENT_S...`, `italirsx_CLEAN`, `vehiclepreset_italirsx_...`)
  are their own ids and stay (the presets file's `vehicleName` fields are empty). `game/research/exp/inplace/
  common/common.rpf`, 58,591,712, 5 chunks changed, read back.
- Not changed: `packs.rpf` and `script_concat.rpf` hold only joaat(italirsx), which the rename keeps;
  italirsx's own fragments (texture names inside them).
- Test 2c set: renamed `vehicle_metadata.rpf`, renamed-registry sport archive, this `data.rpf` and `common.rpf`
  (both already in the index at these sizes), the 186-file index.
- **Test 2c on the console (15:08):** `data.rpf` and `common.rpf` at the backport root (new; `common.rpf.off`
  is the old Dec 7 test), the renamed-registry sport archive, `vehicle_metadata.rpf` switched on, the
  186-file index; each checked at four ranges including the end. Undo if it crashes: delete or `.off`
  `data.rpf` and `common.rpf` (they would otherwise shadow the game's own), `vehicle_metadata.rpf` ->
  `.inplace.off`, `ampr_emu.sizefix.index`, the ford_mustang_gt3 sport build back.

### Test 2c result, and the switch to the signature check off (2026-12-19, 15:1x)

- Test 2c (every outside reference renamed too) crashed at the same RIP 0x3E397AD / backtrace 0x2188867. Taken
  off: `data.rpf`, `common.rpf` -> `.inplace.off`, metadata `.inplace.off`, size-fix index, Mustang sport build
  back (read back). Three crashes at one address whatever was renamed around it: the outside references are not
  the cause. Most likely the archetype's own model: every car has a fragment named exactly as the car, and
  `vimod590` has none in the sport archive. Renaming or adding a fragment row changes the signed table.
- **The user chose the signature check off** for the new-car work (it was dropped on 2026-12-17).
- On the console now (15:13, each read back at 4 ranges): the 2026-12-17 set that spawned vimod590 —
  `newcar2/lodtest` sport archive (389,077,280: i8 on the Coquette, vimod590 with its own three fragments,
  registry lods coquette_hi/coquette_mid/vimod590) and `newcar3/pack` `vehicle_metadata.rpf` (169,837,904,
  the `.off` copy renamed back), index `game/research/exp/sigoff/ampr_emu.index` (186).
- Sent: the menu (it was waiting for the game: klog shows its full search; `ps5.py send --wait` did not
  return with the menu, stopped after 90 s), then `sigoff.elf` (sent after the menu, which ends other
  `payload.elf` processes).
- **In game 15:21 (sigoff + `newcar2/lodtest`, shot `game/screenshots/vimod590/20261219_205150_*.png`):** the game
  started with no crash, and `vimod590` spawns, but it is **still the blocky low LOD** (hexagon wheels), even
  with the registry lods pointing at `coquette_hi` / `coquette_mid`. So the car never asks for a hi/mid model
  through the registry; the hi/mid choice comes from somewhere else (neither renamed `vimod590_hi/_mid` rows
  (final2) nor registry lods (lodtest) change it).
- **streamprobe, step 1 done (15:2x, game in play, pid 384 `eboot.bin`, base 0x400000):** all 13 function
  heads match. RawStreamer 0x10017A9800, vtable ok, 4,233 loose entries (map capacity 8,192; [1..11] are
  `platform:/...rpf` archives, type 255). Collection registry 0x10014159E0, tables 0x10014A0010 /
  0x1001794000; collection 0 is the RawStreamer (+8, vtable 0xA3B9010), 1-5 wrappers (vt[0x78] 0x55CAB0)
  with inner archives at +0x58. Modules: type 3 (fragments, .pft) 0xEB99630, base 247,753, version 98,
  find 0x8BB9150, add 0x8BB91C0; type 2 (drawables) base 66,753 v177; type 4 base 14,053; type 5
  (textures) base 238,753 v3; type 11 base 337,231. Handle table 0x100341E150. The static addresses are
  right for this build.
- **lodprobe (15:2x, read-only, `payload/lodprobe`):** looks names up in the streaming modules' hash maps the way
  module find 0x8BB9150 does (buckets u32 at module+0x88, count +0x90, nodes {u64 h64, u32 slot, u32 next} at
  +0x78). Module 3 (fragments, 16,411 buckets): `vimod590` slot 41571, **`vimod590_hi` 41126, `vimod590_mid`
  41815 — all registered**, like coquette (42226 / 41346 / 41554), italirsx and tulip. Module 2 (drawables)
  holds none of them (cars are fragments only). So streaming knows our hi/mid fragments; the car still draws
  its low LOD, so the archetype's hi/mid link is set from something else than the name, the registry lods or
  the streaming slots. Next: find in the eboot where a vehicle archetype gets its HD/mid fragment
  (static), or compare the coquette and vimod590 archetype objects in memory.
- **Detailed body in the low row (`game/research/exp/sigoff/hilow/`, 398,672,048 bytes, uploaded 15:3x with the
  game running, index sport size updated, read back):** the car always draws its `vimod590` fragment, so that row
  now holds the detailed i8 body (`newcar2/bodies/sec_hi`, `rpf9 replace --resource`, `VIMOD_STORE_AS_IS=1`)
  and shares `coquette_hi`'s dependency and 0xD07A rows (`rename --name @copyrow:0x62367f8c81abab61`; 118 deps,
  same as `coquette_hi`). Read back: the row body equals `vimod590_hi`'s. Needs sigoff; next start.

### Why vimod590 is blocky: it has no BVH fragment (2026-12-19, 15:3x)

- **In game 15:33 (shot `20261219_210333_*`): still blocky** with the detailed i8 body in the `vimod590` row. So
  the blocky car is not that row's model: it is a stand-in drawn while the real model is not ready.
- `payload/archprobe` (read-only): name -> archetype map value; model index = value & 0x3FFFFF; archetype =
  `*(*(eboot+0xE758058) + index * *(u32*)(eboot+0xE758060))` (stride 8), valid bit in the bitset at
  `*(eboot+0xE758078)` (the same store the step-2 crashes read with index "none"). coquette 0x0B004E66,
  vimod590 0x0B004DD6, italirsx 0x0B008F77, tulip 0x0B00AF35; all valid, same vtable 0xA3B8508.
- Record diff: +0x58 = fragment ref (tag 5 = module 3, `.pft`): coquette 0x0140A4F2 (slot 42226),
  **vimod590 0x0140A263 (slot 41571, its own fragment: right)**. **+0x78: coquette 0x04404238, italirsx
  0x04404240, vimod590 0x003FFFFF (none).** From +0x2C0 on vimod590's record is almost all zero (coquette and
  italirsx have a sub-object with vtable 0xA7B8508 at +0x430, more model refs at +0x488, floats...): the car is
  never completed.
- Module tags (module+0xC & 0x3F) differ from file types: type 2 tag 3, **type 3 (.pft) tag 5**, type 4 tag 2,
  type 5 tag 4, type 6 tag 29, type 11 tag 10, type 14 tag 18, 15/16/17 tags 15/16/17, type 18 tag 47.
  **Tag 17 = type 17 = `.pbft`**: slot 16952 is named `coquette`, 16960 `italirsx`. So +0x78 is the car's
  `.pbft`, a fragment of the same name as the car.
- Handle of the coquette `.pbft` (stream 742707): 0x05FF003A, collection 1535 =
  **`bvhpack:/levels/americas/vehicles/vehicles_cars_sport_bvh.rpf`** (the coquette `.pft` comes from
  `platform:/levels/americas/vehicles/vehicles_cars_sport.rpf`, collection 3905). Every vehicle archive has a BVH
  companion; the BVH packs are `/app0/pack/core_bvh4/` and `core_bvh8/` (`core_bvhN.rpf` 944,944 bytes +
  `core_bvhN_concat.rpf` ~35 GB).
- **So a new car also needs a `<name>` `.pbft` row in `vehicles_cars_sport_bvh.rpf`** (a copy of coquette's,
  renamed). Next: fetch `core_bvh8.rpf` / `core_bvh4.rpf` at the main menu, find the sport BVH archive in the
  concat, fetch it, add `vimod590` (copy of coquette's row), and work out the loose path the `bvhpack:`
  device probes.
- **BVH row added (15:5x).** Pulled with the game in its pause menu (user's call): `core_bvh4.rpf` and
  `core_bvh8.rpf` (944,944 each: `setup2.xml` device `bvhpack`, `content.xml` includes `ps5_corebvh_rpfs.meta` for
  the base PS5 and `ps5_bvh8_rpfs.meta` for "trinity" (Pro), plus the three include metas listing
  `$(target)/levels/americas/vehicles/vehicles_cars_sport_bvh.rpf` and the other `_bvh` archives), the first 4 MB
  of each `_concat.rpf` (table: 1,281 entries; nested hash = h64 of the path without `.rpf`), then
  `vehicles_cars_sport_bvh.rpf` 0x49EE96575CB0F264: bvh4 at 33,923,085,744 (25,922,176 bytes), bvh8 at
  35,097,121,280 (23,755,648), in 8 MB pieces (`game/donors/bvh/`). 69 rows, all "acceleration structure",
  type 273 (0x111), one per sport car (coquette index 58, w0 208, w4 196,614: virtual 208 + physical 196,608,
  version 6, stored compressed).
- openrage: type 0x111 added to `gta6_form_h::VERSIONS` (version 6) so `rpf9 add` can write such rows; old
  binary kept as `bin/openrage-cli.before-bvh`. `vimod590` row = coquette's sections as a VIMODSEC file
  (`rpf9 extract` with `VIMOD_RAW=1` writes them back to back), `rpf9 add --type 273`, `VIMOD_STORE_AS_IS=1`.
  `game/research/exp/sigoff/bvh/`: bvh4 26,119,008, bvh8 23,952,480 bytes, 70 rows; the new row's stored bytes
  are the zero slot plus coquette's sections. (`rpf9 extract --entry 0x85CE...` finds 0 entries in the copy;
  listing shows it.)
- Served at four candidate loose paths (the 12-07 probe log has no `_bvh` lookups, so the path is a guess):
  `/app0/pack/core_bvhN/[data/]levels/americas/vehicles/vehicles_cars_sport_bvh.rpf`, all four in the index
  (190 files), each read back. Next start: sigoff, klog for `bvh`, spawn vimod590, archprobe +0x78.
- **In game 16:0x (sigoff + BVH copies): still blocky.** klog (`ps5.py klog` over the start) has no `_bvh` lookup
  at all, and no `/app0/pack/core_bvh*` probe: the emulator logs only misses, but lodprobe on module 17 shows
  **no `vimod590` .pbft** (coquette 16952, coquette_hi 16914, coquette_mid 16924, italirsx 16960, ...: the hi
  and mid LODs have .pbft entries too, from other BVH archives). So the BVH pack's nested archives take no loose
  override at those paths. archprobe: vimod590 +0x78 still 0x3FFFFF.
- Test: `payload/archfix` (writes one u32) copies coquette's +0x78 (0x04404238) into vimod590's archetype;
  `mdbg_copyin` fails on the heap (rc -1), `kernel_proc_copyin` works. Written and read back, then
  `spawn vimod590` from the remote. Waiting for the user's look.

## vimod590 detailed in game; what a new car needs (2026-12-19, 16:1x)

- **Result: after `archfix`, a newly spawned `vimod590` is drawn detailed** (the i8). The user's first detailed
  car under its own name. Cars spawned before the write stay blocky.
- **Far away it turns into the stock car.** Not a new-car problem: a new car only gets a new name; its models
  are still copies of the donor's rows. In this build the registry LODs point at `coquette_hi` / `coquette_mid`
  (the lodtest), and the mid model's level 1 (drawn past ~30 m) is stock in every build so far (open since
  2026-12-15: openrage exports and imports level 0 only). The low fragment is a Coquette copy too (here it holds
  the hi body).

What it takes, learned today:
1. **Own name, no sigoff = dead end.** Renaming a spare car in place (definition pack, registry, `data.rpf`
   and `common.rpf` references, all with the signed tables unchanged) crashes at start, three times at one
   address: an archetype lookup returns "none" (index 0x3FFFFF into the archetype store at 0xE758058/78). A new
   name needs rows of that name (fragment, BVH), and rows are in the signed table.
2. **With sigoff, a new car needs:** its definition in a pack listed in `vehicle_metadata.rpf`
   (`hash_BDA5F9F5`), the name in the index lists, its three fragments (`<name>`, `_hi`, `_mid`) and two
   registry entries in its vehicle archive, **and a `.pbft` (BVH acceleration structure, type 0x111) named
   like the car** in the `bvhpack` archive (`vehicles_cars_sport_bvh.rpf`). Without the `.pbft` the
   archetype's +0x78 stays 0x3FFFFF, the car is never completed (record mostly zero from +0x2C0), and the
   game draws a blocky stand-in whatever the fragments hold. The hi and mid fragments have `.pbft` entries too.
3. **The BVH archives take no loose override** (four candidate paths under `/app0/pack/core_bvhN/`, none read;
   no probe in klog). They are nested in `core_bvh4_concat.rpf` / `core_bvh8_concat.rpf` (~35 GB each).
4. **Runtime fix works:** `payload/archfix` writes the donor's `.pbft` ref into the new archetype's +0x78
   (`kernel_proc_copyin`; `mdbg_copyin` fails on the heap). The car then sees the donor's BVH (ray-traced
   shadows and reflections follow the donor's shape).

Next:
- Make the fix automatic: the menu writes +0x78 when it attaches (archfix's logic as a menu patch), or a
  `.pbft` row `vimod590` in an archive the game does read loose (e.g. the sport archive itself, if a row of
  type 0x111 there registers in module 17; the name clashes with the fragment row of the same hash).
- Registry LODs back to `vimod590_hi` / `_mid` / `vimod590`, and our model in all three rows, including the
  mid model's level 1, so it stays ours at any distance; then the Coquette goes back to stock.
- **Menu patch 0009 (16:1x):** `src/newcars.cpp` does archfix's write from the menu: after attach, every 5 s,
  for each new car (now `vimod590` <- `coquette`) whose archetype +0x78 is 0x3FFFFF and whose donor has a tag-17
  ref and the same vtable, it copies the donor's ref, reads it back and logs it; each car once. Remote command
  `newcars` answers at once (`{"ok":true,"newcars":"new cars: 1 of 1 have a BVH"}`). Built
  (`payload/VehicleMods_Menu.elf`, previous `VehicleMods_Menu.before-newcars.elf`). Not yet seen across a restart:
  cars spawned before the menu attaches (about a minute after the game starts) stay blocky.
- **UI (16:2x):** Play has a "Signature check off" button after Send the menu (only while a new car is on the
  console; after the menu, every start); Menu remote has a "New cars" card that asks the menu `newcars` every 5 s
  ("1 of 1 have a BVH: ready to spawn", or "send the menu again" for builds without it); the vimod590 quick
  spawn says "(new car)"; Extras no longer calls sigoff research only; `/api/menu` allows `newcars`;
  TROUBLESHOOTING has a "New cars" section. Checked on 8777 (headless Edge; the menu was not attached yet).
  The user's server on 8765 needs a restart for the `newcars` command. The Console panel still says
  "Patched Coquette: ford_mustang_gt3" while the console has the i8 `lodtest` sport build (put there by hand).

### The automatic fix in game, and vimod590 becomes the Mustang (2026-12-19, 16:3x)

- **In game 21:56 / 21:59 (console clock; shots `20261219_215617_*`, `_215952_*`):** with menu patch 0009 the
  menu reports "1 of 1 have a BVH" and archprobe shows vimod590 +0x78 = 0x04404238. A vimod590 spawned before the
  menu attached is blocky (21:56); one spawned after it is the detailed i8 and does not change at distance
  (21:59, photo mode). The info panel says "INVETERO COQUETTE": the definition is a copy of the Coquette's,
  so its make and model labels are the Coquette's.
- Restart note: sigoff and the menu each last one game start. The user restarted at once after a 4-minute run
  (21:46 to 21:51) and the second start crashed at RIP 0x8802C67 (the signature crash): neither was sent again.
- **vimod590 = Ford Mustang GT3 (user's choice):** `game/research/exp/sigoff/mustang/vehicles_cars_sport.rpf`
  (397,151,712), from `newcar2/final2` (registry lods vimod590_hi / _mid / vimod590): `vimod590_hi` = the
  Mustang build's `coquette_hi`, `vimod590_mid` = its `coquette_mid`, and the low row `vimod590` = the Mustang
  mid as well, sharing `coquette_mid`'s dependency rows. Raw sections from `rpf9 extract` (`VIMOD_RAW=1`) with
  the stock section sizes (in-place builds keep the table, so the VIMODSEC headers of `newcar2/bodies/sec_hi` /
  `sec_mid` fit). Read back: all three rows hold the Mustang's sections; the registry names vimod590_hi/_mid
  once each. The Coquette stays the i8 in this archive. Uploaded with the game running (index 190 files, sport
  397,151,712), read back. Next start: menu, sigoff, then spawn after "menu active".
- Labels: vehicle names are in the text archives listed by `changesets/ccs_core_language.meta` (common.rpf):
  `data/lang/american_final.rpf` = nested 0x8410E9BB60B98D7E in `/app0/data_concat.rpf` (33,178,208 bytes, entry
  23). To fetch at the main menu: the head of `data_concat.rpf` for the offset, then the archive.
- `data_concat.rpf` head (first 1 MB, `game/donors/lang/data_concat.head.rpf`, fetched with the user's go-ahead
  during play): `data/lang/american_final.rpf` 0x8410E9BB60B98D7E starts at **129,980,032**, 33,178,208 bytes,
  stored plain. Next: fetch it (8 MB pieces), find the Coquette's make/model labels in vimod590's definition,
  add two text entries, point the copy at them.

### Own name label: FORD / MUSTANG (2026-12-19, 17:1x)

- `american_final.rpf` (33,178,208, plain, from data_concat at 129,980,032; pulled during play with the user's
  go-ahead; `game/donors/lang/`): 1,114 text tables (type 0x6F); vehicle names are in `global` (3,866,624 bytes).
  The game probes it loose at `/app0/./data/data/lang/american_final.rpf` (klog), so it is served from the backport
  at `data/data/lang/` with index entry `/app0/data/data/lang/american_final.rpf`.
- `global` layout: see `tools/research/add_text_labels.py`. Hash table at +0x60 (4,096 SwissTable-like groups:
  16 control bytes = key & 0x7F or 0x80 empty, 16 records {u32 joaat key, 0, 1, u32 string number at +11}; group
  = (key >> 7) & 4095, linear probing; 36,928 records, 28,608 empty slots); string pages (code 4 +0x110060, 5
  +0x210060, 6 +0x3A0460, page-6 length u32 at +0x3AD874 = 0xD3B3); +0x310060 one entry per string number
  {0, (offset << 20) | page}. Coquette = key joaat("coquette") 0x067BC037, string 17,302; Itali RSX 2,652;
  "Invetero" keys 0x4FB08E27 and 0x7C740677.
- Added "Ford" (key joaat("VIMOD590_MAKE") 0xB49CF0A4) and "Mustang" (key joaat("vimod590") 0x57C78837, the
  value vimod590's archetype has at +0x68) in the 13 free bytes after page 6; their string numbers taken from
  two duplicate texts (their records now use the other copy). Check: all 36,928 old keys give the same text.
  `rpf9 patch` fits in place; read back identical. `game/research/exp/label/american_final.rpf`.
- Name record: in the packs a per-car record {joaat name, joaat name, make key, ...} (vimod590 pack at file
  143,877,360 in `newcar3/pack/vehicle_metadata.rpf`, record at pack +0x11474A4-24 = 0x11474A4 in `sec_pack`;
  the original pack at 76,447,664 has the same bytes for the Coquette). vimod590's set to joaat("vimod590") x2 and
  the Ford key: `game/research/exp/label/meta/vehicle_metadata.rpf` (10 bytes changed).
- Uploaded with the game running (index 191 files), read back incl. the record. Next start shows whether the
  info panel says FORD / MUSTANG (and whether the Coquette's still says INVETERO COQUETTE).
- **In game 17:2x (Mustang rows + label): blocky, and the user cannot get in.** Menu: "1 of 1 have a BVH",
  archprobe: +0x78 = 0x04404238, record from +0x2C0 still zero. Two changes were in this start (my mistake):
  (1) the registry now points vimod590 at its own `vimod590_hi/_mid` rows (the working i8 at 21:59 used
  `coquette_hi/_mid` through the lodtest registry: the "detailed vimod590" was the Coquette's model); (2) the
  name record's first field changed from joaat("coquette") to joaat("vimod590") (maybe the record's link key).
- lodprobe: the `.pbft` of `coquette_hi` (slot 16914, handle 0x05FF0014) and `coquette_mid` (16924, 0x05FF001E)
  also come from `vehicles_cars_sport_bvh.rpf` (rows 20, 30; coquette 58): every LOD fragment has a BVH of its
  name, so `vimod590_hi/_mid` would need their own.
- Test now (one change back): the previous `vehicle_metadata.rpf` (`newcar3/pack`, name record unchanged) put back
  with the game running, read back incl. the record; text archive and Mustang rows stay. Still blocky -> BVH of
  the own LOD rows; fine -> the name record broke it.
- If BVH: rows `vimod590`, `_hi`, `_mid` of type 0x111 (copies of coquette's) in an archive the game reads loose,
  e.g. the muscle backport (`game/custom/i8tulip/out/tulip/vehicles_cars_muscle.rpf`, 825,162,848, to check
  against the console's).
- **BVH rows for vimod590's own LODs (17:5x, user: skip the name-record test, add the rows).** The console is a
  **PS5 Pro**, so `core_bvh8` (content.xml: "trinity" -> `ps5_bvh8_rpfs.meta`); bvh4 and bvh8 rows differ
  (33,155 bytes in coquette's). From the bvh8 sport BVH: coquette (208 + 196,608), coquette_hi (352 +
  9,175,040, row 20), coquette_mid (544 + 6,946,816, row 30), as VIMODSEC files; added as `vimod590`,
  `vimod590_hi`, `vimod590_mid` (type 273) to the muscle backport, an archive the game reads loose with no rows
  of those names (`game/custom/i8tulip/out/tulip/vehicles_cars_muscle.rpf`, checked equal to the console's at
  five ranges). `rpf9 add` re-laid it out: 825,162,848 -> 662,993,968 bytes (dead space of an older build gone);
  all 3,495 old row bodies byte-identical, 3 new rows. `game/research/exp/sigoff/bvhrows/`. Uploaded during play
  (index 191 files, muscle 662,993,968), read back at five ranges. The name record is still the Coquette's
  (reverted), the text archive with Ford/Mustang stays. Open: whether a `.pbft` row in a `platform:` vehicle
  archive registers in module 17 (lodprobe after the start).
- **In game (2026-12-20, ~00:1x): still blocky.** lodprobe: the muscle archive's rows **are registered in module
  17** (`vimod590` slot 22423, `vimod590_mid` 22424, `vimod590_hi` 22425): a `.pbft` row in a `platform:` vehicle
  archive works, so the BVH archive itself is not needed for new cars (and the menu's +0x78 copy is no longer
  needed either). archprobe: vimod590 +0x78 = 0x04405797 (its own `.pbft`, slot 22423, set at startup; the menu
  then left it alone), +0x58 = 0x0140xxxx fragment ref, record from +0x2C0 still zero
  (`game/research/exp/sigoff/bvhrows/archprobe_after_rows.txt`).
- So with every BVH present the car still never completes when its registry LODs are its own rows
  `vimod590_hi/_mid` (renamed Coquette mod-part rows holding the Mustang). With the registry pointing at
  `coquette_hi/_mid` (lodtest + archfix) it completed and drew detailed. **Open question for next session: why
  the renamed own LOD rows are not loadable** (2026-12-17 question, now isolated). Ideas: the renamed rows lack
  something per row (name32, 0xB6F5 content hash, chunk records, their place in the sorted table, the
  registry's per-LOD data), or the registry entry for vimod590 is not read (h64 order in the registry body).
  Quick tests: (a) registry lods = coquette_hi / vimod590_mid / vimod590 (one own row at a time); (b) put the
  Mustang into rows added with `rpf9 add` (fresh rows) instead of renamed ones; (c) compare a renamed row's
  table cells with coquette_hi's (`rpf9 list --json`).

## Why the own LOD rows don't load: content hash 0 (2026-12-20)

- **Step 1(c), table cells compared** (openrage `list --json` now prints every column's cell as `col_73bc`
  name64, `col_b707` name32, `col_ba18` 20-byte row, `col_33f7` 24-byte row, `col_b6f5` content hash;
  `game/research/exp/sigoff/mustang/vehicles_cars_sport.rpf`): `vimod590_hi` / `_mid` / `vimod590` have the
  same dependency and 0xD07A cells and the same w0/w4/pages as `coquette_hi` / `_mid` / `coquette`, and the
  20-byte row's offset field (u32 at +12, start >> 4) points at bodies that start like the Coquette's. Body
  alignment is not it either (1,031 stock rows sit at 16-byte offsets). **The one per-row difference: content
  hash 0xB6F5 = 0** on our three rows (openrage's body replace zeroes it). Of 1,694 entries only 4 have 0: these
  three and the replaced registry `0x9191815442ab1459` (read at mount, not streamed).
- The hash is not checked against the body: `coquette`, `coquette_hi`, `coquette_mid` hold the i8 here and keep
  the stock hashes (same as `game/donor/vehicles_cars_sport/`), and that car loads. So 0 likely means "no
  resource" to the streamer, or every 0 row shares one content id.
- openrage hook `rename --name @sethash:<0xHEX>` writes only that entry's content-hash cell (patch
  `tools/patches/openrage/0007-content-hash-hook-and-column-dump.patch`; binaries kept as
  `bin/openrage-cli.before-coldump`, `.before-sethash`).
- **Test (one change):** the three rows get back the stock hashes of the mod-part rows they were renamed from:
  `vimod590_hi` 0x2AF0B857EC1F653B (was `0x438a67a13298ef09`), `vimod590_mid` 0x8EFFEF4CE09AE990
  (`0xae305847745bf469`), `vimod590` 0xC8BA647BC64C6BAD (`0x860b6b21b742bbc0`). Everything else equal: listing
  diff shows only these 3 cells, bytes differ only at 119,072..127,999 (table). Same size 397,151,712, so the
  index stays. `game/research/exp/sigoff/chash/vehicles_cars_sport.rpf`, uploaded 2026-12-20 06:05 (console
  clock), read back at 6 ranges (table, the three rows, 200 MB, last MB).
- Next start: menu, sigoff, start, `spawn vimod590` after "menu active". Detailed and enterable -> hash 0 was
  the cause (fix openrage's replace/add to keep or make a nonzero hash). Still blocky -> step 1(a)/(b).
  Undo: `game/research/exp/sigoff/mustang/vehicles_cars_sport.rpf`.
- **State found 2026-12-22:** another agent (agy, used by the user on 2026-12-20 11:5x-12:3x local) built on the
  chash test without logging results: `sigoff/align_fix/` (chash sport `rpf9 defrag`ed with openrage patch
  `0008-align-large-bodies-256k.patch`, bodies > 156 KiB on 256 KiB boundaries, 370,412,912; muscle with the
  three BVH rows re-added and given nonzero hashes, 784,315,072), `sigoff/iso_lodtest/`, `sigoff/mustang_lowrow/`
  (low row = real low fragment `newcar2/bodies/sec_low` + coquette's deps + hash), probes `payload/archdiff`,
  `archswap`, `dump2c0`, `fragcheck`, `lodcheck`, `sportloaded` (uncommitted). At 07:04-07:05 console clock it put
  back the known-good set: sport = `newcar2/lodtest`, muscle = `custom/i8tulip/out/tulip`, index =
  `sigoff/ampr_emu.index` (186 files, no `american_final.rpf`), metadata = `newcar3/pack`. Whether chash was ever
  seen in game is not recorded.
- **User (2026-12-22): none of chash / agy's builds ran in game; the lodtest i8 vimod590 did not work either in
  agy's session (cause not known).** Test now: **align_fix** uploaded 2026-12-22 09:36 console clock, game not
  running: sport 370,412,912 (= chash with every body moved by `rpf9 defrag` + patch 0008: same 1,694 entries,
  every table cell but the 20-byte row offsets equal to chash's, all 1,693 row bodies start identical; vimod590
  rows at 0x15980000 / _hi 0x14800000 / _mid 0x15140000 with the stock hashes), muscle 784,315,072 (BVH rows
  vimod590 / _hi / _mid, type 273, 256 KiB-aligned, hashes 0x3DDAF934BFFF96E5 / 0x2DDDF21FCC24FCDA /
  0x60A2031BCC1EBB53, no zero hash left), index `align_fix/ampr_emu.index` (191 files, includes
  `american_final.rpf`, which is on the console). Read back at 4 ranges each and the index whole. Two changes
  against the Dec 19 Mustang set (content hashes and 256 KiB layout), the user's call. Menu and sigoff were sent
  before the upload, waiting for the game.
- **align_fix in game (2026-12-22): still blocky, but the user can get in now** (not possible on 2026-12-20 with
  zero-hash rows). archprobe (`.../scratchpad`, not kept): vimod590 +0x58 own fragment, +0x78 0x04405797 (own
  `.pbft` from the muscle archive); +0x264/+0x284 pairs: coquette (0x5DD, 0x5FD) / (0xC48E, 0xC8B8), vimod590
  (0x1352, 0) / (0x28628, 0); the record has no ref to coquette_hi/_mid slots, so the HD model is looked up by
  name when needed.
- **+0x2C0 is not the LOD link:** `payload/dump2c0` (agy) shows coquette's +0x2C0 = 3 x {h64 coquette, count,
  ptr}, +0x2D0 = 33 u16 (colour-like), +0x2E0 = 3 lists of 201/153 items: variation data keyed by the car's
  h64 (carvariations-style), empty for vimod590.
- **Loaded models** (`payload/sportloaded`, agy; `payload/bvhloaded`, new, read-only, prints the module array
  pointer per slot): `vimod590` (row 871, a renamed row) **is loaded**, `vimod590_hi` / `_mid` **are not**;
  `coquette`, `coquette_hi`, `coquette_mid` are. So renamed rows load; the hi/mid are never requested. Module 17
  (`.pbft`) shows ptr 0 for every slot, the Coquette's too (other storage), so it says nothing about the BVH.
- **archswap (agy): vimod590 +0x78 := coquette's 0x04404238, new spawn: no change at all.** The BVH source is not
  what keeps it blocky.
- **The blocky car is the Coquette's own low model:** the user, sitting in vimod590 with no other Coquette around,
  sees a low-poly Coquette, not the Mustang that row 871 (loaded) holds. So `coquette`, `coquette_hi`,
  `coquette_mid` are loaded for vimod590, the Coquette's low model is drawn, and its own hi/mid are never asked
  for.
- **Test 1(a) (one change) uploaded during play 2026-12-22 ~09:5x console clock:** registry body
  `0x9191815442ab1459`, vimod590's lods[0] (body offset 0x24578) h64 `vimod590_hi` -> `coquette_hi`; lods[1..2]
  stay `vimod590_mid` / `vimod590` (coquette's lods array is at 0x24560). Written with `rpf9 patch` (tables
  byte-identical to align_fix), 8 bytes differ (file 0x15924578..7F). `game/research/exp/sigoff/lod1a/`,
  370,412,912 (index unchanged), read back at 4 ranges. Detailed near (the i8 from coquette_hi) -> the car does
  use its registry entry and the `vimod590_hi` row is refused; blocky -> the registry entry is not used at all.
- **User: one vimod590 spawn showed the i8, later ones the blocky Coquette** (same game run, pid 110, so lod1a's
  registry was not active; vimod590's registry entry still named `vimod590_hi`). The i8 is `coquette_hi` in
  this build. So vimod590 uses **the Coquette's model set** (low `coquette` = the blocky car, `coquette_hi` when
  it happens to stream in), never its own registry entry; the 2026-12-19 "detailed vimod590" was the same. lod1a
  is useless (its hi = coquette_hi too) and was replaced before any start.
- **Test now (one change against align_fix): the name record** (`game/research/exp/label/meta/
  vehicle_metadata.rpf`, 10 bytes from `newcar3/pack` at file 0x9A7D97D..87: joaat vimod590 x2 + VIMOD590_MAKE),
  the link most likely tying vimod590 to the Coquette's set. Uploaded during play with align_fix sport back,
  both read back at 4 ranges. Mustang (detailed) -> the record was the link; blocky/crash -> look at the
  definition's joaat 25x (kept as coquette's) next.
- **Name-record test result (2026-12-22): every vimod590 spawn low poly, and the user cannot get in** (same as
  2026-12-20 17:2x, now without the zero-hash confound). So the record's joaat("vimod590") breaks the car's
  completion (the record links joaat-keyed data: seats/layout/handling are the Coquette's under
  joaat("coquette")), and is not what ties the model set to the Coquette. Reverted during play:
  `newcar3/pack/vehicle_metadata.rpf` back, read back at 4 ranges. Console now: align_fix sport + muscle,
  191-file index, `newcar3/pack` metadata, Ford/Mustang text.
- Open for a later session: where the draw picks the Coquette's model set for vimod590 (the archetype's +0x58 is
  its own fragment, its row 871 is loaded but not drawn). Ideas: the definition's 25 joaat("coquette") values
  (split them: name record back to coquette, but which field links seats vs models), or the instance's
  model refs (read a spawned vimod590 entity, not the archetype).

## Real Vehicles Pack (Politohh/gta6-real-vehicles-pack): licence check fails, stopped (2026-12-22)

- Goal was to bring the pack's cars to the PS5 through our import pipeline (branch `pack-cars`). Step 1 is the
  licence check. It was read through the GitHub API only: nothing was downloaded and nothing from it was run.
- **What the repo holds:** a README, VEHICLES.md, 16 screenshots, and install/toggle/uninstall scripts. **No model
  files** (.glb/.fbx/.yft/.ydd). The release `v1.0.0-wip` holds `levels.o6tail.part1/2` (2 x 1.79 GB),
  `pack-extras.zip` (129 MB) and `SHA256SUMS.txt`: an OpenSix Lite overlay for the **Xbox Series 1.0.2.1**
  `levels.rpf` / `packs.rpf` under Vodka (PC loader chain), with an `xinput1_4.dll` loader and a Kerosene spawn list.
  Each car is a replacement over a stock car (e.g. Corvette C7 on `coquette`, Viper on `banshee`).
- **Licence:** no LICENSE file, no licence on the repo (`license: null`), and none in the release notes or
  VEHICLES.md. The README says all 157 models were made by **other authors on GTA5-Mods.com and GTAinside.com**
  ("if you are an original author and would like your model ... removed, please open an issue"). So the
  packager has no rights of their own to grant. Each car comes under its original author's terms, and most
  GTA5-Mods cars do not allow reuploads or conversions without permission.
- The overlay is also a patched copy of Rockstar's archives, which our README rule already rules out sharing.
- **Result: stopped at step 1.** Nothing was fetched, and no recipes or UI were made. A legal path would go car by
  car: take a model from its original author's page whose terms allow use and conversion, and make a recipe for it
  (a recipe holds only a link and a hash, never the model).

### Local use only: the pack fetched and read (2026-12-22)

- User: the pack is for **their own local tests** of how these cars look through our pipeline; nothing made from
  it is shared or committed. Fetched into `game/packs/real-vehicles/` (git-ignored): `repo/` (shallow clone,
  scripts not run), `release/` (`pack-extras.zip` unzipped to `extras/`, `levels.o6tail` = part1 + part2, all
  SHA-256 as in `SHA256SUMS.txt`, 3,581,246,160 bytes).
- **Format (OpenSix Lite):** `mods/opensix-lite.txt` lists 1,103 lines in 9 packs: `redirect <archive id> <record at>
  <chunk row at> <20-byte resource record> <kind> <chunk words>` (670) and `add <archive id> <kind> <chunk words>
  <column>=<cell> ...` (402, all into `1219834F87086CD0`, the pack's textures). Columns are our RPF9 columns
  (`73bc` name64, `ba18` 20-byte row, `d07a`). The 20-byte record: u32 system size, u32 graphics size, u32 stored/16,
  **u32 offset/16 from the start of its nested archive inside the Xbox `levels.rpf`**, type byte at +16.
  `levels.o6meta` keeps the Xbox `levels.rpf` size (76,155,065,056, as in OpenSix's extents list) and header.
- Archive ids are nested-archive header ids (the 8 bytes at +0x10, outside the signature), not names: none matched
  hash64 of any path form (our levels concat names are `hash64("levels/americas/vehicles/<archive>")`).
- **Bodies found without the Xbox archive:** each stored body in the tail starts 16-aligned with 16 zero bytes and a
  zlib header (974 marks). Per archive, the base K with `offset - K = tail position` was solved by voting: every
  type-3 row of all 20 archives lands on a mark. Chunk words decode as RPF9 chunk format 2; every body inflates to
  exactly system + graphics size.
- **Each body names itself** (`coquette_hi.#ft` in its virtual section): 534 bodies, 178 models (157 cars plus
  pickup-bed variants), each with low / `_mid` / `_hi`. On our donors' own slots: `coquette` = **Chevrolet Corvette
  C7 Stingray**, `tulip`, `tulip2`, `bogan`.
- **The Xbox fragment is the PS5 layout:** wrapped as our patch-0005 `VIMODSEC` loose form, `rpf9 add`ed to a copy of
  the tiny `vehicle_common.rpf` and exported with `rpf9 export --as open`, openrage reads skeleton (358 nodes, GTA
  vehicle bones), materials and 12 embedded textures. `rpf9 replace` refuses headerless rows ("replace it with its
  loose form"); `add` takes VIMODSEC.
- First export: 16 of 36 geometries "without positions". With a debug print (`VIMOD_DEBUG_GEOM=1`): every vertex
  buffer and declaration passes; **the index buffers set bit 30 (per-meshlet bone words) but leave those words out**:
  the length matches the measured layout exactly without them (e.g. m 496, t 57,017, list 61,446: 89,728 words =
  3 + 4m + t + list/2, padded). Two geometries also have one triangle whose meshlet bits name meshlet 0 inside
  meshlet 1 (word 0x00008080, at triangle 128). openrage patch **0009** (`tools/patches/openrage/0009-read-pack-bodies-meshlets.patch`):
  with `VIMOD_PACK_BODIES=1` both are accepted; stock reads unchanged. Old binary kept as `bin/openrage-cli.before-packs`.
- Result: the pack's `coquette_hi` exports with all 36 geometries, 176,473 vertices: a clean Corvette C7 (doors,
  bonnet, mirrors, badges, quad exhausts, suspension; no wheels: they are separate models, and our build keeps the
  donor's). 5.8 s per car.
- `tools/import/pack_cars.py`: `index` (rows, marks, bases, names -> `index.json`, `cars.json` with title, class,
  source link from VEHICLES.md, donor by class: super/sports/sports classics -> Coquette, muscle -> Tulip,
  sedans -> Bogan, SUVs/off-road/bikes none yet), `list`, `export <car> [--lod]` -> `<pack>/cars/<car>/<car>_hi.gltf`.

### Corvette C7 (pack `coquette`) built on the Coquette and installed (2026-12-22, 16:xx)

- **GTA VI materials:** the export names materials `shader_N` with the GTA VI shader hash in extras. On the C7:
  `4AA38282` (the shared vehicle shader, 57k triangles) holds paint (material index 0 in COLOR_0.w) and the cabin
  (185, 46, 195, 192, 173), `5A693BBE` (141k, carried textures) the black trim, carbon roof, underside and much of
  the cabin, `FA9CC069` glass, `03B27476` lamps, `389206D1` lenses, `29648098` the tail-lamp housings. Rendered
  coloured by shader (scratchpad renders) to check.
- **`tools/blender/pack_car_glb.py`** (7 s): bakes the skin, keeps the GTA frame (front +Y, +X right), ground =
  hubs - 0.34 m, empties `wheel_lf/rf/lr/rr` at the wheel bones, materials named by role (`paint`, `interior`,
  `glass`, `lamp`, `lens`, else `trim_<hash>` / `trim_4aa_<index>` for Guess roles to place). Prepare model is not
  used: it finds hubs from tyres, and GTA VI fragments have none (wheels are separate models).
- Our scan takes **one material per object** (each object's first slot): the first try gave Guess roles 3
  materials. The converter now splits by material, and by **part from the bones**: each face's vertices' bones
  and their ancestors (`door_dside_f` / `door_pside_f` / `bonnet` / `boot` / `mirror_l` / `mirror_r`; windows and
  door cards hang under the doors) -> objects `<part>__<material>`. On the C7: doors 12,937 / 12,394 faces,
  bonnet 8,365, boot 5,962; the mirrors are skinned to the doors (door-mounted, they open with them).
- New map key **`parts.by_object`** {object prefix: part}, read first in `model_map.part_of` and
  `model_car_groups.part_of` (same rules; checked in `check_map`). `pack_cars.py prepare <car>` writes it and turns
  off the box for each part the bones found (the boxes would add body pieces). Without by_object nothing changes.
  (`project.py validate sample` fails on a missing `bonnet.objects` with or without this change: older map.)
- `pack_cars.py prepare coquette` -> car `pk_coquette`: export, convert, project, scan, map, Guess roles in 21 s;
  validate: no errors (only the i8 interior-colour note). Guess roles: paint, interior, glass, lens, lamp by name,
  engine-bay trim by place, rest black.
- **The car on the console is `c7pack`**, the same model with a hand-tuned box map made before by_object (bonnet
  box y_min 0.6 / z_min 0.55 / centre 0.4, boot y -2.15..-0.85 above 0.9 m so the tail lamps stay, mirror centre
  y -0.1..0.5, `trim_29648098` -> lamp). Build on `coquette_hatch`, 5 min: **checks PASS, triangle check PASS**,
  bonnet, boot and both doors cut; lattice WARN (bonnet 287 / boot 219 vertices past 2 cm of the donor's cells).
- **Console set back to no-sigoff** (the align_fix tables need the signature check off): sport = c7pack
  370,294,544 (stock size), muscle = `custom/i8tulip/out/tulip` 825,162,848 (stock tables), index =
  `game/ampr_emu.index.console-before` + sport entry - the sedan entry (no sedan file on the console any more; a
  listed missing file crashes the game) = 185 files, `game/custom/c7pack/console/ampr_emu.index`. The metadata,
  label and BVH backports stay on disk but are no longer indexed. All three uploaded with
  **`tools/console/put_verify.py`** (new: upload, size, 1 MiB ranges start / spread / end compared): read-back PASS.
  Undo: `game/research/exp/sigoff/align_fix/` (sport, muscle, index).
- Menu sent 16:2x: it attached at once ("menu active"), so the game was running on the old set. Waiting for the
  user: restart, spawn a Coquette.

### C7 in game (2026-12-22, 16:19-16:20 console photos)

- **The pack's Corvette C7 drives in game on the Coquette, signature check on:** whole C7 body, the Coquette's
  wheels, silver paint, doors open, headlights work (the user's first look said no; on a later spawn they did).
  Screenshots `game/screenshots/c7pack/20261222_161948_*.png`, `_162005_*.png` (from .jxr).
- Spawns from the PC (`/api/menu` `spawn coquette`): the first answered busy (spawning); two later ones answered
  not busy; the user saw new cars at least once. Not looked into yet.
- **Gap in the door:** a see-through slit in the upper rear of each door, under the window. The built `coquette_hi`
  (exported from our archive, rendered with backface culling like the game) has it; the converted source does
  not. Cause read from the build log: `paintdoor` was **vertex-bound** (2,623 of 2,712 vertices for 2,417
  triangles; source 7,976 vertices for 10,732 triangles). GTA meshes repeat vertices along every UV / normal seam,
  so the budget is spent early, and the collapse thins each side of a seam on its own, which can pull a seam open
  (the slit runs along the door's crease).
- **Test (one change): weld 0.1 mm per object in `pack_car_glb.py`** (176,918 -> 132,512 vertices; door_d paint
  2,161 vertices for 4,040 triangles). Side effect: the converter now also splits objects by part (the c7pack box
  map does not read object names). Previous build kept as `game/custom/c7pack/vehicles_cars_sport.v1.rpf`.
- **Weld result:** build 2 (welded source, same map): `paintdoor` 8,245 -> 2,675 triangles (still vertex-bound,
  2,613 / 2,712), checks PASS, triangle check PASS, lattice WARN as before. The built `coquette_hi`, rendered
  one-sided: **the door slit is gone**. Installed 16:4x with `import_car.py install` (now reads back): PASS. Not yet
  seen in game.
- `import_car.py install` now: reads the upload back (`tools/console/put_verify.py`, 6 ranges) and stops on a
  mismatch; `ensure_index` rewrites our entry when its size differs (a grown test archive's size stayed listed);
  `.installed.json` keeps the car each install replaced (`previous`), for "put the previous car back".

### Car packs page and user guide (2026-12-22, evening)

- Web UI **Car packs** (left column; `?page=packs` also opens it, any page works that way now): the pack (read it,
  make the missing pictures), **On the console now** (per donor archive: our car, the one before it, Put the stock
  car back / Put <car> back), and a card per car: picture, stage (not prepared / prepared / built / build failed /
  on the console), donor picker, original mod page, **Prepare** (`pack_cars.py prepare`), **Build** (the existing
  `build_project`), **Upload** (the existing `install`, with read-back), **Map**. `GET /api/packs`,
  `GET /api/pack/thumb`, `/api/run` actions `pack_index`, `pack_thumbs`, `pack_prepare`. Checked on port 8777
  with headless Edge; the user's 8765 restarted on request.
- Donors: only the Coquette and the Tulip have model budgets, so sedans, coupes, SUVs and off-road cars go on the
  Tulip ("rough fit" on the card); motorcycles have no donor.
- `pack_cars.py thumb` / `thumbs`: `render_model.py` front34 shows these cars from behind (the export keeps GTA's
  frame), so the thumb is now its rear34 view; the first batch (started earlier) is rear views.
- User guide: `docs/CAR_PACKS.md` (what to click, times, undo, what carries over).
- **Next (user, 2026-12-22): a simpler end-user path: two ELFs.** A car installer ELF, sent first, rebuilds the car
  archive on the console from the user's own game files plus a **car patch** (only the bytes our build changes),
  writes the backport and the index entry; then the menu ELF as now. No PC tools for the end user, and no
  Rockstar data shared. To start in a new session.

## Car installer: car patch and VehicleMods_Cars.elf (2026-12-22, evening)

Branch `car-installer`. Goal: two ELFs for the end user, no PC tools: `VehicleMods_Cars.elf` rebuilds each car
archive on the console from the user's own game files plus a car patch, then the menu ELF as now.

- **Step 0, C7 door gap in game:** the user has not looked yet (asked 2026-12-22 evening).
- **Step 1, car patch (`tools/import/make_patch.py`, format `VIMODPT1` v1):** header (magic, version, stock and
  result size, stock and result sha256, the stock archive's offset in its container, app0_path, container, car,
  donor), then the changed byte ranges (at most 1 MiB each, zlib when smaller). `make <car> [--donor]` reads
  `game/custom/<car>/out/<donor>/<archive>` and the stock `game/donor/...`, checks the stock size and sha256
  against the profile and refuses builds of another size; `apply` (PC test) checks the stock sha256 and the
  result sha256 (temp file, then rename); `info` prints the header.
- **C7 (`c7pack` on `coquette_hatch`): 4,298 ranges, 24,562,893 changed bytes (6.6% of the archive) ->
  `c7pack.vmpatch` 3,993,334 bytes.** `apply` on the stock archive gives the build byte for byte (`cmp`, result
  sha256 `456517fa...`). Make + apply: a few seconds each.
- Merge gap: with 256 bytes, 1,260 ranges and 3,959,698 bytes, but 10% of the range bytes equal the stock
  (gap fills and chance matches). Now 16 bytes (about one range header): almost the same size, fewer stock bytes
  along. Tried storing build XOR stock instead: 14,987,780 bytes, and worse, every byte we set to 0 (blanked
  parts) is then the stock byte itself. Dropped.
- What a patch still carries: the bytes of every resource our build rewrote, which can include donor data we
  write back re-laid (kept slots, vertex data moved by the transplant). It holds no whole stock archive and no
  unchanged resource. `game/` is git-ignored, so patches stay out of git; pack-car patches are local only.
- Header now also holds the title id and game version (six strings, header 120 bytes): C7 patch 3,993,357 bytes.
- **Step 2, `VehicleMods_Cars.elf` (`payload/carinstall`, 793,288 bytes with the emulator inside):**
  `core.h` is plain C + POSIX (SHA-256, a zlib inflate of our own, as the SDK has neither zlib nor libmd;
  patch load and streamed apply; AMPRIDX3 read / edit / write, same sort and hash table as
  `build_ampr_index.py`), so `test_pc.c` runs it on the PC. `main.c`: refuses while `eboot.bin` runs; reads every
  `*.vmpatch` in `/data/vimod/cars/` (any bad patch, or two patches for one archive: nothing done); per car: skip
  if the backport already has the result sha256; free-space check; reads `levels_concat.rpf` at the patch's
  offset from the first of `/mnt/sandbox/<tid>_000/app0`, `/mnt/sandbox/pfsmnt/<tid>-app0-patch0-union`,
  `.../<tid>-app0` that is big enough (a stock sha256 mismatch tries the next); writes `<backport>.vmtmp`, fsync,
  rename; then the index entry with the result size (index built from a walk of the game folder if the console
  has none); emulator written to `/data/shadowmount/fakelib/` only when missing. Removing: a file `uninstall`
  in the folder puts the stock car back for every patch there, `<car>.remove` for one car (index entry first,
  then the file); stateless, so the flag stays until the user deletes it. Log: `/data/vimod/cars/install_log.txt`,
  klog lines `[vimod carinstall]`, a notification per step.
- PC checks (gcc in Docker): apply of `c7pack.vmpatch` on the stock archive = the build (`cmp`, 7 s); index
  unchanged round trip, remove entry, and add + replace entries all byte for byte the same as
  `add_ampr_index_entry.py`; a changed stock byte -> "not the one the patch was made for", a changed patch byte ->
  "does not unpack", a cut patch -> "bad range". Imports (`pread`, `statfs`, `sceKernelDebugOutText`,
  `sceKernelSendNotificationRequest`) are all in the SDK's libkernel_sys.
- Build: `MSYS_NO_PATHCONV=1 docker run --rm -e OUT=VehicleMods_Cars -v "$PWD:/work" -v vi-ps5sdk:/opt/sdk
  debian:trixie sh /work/payload/build.sh carinstall`, copied to `payload/VehicleMods_Cars.elf`.
- Open question for the test: the game files are mounted under `/mnt/sandbox` while the game runs (seen now:
  `PPSA38500_000`, `pfsmnt/PPSA38500-app0`, `-app0-nest`, `-app0-patch0-union`); whether any stays after the game
  is closed is not known yet.
- **Step 3, console test (2026-12-22, about 11:20-11:30 console clock):**
  - With the game closed, `/mnt/sandbox/pfsmnt` is empty and `/mnt/sandbox/PPSA38500_000` is gone: **the game's
    files are readable only while it runs.** So (one change, rebuilt 793,328 bytes): installing needs the game
    running (GTA VI has no main menu; at the loading screen is fine), removing needs it closed (it reads no game
    files, and a listed file that disappears in play would crash). The end of an install says: close the game,
    send the menu, start again (the emulator reads the index at launch).
  - `import_car.py restore --donor coquette_hatch` (game closed): index 185 -> 184, sport backport deleted.
  - `c7pack.vmpatch` uploaded to `/data/vimod/cars/` (put_verify PASS). Installer sent with the game closed:
    parsed the patch on the console and refused ("start GTA VI ... then send again"). Menu sent, game started.
  - **Installer sent at the loading screen: installed in under 15 s.** Read `levels_concat.rpf` from
    `/mnt/sandbox/PPSA38500_000/app0` at 196,090,934,608, stock sha256 ok, wrote the backport (result sha256
    `456517fa...` matches), index entry added (185 files), emulator already present.
  - From the PC: `put_verify.py --check-only` against the local build: **read-back PASS** (6 ranges). The index
    the installer wrote is **byte for byte** `game/custom/c7pack/console/ampr_emu.index` (the one made by hand
    with the Python tools).
  - Game closed, menu sent, game started: **the C7 spawns as the Coquette, and the door gap is gone** (user,
    2026-12-22). This answers step 0 too: the weld fixed the slit in game. The whole chain works: patch ->
    installer on the console -> game.
  - User feedback on the flow: the restart after installing is confusing ("should everything be done first
    itself?"). It stays for now (the game's files are mounted only while it runs; the emulator reads its index
    early in loading). Open: a way to get the patch onto the console without an FTP program.
- **Step 4, user guide: `docs/INSTALL_CARS.md`** (the two ELFs, where patches go, add / play / remove, one car per
  stock car, messages and what to do, a line for car makers).

## Docker build for everything, and car patches in the web UI (2026-12-22, evening)

- **`docker/ps5sdk.Dockerfile`** -> image `vimod-ps5sdk:0.42` from public pieces: Ubuntu 24.04, clang/lld 18.1.3,
  ps5-payload-sdk **v0.42** release zip (it now ships libc++). Same compiler and the same SDK `libc.a` /
  `libc++.a` (sha256) as the private `evo-player/ps5-dev:llvm18-sdk-v0.42` image used so far.
- **`docker/build.sh [--all]`**: builds the emulator, the menu, the car installer (bundling the emulator it just
  built, `-DSPRX_PATH`), closefix / firstperson / sigoff, and with `--all` openrage-cli, into `dist/build/`; the
  player files into `dist/release/` (`VehicleMods_Cars.elf`, `VehicleMods_Menu.elf`, `INSTALL_CARS.md`,
  `SHA256SUMS`). **34 s from clean** without openrage. It leaves `bin/` and `payload/` alone (the build scripts take
  `AMPR_OUT` / `MENU_OUT` / `OPENRAGE_OUT`; `payload/build.sh` skips its apt and SDK download when
  `PS5_PAYLOAD_SDK` is set). `dist/` is git-ignored.
- Byte checks: **menu** from the public image = menu from the evo image, byte for byte (both from today's
  source). It differs from `payload/VehicleMods_Menu.elf` (5,594 bytes), which was built a minute before menu
  patch 0009 was committed. **openrage-cli** = `bin/openrage-cli` byte for byte. The **emulator** differs on every
  build, even twice on the same image, so it can't be compared by bytes (same size, 636,080). The installer from
  the image is 792,304 bytes (the debian clang 19 build was 793,328).
- **Not yet run on the console:** the `dist/` menu, emulator and installer. The tested files stay in `payload/` and
  `bin/` until then.
- Pitfall found: `make clean` in the menu's tree deletes `include/natives.hpp`, a committed file (restored with
  git). The build script now only removes `build/`.
- `.gitattributes`: `*.Dockerfile` LF as well (`*.sh` already was). A Windows text-mode rewrite had put CRLF in
  the working copies, and `sh` in the container fails on `set -e\r`.
- **Web UI, Install page:** new card "Or as a car patch": **Make car patch** (`/api/run` `make_patch`:
  `make_patch.py make <car> --donor <its donor>`, refuses without a build), **Copy patch to the console**
  (`put_patch`: `put_verify.py` to `/data/vimod/cars/<car>.vmpatch`, with read-back), **Send car installer**
  (`payload` `cars` = `payload/VehicleMods_Cars.elf`, confirm: game running, restart after), plus a note to share
  only patches of models one may share. Checked on port 8777: c7pack patch made (exit 0, 3,993,357 bytes),
  copied with read-back PASS, unknown car refused, the card drawn (headless Edge).

## Feasibility: the whole car build on the console, no PC for players (2026-12-22, evening)

Question (user): one ELF that serves a web page listing recipe cars; the player picks one, the console builds
it, the game restarts, with no PC at all. Checked against our code; nothing built yet.

- **Web page from an ELF:** yes. Payloads open TCP sockets (our menu's remote on 9045, ShadowMount+'s web API on
  10101). The player opens `http://<ps5>:<port>` on a phone (or the PS5's browser where it can be reached).
- **Restart the game itself:** likely. `payload/killgame` already ends the game; launching it again needs a
  system-service launch call (homebrew launchers do this; not tried here). That would also hide the restart the
  user found confusing.
- **Model download on the console:** HTTPS through the SDK's `libSceHttp` / `libSceSsl` stubs, or a bundled TLS
  library. Many model pages need a login (Sketchfab gives downloads only to signed-in users or by API token), so
  the page should also take an **upload from the phone**. glTF only: GTA V add-ons come zipped / rar'd in GTA V
  RPF7 archives with their own keys, far more to port.
- **The build itself is the big part.** What Blender does in a build is small: glTF import, triangulate, weld
  (`remove_doubles`), delete, and **DECIMATE** (collapse) in `model_car_groups.py` / `gta5_car_groups.py` /
  `prepare_glb.py`. Portable C/C++ replacements exist (cgltf for glTF, meshoptimizer's simplify for the
  decimation, both MIT). Our own steps (`model_car_groups.py` 634 lines, `transplant_groups.py` 392 with numpy,
  `fit_parts.py`, mid model, coronas, blank parts: about 2,000 lines of Python) would be ported to C++.
- **openrage** is the largest unknown: 83,000 lines of Rust (the RPF9 scan alone 3,649, `rpf9 import` 1,461,
  `export` 1,582, plus geometry encoding). Options: cross-compile the needed part for the PS5 (Rust has a FreeBSD
  target, and the payload SDK's libc is FreeBSD's; untested), or rewrite only what an in-place import needs.
  The archive keys come from the eboot, which the console has.
- Results would differ from PC builds (another decimator), so recipes' `expect` counts and byte checks need a
  console variant. Memory: a 500k-triangle model in a payload process while the game runs (its files are mounted
  only then) is not measured.
- **Verdict:** possible, but large: web page, download / upload and auto-restart in days to a couple of weeks;
  the console build engine (C++ port of our pipeline plus an openrage subset) months. A path that pays off on the
  way: first take Blender out of the PC build (cgltf + meshoptimizer in Python bindings or a small C++ tool), which
  is also the portable core for the console.

## Player experience, step 1: the installer gets a web page (2026-12-22, evening)

- `VehicleMods_Cars.elf` now **stays running with a web page on port 9050** (`http://<console>:9050`, made for a
  phone): game running or closed, one card per patch in `/data/vimod/cars/` (car, donor, game version, state:
  in your game / not installed / another car on this donor / checking), **Install** (game running),
  **Put the stock car back** (game closed), **Delete file**, an **upload** button for a `.vmpatch` from the
  phone (checked with the full patch check before it is kept), the log, and Stop.
- State "in your game" = the backport's sha256 equals the patch's result sha256, hashed on a worker thread and
  cached by size and mtime. Jobs run one at a time on the worker; the page polls `/api/state` every 2 s.
- Sending the ELF still does what it did before (install patches not on the console when the game runs;
  `.remove` / `uninstall` with the game closed), now quietly when there is nothing to do. Sent again while one
  copy runs, it asks that copy to do it (`POST /api/autorun`) and exits ("already running").
- Files: `payload/carinstall/page.html` -> `page.h` (`make_page.py`, generated, committed), server and worker in
  `main.c` (826,672 bytes).
- **First send: the server died at once** (connection refused; the log stopped after the start line). Cause: the
  worker thread's default stack; it keeps the car list (about 32 KB) on its stack. **Fix (one change): 2 MB stack
  via `pthread_attr_setstacksize`.** Then on the console (game running): `/api/state` lists `c7pack.vmpatch`
  state 1 (installed, checksum matches); page served; upload of random bytes -> "not a car patch"; upload of
  a copy of the C7 patch -> kept and listed (state 1); `delete` with `..%2F` refused; delete of the copy ok;
  second send -> "already running", the first copy did the autorun. Phone-size screenshot (headless Edge,
  420 px; the right edge looks cut, likely the headless minimum width: check on a phone).

### Step 2: the page restarts the game, and the menu comes with the installer (2026-12-22, evening)

- **The menu ended the page:** vice-mod-menu ends every process named `payload.elf` when it starts (its
  previous copy), and payloads run under that name. **Fix: `sceKernelSetProcessName("VehicleModsCars")`** at start
  (the page shows the name: `comm`). Then the menu sent with the page running: it ended only its own old copy
  (PID 231, `payload.elf`), the page stayed up.
- **Restart GTA VI** (button on the page, `POST /api/restart`): `sceSystemServiceGetAppIdOfRunningBigApp` +
  `sceSystemServiceKillApp` (SIGKILL after 30 s as a fallback), then the **bundled menu** (`MENU_PATH`, default
  `payload/VehicleMods_Menu.elf`, incbin) is sent to the console's own ELF loader on 127.0.0.1:9021, then
  `sceLncUtilLaunchApp("PPSA38500", NULL, {size, foreground user, 0, 0, 0})`. Libraries:
  `LIBS=-lSceSystemService -lSceUserService` (new `LIBS` in `payload/build.sh`). ELF 1,318,792 bytes.
- **Console test (user watching):** kill rc 0 (app id 0xa018), menu sent (499,440 bytes), launch rc 0xc018, game
  up again: "GTA VI restarted". **User: the game closed and came back by itself.** The menu attached by itself
  afterwards (its remote on 9045 answers with the menu tree). Skipped intro logos and the menu in game were
  not confirmed by the user.
- So a player sends **one ELF**: the installer brings the menu along and restarts the game with it.
  `docker/build.sh` now bundles its own emulator and menu into the installer.

### One-tap Install / Remove, and a new car for the phone test (2026-12-22, evening)

- **Install** now does it all: if the game is closed it starts it (bundled menu first), waits up to 2 min for
  the game's files, installs, and **when it wrote the file, restarts the game**. **Put the stock car back**: closes
  the game if it runs (a listed file that disappears in play would crash it), removes, starts it again. The
  page confirms before closing a running game. Sending the ELF (autorun) still never starts or closes the game.
  Deployed (1,318,864 bytes); the user chose to test adding a new car rather than the removal.
- New test car: pack `gauntlet4` (Challenger Hellcat) **does not export**: openrage stores its body instead of
  converting it ("1 native"); the same for `gauntlet5`, `dominator`, `stallion`. `vamos`, `phoenix`,
  `dominatorclassic`, `buccaneer` export. Not looked into.
- **`pk_phoenix`** (pack `phoenix`, 1977 Pontiac Firebird Trans Am) prepared on the Tulip and built: checks PASS,
  triangle check PASS, lattice WARN (doors up to 32 cm and boot 15.7 cm past the donor's cells). Patch:
  8,793 ranges, 36,882,218 changed bytes (4.5% of 825,162,848) -> **2,183,466 bytes**; `apply` gives the build byte
  for byte. Sent to the user's devices for the upload from the phone (pack car: local only).
- **Phone test, new car (user):** uploaded `pk_phoenix.vmpatch` on the page, tapped Install: written, result
  sha256 matches (`e0fc2c68...`), index already listed the muscle archive with the same size, game restarted by
  itself. **The Tulip is the Firebird in game.** The i8 that sat on the Tulip is replaced.
- **Bug:** after an upload the card stayed "Checking…" (no job started the check of the donor's current file).
  Fix: an upload starts a refresh job. Also new: **Spawn in game** on installed cards (game running):
  `POST /api/spawn?model=<donor model>` -> our menu's remote on 127.0.0.1:9045 (`spawn tulip` /
  `spawn coquette`; the page maps donor profile -> model), model names checked (`bad;x` refused).
  ELF 1,318,928 bytes. **User: Spawn in game gave the Firebird.**
- `docs/INSTALL_CARS.md` rewritten for the one-ELF web-page flow (start, add, spawn, remove, no-phone fallback, messages).

### Firebird: hood decal and hood, and a checklist on the page (2026-12-22, evening)

- **In game (user, shot `game/screenshots/pk_phoenix/20261222_210833.png`):** dark blocky patches on the hood,
  and the hood does not open (the prompt says it did; the boot opens).
- Causes: (1) the pack's decal material `trim_412da645` (shader 412DA645: the hood bird, stripes, badges; 440
  faces on top of the hood, also on the doors) was mapped to `black`, so the decal's quads drew as dark
  patches. The donor's slots cannot carry the decal texture. (2) The build said "No bonnet piece": the hood is
  its own island (2,008 faces, x ±0.73, **y 0.49**..2.14, z 0.75..0.95) and the shaker scoop another (892 faces,
  0.34 m wide), but the bonnet rule wanted y_min 0.9 and min_width 0.6. The Firebird has no bonnet bone (the C7
  did), so `parts.by_object` only had the doors.
- **Map change (`models/pk_phoenix.json`, git-ignored):** `trim_412da645` -> `drop`; bonnet `y_min` 0.45,
  `min_width` 0.3 (two changes in one build: they touch different things and can be told apart in game).
  Rebuild: bonnet 2,900 triangles (hood + scoop) on `bonnet_mesh`, hinge moved 0.162 m to y 0.525, checks PASS,
  triangle check PASS, lattice WARN in 4 parts. Patch 2,179,427 bytes, uploaded to the page (card: "another car
  on this donor", i.e. the first Firebird build). Waiting for the user to tap Install.
- **Checklist on the page** (user): ShadowMount+ installed (`/data/shadowmount`) and running (port 10101), GTA
  VI installed (`/user/app/PPSA38500`), AMPR emulator and game file index (else "made with your first car"),
  free space >= 1 GB, mod menu (port 9045 with the game running). Folded "Checklist: all set", or opened with
  "N to fix" and a hint per missing item. On this console: all seven pass (979,364 MB free).

### Test setup: install without restart (2026-12-22, evening)

- Question (user): can a car be patched in without a restart? A first car on a donor needs one (the emulator
  reads its index at game start). For a donor it already serves, maybe: the game streams models from the file.
  Unknowns: does the emulator keep the backport open (then a rename leaves it reading the old file), and does the
  game keep the model in memory.
- **One change:** `Install without restart (test)` (`/api/install?live=1`, card button when another car is on
  the donor and the game runs): only if the index already lists the archive with this size and the backport
  has that size; builds into the temp file and checks the result sha256 as before, then **writes only the
  1 MiB blocks that differ into the existing file** (pwrite, fsync), checks the file's sha256, no rename, no
  restart. ELF 1,319,144 bytes.
- The fixed Firebird was installed by the user with the normal Install (restart) before the test was ready:
  result sha256 `1ec1623f...`. Test car instead: **`i8tulip.vmpatch`** (the i8 on the Tulip, 2,720,781 bytes,
  8,877 ranges), uploaded; card "another car on this donor".
- **Result: it works.** Game running, Firebird on the Tulip, user away from it; Install without restart (test)
  on `i8tulip.vmpatch`: **18 MiB blocks changed in place**, file sha256 checked; then Spawn in game (`spawn
  tulip`, twice): **the user sees the i8**, no restart, no crash. So the emulator / game read the backport's
  current bytes when the model streams in again (the in-place write is what makes it visible; a rename was
  not tried live). Only a swap on a donor that the emulator already serves; one test, with the old car unloaded.
- **Now the default (user):** Install writes in place without a restart whenever the emulator already serves the
  donor (game running, index lists the archive with this size, backport present, emulator present), decided
  after the game is up (Install still starts a closed game first). Otherwise (first car on a donor, or the
  emulator just installed) it writes a new file and restarts the game as before. The test button and
  `live=1` are gone; the confirm text follows the card ("another car on this donor" + game running: no
  restart). ELF 1,319,104 bytes, deployed.

### Stock car in place: no restart for removing either (2026-12-22, evening)

- Why the video's first install would restart: putting the stock car back dropped the donor from the index,
  so the next car there was a "first car" again. **Change: Put the stock car back with the game running writes
  the stock archive (read from the game's files, sha256 checked) into the served copy in place** (only the
  differing 1 MiB blocks, file sha256 checked after). The index entry stays, so the donor stays served (now
  stock), and the next install there needs no restart either. With the game closed it drops the copy as
  before (no game files to read then, and nothing to restart). A card whose donor holds the stock copy shows
  "Not installed" (state 0: backport sha256 = the patch's stock sha256).
- **Console test (game running):** Put the stock car back on `i8tulip`: "stock car written in place, 63 MiB
  blocks changed (no restart)", game stayed up, both Tulip cards (i8, Firebird) now "Not installed".
- Sending the ELF no longer notifies "both replace ...: keep one": patches that share a donor are skipped
  quietly on send (the page chooses). ELF 1,319,136 bytes.
- Spawn button now on every card while the game runs ("Spawn in game" when installed, "Spawn the stock <donor>" when not, "Spawn what's there now" for another car); before, a donor with no installed card had none (user).
- **User: after the in-place stock write, Spawn the stock Tulip gave the stock Tulip** (no restart).

## Repo tidy-up (2026-12-22, night)

- Committed the read-only research probes `payload/archdiff`, `fragcheck`, `lodcheck` (sources; from the
  2026-12-20 LOD research, mentioned above but never committed; ELFs stay ignored).
- README: "Two sides" (players: one ELF and the page; car makers: the PC tools), new rows in What works (car
  patches, the player installer, no-restart swaps), docs links (Installing cars, Car packs, `docker/build.sh`),
  car patches in Licences and sharing. ARCHITECTURE: the car patch, installer and Docker pieces, and a section on
  car patches and restarts. TROUBLESHOOTING: the player installer. PC UI: the car patch card's text follows the
  page flow.

## Reset for a from-scratch tutorial (2026-12-22, night)

- `POST /api/close` on the installer page (close the game; `payload/killgame/main.c` does not compile: its
  source is mixed with closefix's). Game closed with it.
- **Console reset by renames only** (undo: rename back): `/data/homebrew/backports/PPSA38500` ->
  `PPSA38500.before-tutorial` (all backports and the index), `/data/shadowmount/fakelib/libSceAmpr.sprx` ->
  `.before-tutorial`, the three patches in `/data/vimod/cars/` -> `*.vmpatch.before-tutorial`. Page: no cars;
  checklist: emulator and index "made with your first car".
- Noticed: the console's emulator was **692,440 bytes**; the installer log earlier today said 636,080 (our
  `bin/libSceAmpr.sprx`, the one bundled). Something replaced it during the day (not us). The rehearsal installs
  the bundled 636,080 one.
- Next: a rehearsal of the first-time path (index built from the game folder, emulator from the bundle: never run
  on the console yet), then reset again and record.
- **Rehearsal (first-time path, through the page):** upload `c7pack.vmpatch`, Install with the game closed:
  started the game (menu first), read the stock archive, wrote the C7 (result sha256 matches), **built the index
  from a walk of `/mnt/sandbox/PPSA38500_000/app0` (186 game files + ours = 187)**, **installed the bundled
  emulator (636,080 bytes)**, closed and started the game: "GTA VI restarted", then the game process was gone.
- The walked index differs from the old FTP-built one: extra `/app0/ampr_emu.index` and three `*.off` test files;
  four signed programs with other sizes (`eboot.bin` 195,555,354 vs 195,234,072, `sce_module/libc.prx`,
  `libSceNpCppWebApi.prx`, `sce_sys/about/right.sprx`: stat gives the SELF size, the FTP listing another).
- One change each, both still without a running game: (1) the old index minus the muscle and pickup entries (183
  files); (2) then also the console's previous emulator (692,440 bytes) back. The user then said the PS5 was
  probably off, so these two results may say nothing. Open; the console state after that is unknown.

- **Cause found (2026-12-24, ShadowMount+ debug log via `POST /api/v1/debug-log` on port 10101, body `{}`):**
  the game's loader refused the emulator: `[rtld] self_load_shared_object: mount flag / attribute error
  (path=.../common/lib/libSceAmpr.sprx)`. My FTP copy of the 692,440 emulator was `-rw-rw-rw-` (no execute bit);
  the original is `-rwxrwxrwx`. The installer wrote its bundled one as 0666 too: that is the first-rehearsal crash.
  Not the index, not the car, not the power-off: fresh boot crashed the same, also with no car and with the whole
  pre-tutorial backport.
- After `SITE CHMOD 777` the copy failed with `self_load_shared_object:2758: B: error 46`, though it is
  byte-identical (sha256 4e56e96c...) to the original. Putting the original file back: the game loads (user
  confirmed). Why error 46: unknown.
- **ShadowMount+ manages the emulator itself** (`update_emulators: true`): with the file renamed aside, the
  fixed installer wrote its bundled 636,080 one (0777 + chmod), and within seconds the file was ShadowMount+'s
  692,440 one again (same sha256). The game starts with it (no loader error).
- Fix in `payload/carinstall/main.c` `ensure_emulator`: create 0777, `fchmod`, `chmod` after the rename.
- Console now: `PPSA38500` = the pre-tutorial backport (renamed back); the tutorial one is `PPSA38500.tutorial`
  (C7 archive renamed `.off`); fakelib has `libSceAmpr.sprx` (ShadowMount+'s), `.sm` and `.bad` copies.

## Console reset for the tutorial: like a new player (2026-12-24)

- Game closed, installer quit. Moved (FTP rename, nothing deleted) into `/data/zz-vimod-backup-20261224/`:
  `/data/vimod` (patches, probe logs), `/data/VIVehicleMods` (menu settings), backports `PPSA38500` and
  `PPSA38500.tutorial`, and the fakelib `libSceAmpr.sprx` (+ `.sm`, `.bad`). `backports/` and `fakelib/` are empty.
- Left alone (not ours): `/data/shvi`, `/data/ViceModMenu`, `/data/vi-patch`, ShadowMount+ itself.
- After 15 s ShadowMount+ had **not** put an emulator back (the earlier swap-back happened with a game running).

## Compact donor search (2026-12-25)

- `vehicles_cars_compact.rpf`: nested `0x3a60648d1eaddf1e` in `levels_concat.rpf` at offset 191,803,837,376, 74,723,776 bytes, sha256 `5f263da2526cea82760145cdc7fba134f7bf86e3e7e4baeb341d1307c75db2ba`. Fetched at the loading screen in under a minute (`ps5.get_range`); offset from `game/heads/levels_concat.json` (`start`), which matches the sedan and muscle offsets already in use.
- 357 fragments; only two cars, the rest are their mod-shop parts: **`akane`** (`akane_hi` = `hash_52508ebc70cd3f15`, `akane_mid` = `hash_a14f385de56df2f9`) and **`blista2`** (`blista2_hi` = `hash_77d8238388ee1bad`, `_mid` = `hash_49b9b7eb89d12d2f`).
- Wheel bones (glTF, y up, z along the car): Akane hubs at z -1.291 / +1.258, so a **2.549 m** wheelbase, track 1.48-1.49 m, 4.05 m long, five-door hatchback. Blista2: z -1.380 / +1.383, **2.763 m** (the Coquette's size), track 1.43 / 1.55 m, 4.53 m, three-door 1980s hatch.
- For small cars (Maruti 800 2.17 m, Fiat Uno 2.36 m) the Akane is the closest: scale 1.17x and 1.08x (Coquette 1.27x / 1.17x). Next: an `akane.json` profile (slots, budgets, transplant rules, axles), as for the Coquette.

## Akane profile (2026-12-25)

- `tools/import/profiles/akane.json`: slots read from the raw export of `akane_hi` (`raw_hash_52508ebc70cd3f15`)
  by shader and bones, next to the Coquette's. Model frame (front +Y, Z up): hubs y 1.2915 / -1.2579, z -0.478
  (axles `[1.2915, -1.2579, -0.4782]`); its origin sits about 0.5 m above the Coquette's, so the style heights
  differ: paint from 1.0 above z 0.45 (material 0; the top 10 cm is mostly material 4), trim from 2.1 below -0.55.
- Slots: paint 1.0, door paint 0.0 (four doors), trim 2.1 (engine bay, underside) / 1.1 (body trim, `grill`) /
  0.1 (door trim, mirrors), glass 0.13, lamps 0.3, lenses 0.11 (rear) / 0.12 (front), interior 2.3 / 0.6 / 2.4.
  Emptied: 0.2, 0.4, 0.5, 0.7-0.10, 0.14, 1.2-1.6, 2.0, 2.2, 2.5-2.10. The mid model has the same layout less 2.10.
- Lamp (0.3), lens (0.11) and glass (0.13) slots store u16 bones, so the taillights (bones 333/335) keep their
  own bones: no `bone_alias`. Lens 0.12 is u8 but holds only headlight glass (129).
- Model budgets about 0.85x the coquette_hatch ones (physical section 7.88 MB vs 9.22). `fit_bonnet` on.
  Rear doors get no vertices from a model (model_car_groups knows front doors only): a model's rear doors go
  on the body and the Akane's rear doors stay shut.
- **openrage refused two geometries** ("another object's pointer aims into the buffer's bytes"): hi 1.4 and mid
  0.1. The word was float data in a physics record (0x6058D53B at virtual 0x3ce98 hi / 0x44b98 mid), unaligned;
  of 8 stock fragments checked, it is the only unaligned word that lands inside the physical section. Patch
  `tools/patches/openrage/0010-unaligned-pointer-words-are-data.patch`: an unaligned word is not a pointer, in
  the shared-buffer check (`place`) and in `pack_physical` (which would otherwise have moved the float).
- Sample coupe on the Akane: 150 rows fit in place, archive same size (74,723,776), checks PASS, triangle check
  PASS, lattice WARN in 4 parts (the coupe is longer than the Akane's cells; the Coquette build warns too).
  Renders `game/custom/sample/akane_render_*.png`.
- Akane added to the installer page (`DONORS`), pack class "compacts", the donor table in importing-cars.md.

## Akane in game; Fiat Uno from a Sketchfab model (2026-12-25, 11:1x-11:3x)

- **Akane donor works in game:** the sample coupe on the Akane loaded after a restart (new index entry),
  paint and wheels right (`game/screenshots/akane/20261225_1113*`). The driver's head comes through the
  coupe's low roof: the Akane's seats are higher.
- **Fiat Uno Turbo i.e. Mk2** (`game/downloads/fiat_uno/fiat_uno_turbo_i.e_mk2.glb`, Sketchfab, 150 MB, ~3.3M
  triangles, French material names). Project `fiat_uno`, map `tools/import/models/fiat_uno.json`, donor akane.
  - `prepare_glb.py` dropped six real groups as "second copies of the car" (siblings `Plan.006`, `Plan.025`...,
    "Plan" is French for plane, each spanning most of the car). Fixed: a copy must also have >= 70% of the kept
    group's triangles and the same box within 10% of the car's length. Its front guess was also wrong
    (said +x; headlights, front plate and steering wheel are at -x): `--front=-x`. Result 3.69 m, wheelbase
    2.381 m (real 2.362), tyre radius 0.27; scale onto the Akane 1.07.
  - Guess roles missed the French names (Carrosserie, Phare, Cligno, Feu_Arr, Vitre, Plak): set by hand.
  - Build: checks PASS, fits in place; lattice WARN, the long 3-door doors reach 25 cm past the Akane's front
    door cells. **In game (11:23, `20261225_1123*`): ugly.** The bumpers were gone (shards at the front), the
    body sat high over the wheels, the hatch read as open. Cause of the bumpers: `trim_b black@b.bodyshell`
    149,562 -> 18,282 triangles; the model's dashboard, seats and belts use the same `Noir` material as the
    bumpers. Tried: per-object interior rules for 25 cabin objects (black 150k -> 81k) and Akane `trim_b`
    36000:40000 (hi packed 5.6 of 7.9 MB before). Not seen in game.
- **Stopped this route:** a Sketchfab model this heavy and this mixed needs much hand mapping. Next: a GTA V
  add-on `.rpf` of the Uno (already game-ready budgets, English GTA shader names, a vehicle rig).
- Learnings in docs/TROUBLESHOOTING.md ("Mapping a model"). Also: say plainly which car is installed when a
  donor test (sample coupe) is on the console, so it is not taken for the car being worked on.
- Last build (not installed): black trim 64,450 -> 15,165 triangles, hi packed 6,773,832 of 7,884,960 bytes,
  mid 5,974,828 of 6,595,936; checks PASS. Akane `trim_b` model budget kept at 36000:40000.

## Fiat Uno from a GTA V add-on .rpf on the Akane (2026-12-25, 11:4x-12:3x)

- Source: `C:\Users\sains\Downloads\c8bf72-TurboMFiat.rar` (user's pick; `SP\dlc.rpf` plus a FiveM folder),
  car `tmfiatunot`, 3-door, 223,609 source triangles. The project takes the car's name: `game/custom/tmfiatunot`
  (`--name` picks a car inside the add-on, it does not rename the project).
  `import_car.py build <rar> --donor akane`, 5 min.
- **First build rendered with tents and sheets** (Workbench render of the built hi export): a sheet under the
  floor from the sill to the rear wheel, a tent from the antenna to the windscreen top, a sliver in the rear side
  window. The source renders clean. open_parts_check / tri_check FAIL in 5 slots (edges up to 2.16 m), and the
  add-on route never ran them (only the model route did).
  - Cause: the decimator makes long triangles that are not thin, so the sliver filter (long *and* thin) kept
    them. Fix (`gta5_car_groups.py drop_slivers`): any triangle over 0.8 m that the source does not have is
    dropped; the source's own long triangles (flat panels, 16 here) are split at the middle of the longest edge
    until every edge is under 0.8 m.
  - The add-on route now runs `offline_checks` too (`import_car.py build`), so `install` refuses a FAIL build.
- **Moved bones with a physics part break the fragment:** after `finish_car` openrage would not convert the
  hi fragment ("a composite's matrix is not the bind world of its child's bone times the child's own transform";
  `raw_export` then left an empty folder and the checks crashed). The same thing once crashed the game (i8 hinges,
  2026-12-10). Tested one move at a time on the Akane: `plate_r`, `plate_f` and `cargo_volume` break it;
  `boot_lock`, `body_storage`, `fuel_cap` and `slipstream_*` are fine. New profile key `keep_bones` (Akane: those
  three); `finish_car.py --keep-bones`. `raw_export` now retries the delete and stops with a message on an empty
  export. Earlier add-on builds on the Akane would have had the same break (the sample coupe has no anchors).
- Rebuild: checks PASS, triangle check PASS, lattice WARN in 4 parts (as on every Akane build). Renders
  `game/custom/tmfiatunot/final_*.png`: bumpers, doors, 3-door body and glass right, floor sheet gone; left: a
  small tent at the antenna base (short triangles) and part of the rear side glass missing.
- Installed 12:3x (read-back PASS), menu sent, `spawn akane` sent. **On the console now: the Fiat Uno
  (tmfiatunot) on the Akane.** Not yet seen in game.
- **12:5x, the user saw banding on glass, roof and arches and a "roof on the antenna" in the renders.** All
  four were already in the groups (rendered from `groups/*.npz`), so the thinning made them:
  - the 65% add-on budgets cut this detailed car hard: interior 70,838 -> 1,784 triangles (decimate ratio 0,
    then whole pieces dropped: shards, and a collapsed cabin part standing out of the roof by the antenna),
    black trim to 31-37%, paint to 57% (coarse facets read as bands). Fix: the add-on route uses the profile's
    `model_budgets` (the physical section is packed, as for models; slots the add-on rules do not fill are left
    out). Now interior 0.22, trim 0.69-0.75, paint 0.81; packed 6,988,136 of 7,884,960 bytes (hi).
    This changes add-on builds for every profile with model budgets.
  - the rear quarter glass is on `misc_c`, 0.69 m out, past the "mirror glass" line (side windows + 0.12 m):
    it went to chrome trim. Mirrors are now only by the front side windows (y > seat - 0.45).
- Rebuild: checks PASS, renders `game/custom/tmfiatunot/v4_*.png` close to the source. Installed 13:0x
  (read-back PASS), `spawn akane` sent. **On the console: the Fiat Uno (tmfiatunot) on the Akane, v4.**
- **Add-on recipes** (`recipes.py`): `"kind": "addon"` recipes hold the download's SHA-256, the car inside
  (`model.car`), the donor, the build options and `expect.groups` (triangles per group). `cook` checks the
  hash, runs `import_car.py build`, then compares the groups ("the same car" when every count matches).
  `share` writes one from an add-on car. `recipes/fiat-uno-turbo.json` written, page/author empty.
- **The SHA-256 of `c8bf72-TurboMFiat.rar` (28f4ae6e...139b) is the one gta5-mods.com lists for TurboMatt
  Motorsport's "Fiat Uno Turbo i.e. [Add-On / FiveM / Single-Player] 1.1"**, whose page says "DO NOT EDIT
  THIS CAR WITHOUT MY PERMISSION!". The recipe and a car patch stay uncommitted until the user decides.
- Recipe test: the first cook gave int_a +8, trim_a +2 triangles on the same file and machine. Cause: the
  per-part weld took its vertices from a Python set of BMVerts (order by memory address), so the weld and the
  decimator varied. Now in index order. Build then cook again: "every group has the triangles the recipe's car
  had (106,323)". Recipe page/author/licence filled (licence states the author's no-edit line, private use).
- That build installed 12:5x (read-back PASS), `spawn akane` sent. **On the console: the Fiat Uno
  (tmfiatunot), recipe build.** Changes since the v4 install: only the weld order (a few triangles).

## Video tutorial: GTA V add-on to GTA VI, end to end (2026-12-25, 13:00-14:30)

- Console made fresh (renames into `/data/zz-vimod-backup-20261225`: backports, fakelib emulator, `/data/vimod`,
  `/data/VIVehicleMods`), PC car folders and the Akane cache moved aside, then one take: gta5-mods page and
  download, Setup (Fetch, Set up console) at the loading screen, Car recipes → build, Install, restart, menu, spawn.
  Videos: `~/Videos/GTA6 mods/tutorial_uno/GTA6_FiatUno_rpf_tutorial_1080p60.mp4` (4:24) and
  `GTA6_FiatUno_X_clip.mp4` (0:50); edit script `render_uno.py` there.
- Measured: Fetch (74 MB) 2.5 s on the LAN, Set up console 2.4 s, build 6 min 12 s (first build: donor export),
  install 2.5 s, restart to the world about 1.5 min with ~27 s of black screen after the intro.
- **Setup kept a missing emulator:** ftpsrv answers `SIZE` of a missing file with `213 18446744073709551615`;
  setup read that as "installed". Now a size outside 1..2^40 counts as missing. After our upload (+ `SITE CHMOD
  777`), ShadowMount+ replaced it within a second with its own 692,440-byte emulator (game running), which loads.
- **Setup/Fetch used the default donor** (Tulip 2) when no car exists yet, so a recipe user would fetch the wrong
  archive. Setup now has a donor picker (defaults to the car's, else a picked recipe's).
- **Menu sent 10 s after the game started attached too early:** remote answered, spawns did nothing. Sent again in
  the world: works. Send it once in the world (tutorial says so).
- EVO recorder: `tools/console/evo_rec.py start|stop|status` (rec_helper, port 9788, D:\Projects\PS5-Recorder).
  The game: `VehicleMods_Cars.elf` → POST `:9050/api/close` / `/api/restart` (restart also starts its built-in menu).

## Setup crashed the game until a car was installed (2026-12-25, 16:2x)

- Found while re-recording Setup: after Set up console (emulator + index) and a restart, **the game ran ~50 s and
  died**, with no car installed yet. Setup's `ensure_index` had added the donor's archive
  (`/app0/data/levels/americas/vehicles/vehicles_cars_compact.rpf`) to `ampr_emu.index`, but no backport file
  existed: a listed file must exist (add_ampr_index_entry's own note). The same index without that entry: the
  game stays up. An emulator with **no** index also stops the game (every /app0 file "not found"); a plain
  console (no emulator) starts in 8 s.
- Fix: `import_car.py setup` no longer calls `ensure_index`; `install` adds the entry with the car. The UI's
  "Set up console, then restart the game" is now safe before the first car. (Take 1 never hit it: the car was
  installed before the restart.)
- Real player pathway recorded: on a fresh console the installer installed the Uno patch in ~21 s, then
  restarted the game itself (whole sequence ~2 min with the black screen). `rec_20261225_163337`.
- EVO recorder: once a recording ended with "capture error 0x81950009" 11 s in, as the game launched; another
  captured only black after the launch. Starting it a few seconds before the launch and watching STATUS helped.
- Tutorial v4 (narrated, Kokoro TTS `am_michael`, local, Apache-2.0): `~/Videos/GTA6 mods/tutorial_uno/render_uno4.py`.
