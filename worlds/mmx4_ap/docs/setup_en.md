# Mega Man X4 Setup Guide

## What you need
- [Archipelago](https://github.com/ArchipelagoMW/Archipelago/releases) 0.6.7 or newer.
- `mmx4_ap.apworld`, from this world's release page.
- [BizHawk](https://tasvideos.org/BizHawk/ReleaseHistory) 2.10, with a PlayStation BIOS set up in it.
- Your own disc image of **Mega Man X4 (USA), SLUS-00561**: the large `.bin` file, with raw 2352-byte sectors. A
  `.iso`, `.ecm`, `.chd` or archive will not work.

## Install
1. Double-click `mmx4_ap.apworld`, or open it with the Archipelago Launcher's **Install APWorld** button.
2. Restart the Launcher.

## Make your options file
Open **Options Creator** in the Launcher, choose **MMX4**, and pick your options. The most important one is
**Character**: the seed is built for X or for Zero, and you must start your save file as that character.

## Play
1. In the Launcher choose **Open Patch** and select your `.apx4` file.
2. The first time, you are asked for your Mega Man X4 disc image (choose the `.bin`, not the `.cue`) and for
   `EmuHawk.exe`, which is BizHawk's program.
3. The patched disc is written next to the patch file as a `.bin` and a `.cue`, and BizHawk opens with it. If you
   are asked for a disc in BizHawk, choose the `.cue`.
4. The client opens too. Type the server address and your slot name, and connect.
5. Start a new game as the character your seed was made for. Connect before you start the intro if you can.

Your original disc image is never changed.

## Saving
Save with the game's own save screen, on the memory card, as well as with savestates. Your items and checks are kept
by the server, so an older save only costs you the stages you have to replay.

## Changing colours later
You can change your colours without a new seed. Under `mmx4_ap_options` in `host.yaml`, set `x_palette`,
`zero_palette` or `ultimate_palette` to a colour (or `random`), delete the patched `.bin` and `.cue`, and open the
patch again. The new disc has the same name, so your memory card carries over.

## If something goes wrong
- **"This disc was made for a different seed or slot"**: open the `.apx4` that belongs to the seed and slot you
  are connected to.
- **"This seed is for Zero, but this save file is X's"**: start a new game as the right character.
- **"This save already has finished locations the server has never seen"**: this happens if you played before
  connecting. Keep playing; they are sent with your next check.
- **Your disc image is refused**: the message says what is wrong with the file. To choose another one, open
  `host.yaml` from the Launcher, delete the `rom_file` line under `mmx4_ap_options`, save, and open the patch again.
- **No weapons in the intro stage**: that is intended. They arrive on the stage select.
- **X has both charge shots**: press Select on the stage select to switch between Stock Charge and Plasma Shot. The
  client and BizHawk say which one is on.
