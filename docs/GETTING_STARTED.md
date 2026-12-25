# Getting started

From nothing to your first car in GTA VI. The first time takes about an hour, most of it building the
tools; after that a new car takes minutes.

![The six steps](img/workflow.svg)

## What you need

**On the console**

- A jailbroken PS5 that runs payloads: an **ELF loader** on port 9021.
- **ftpsrv** (FTP, port 2121), loaded through the ELF loader. **klogsrv** (port 3232) is optional but
  helps when something goes wrong.
- **[ShadowMount+](https://github.com/drakmor/ShadowMountPlus) 1.7beta12 or newer**, running. It serves
  our archive in place of the game's own and loads the AMPR emulator.
- **GTA VI `PPSA38500` version 01.002.001**, installed as an fpkg. Other versions have other archives;
  Fetch refuses them.

**On the PC** (Windows 10 or 11; Linux and macOS work from the command line and `start.sh`)

- Python 3.10 or newer, Blender 4.2 or newer, Docker Desktop.
- About 5 GB free disk space.
- The PC and the PS5 on the same network.

You do not need to know these by heart: the launcher checks each one and says what is missing.

## 1. Start the tool

Double-click **`start.cmd`** in the repo folder, or in PowerShell:

```powershell
.\start.ps1
```

It finds Python, makes a private environment in `.venv` with numpy and scipy, checks Blender, Docker and the
built tools, and opens **http://127.0.0.1:8765** in your browser. Only this computer can reach that page.

Something missing? The window and the **Setup** page say exactly what, and how to get it. The tools in
`bin/` (openrage-cli, the AMPR emulator) and the menu payload are built once with Docker: see
[Build](BUILD.md).

![Setup: the checks and the first-launch guide](img/ui_setup.png)

## 2. Connect the console

On the **Setup** page:

1. Type the PS5's IP address and press **Save** (it goes into `vimod.env`).
2. On the PS5, load ftpsrv and ShadowMount+, then start GTA VI and **stay at the loading screen**.
   The **Console** panel on the right turns green as each service answers.
3. Under the buttons, pick the **stock car your car replaces** (the donor: Coquette for most cars, Akane for
   small ones such as the Fiat Uno; a recipe says which). Then press **Fetch**. It downloads the game
   executable (for the archive keys) and that car's archive (74 MB for the Akane, 370 MB for the Coquette).
   Only at the loading screen: a big download during play can break the session.
4. Press **Set up console**. It installs the AMPR emulator and builds its file index on the console.
5. Restart the game, so ShadowMount+ loads the emulator. After the intro the screen stays black for about
   half a minute: that is normal with the emulator.

You do this once per console.

## 3. Your first car: the sample coupe

The repo comes with a simple coupe made for this tool (`examples/sample-coupe/`), so you can try every
step before you look for a model. On the Setup page press **Open the sample coupe** (or, in **Import**,
**Sample coupe**).

1. **Map parts.** Press **Scan model**: Blender reads the model's pieces, and the 3D view shows them
   coloured by part: doors blue, bonnet orange, boot purple, mirrors teal. The sample's map is done
   already; look at how the boxes sit around the parts.

   ![Map parts: the model coloured by part, with the boxes](img/ui_map.png)

2. **Build and check.** Press **Validate**, then **Build**. A build takes a few minutes; the step that
   runs shows on the right. When it is done the offline checks show **PASS**.

   ![Build and check](img/ui_build.png)

3. **Install.** Press **Install on the console**. Uploading while the game runs is fine.
4. **Play.** Follow the list: payloads loaded, **Send the menu** (before starting the game: it puts in the
   close game fix and skips the intro logos the moment the game starts), then start the game. In the game
   press **L3 + R3**, or use **Menu remote** in the web UI, and spawn the donor car (the Coquette, under
   Sports). It is the coupe now.

   ![Play: the order of things, with live status](img/ui_play.png)

To put the stock car back, press **Back to the stock car** in **Install**.

To share a car with players, press **Make car patch** in **Install**: it writes a `.vmpatch` with only the
bytes your build changed, which players install from the car installer page
([Installing cars](INSTALL_CARS.md), [video tutorial](https://youtu.be/kJK4r1UxIlQ)).

## 4. Your own model

In **Import**, pick **Detailed model**, drop your `.glb` (or `.gltf`, `.blend`), give it a name and pick
the car it replaces. Cars with four wheels only, for now.

**Model check.** Step 3 opens with a check of the file: triangles, length, whether its triangles are
joined, and whether it has an empty at each wheel hub. Most downloads fail some of it. Press
**Prepare model** (type the real car's length if you know it): in a minute or two Blender welds the
model, scales it to metres, finds the four wheels and puts each under a hub empty (`wheel_lf`,
`wheel_rf`, `wheel_lr`, `wheel_rr`, picked for you), thins it to about 300,000 triangles, and scans it.
Your download is not changed; the car uses `game/custom/<car>/<model>_ready.glb` from then on.

What makes a model work:

- **One object per panel.** Doors, bonnet, boot and mirrors must be separate pieces: a piece goes
  wholly to one part, nothing is cut through. Models "split by material" with loose panels work well.
- **An empty at each wheel hub**, with the wheels as its children (Prepare model adds them). The donor's
  wheels stay; the model's are left out.
- **A reasonable size.** About 300,000 triangles or fewer; the build thins each part to fit the donor.
- **The right to use it.** Most models on model sites ask for credit or forbid redistribution. Share the
  tools, never the built archives: they contain Rockstar's data.

Then in **Map parts**: press **Scan model**, set the **scale** until the size note says about 4 to 5 m
long and the **turn** until the car faces the FRONT arrow, pick the four wheel empties, give each
material a role, and move the boxes until the doors turn blue and the bonnet orange. Click any piece in
the 3D view to see what it is and to change its role. **Save map**, then build. The
[Workspace tour](WORKSPACE.md) explains every field.

A GTA V add-on (a `dlc.rpf` or its `.zip`/`.rar`/`.7z`) needs no map: pick **GTA V add-on** in Import and
go straight to Build.

## From the command line

Everything the page does is also a command:

```sh
python tools/doctor.py                                     # what is missing
python tools/import/import_car.py fetch                    # once, game at the loading screen
python tools/import/import_car.py setup                    # once
python tools/import/import_car.py validate my_car.glb --map tools/import/models/my_car.json --name mycar
python tools/import/import_car.py build    my_car.glb --map tools/import/models/my_car.json --name mycar
python tools/import/import_car.py install mycar
python tools/import/make_patch.py make mycar                # car patch for players (optional)
python tools/console/ps5.py send payload/VehicleMods_Menu.elf --wait 15
```

Stuck? See [Troubleshooting](TROUBLESHOOTING.md).
