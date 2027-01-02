# Reloading Log user manual

How to use the app, task by task. For installing and running it, see the [README](../README.md); for releases, see [DEPLOYING.md](../DEPLOYING.md).

The screenshots are from an iPad, with made-up demo data. To retake them, see `tools/screenshots.js`.

## Contents

1. [Getting around](#1-getting-around)
2. [First-time setup](#2-first-time-setup)
3. [Inventory](#3-inventory)
4. [Loads](#4-loads)
5. [Firearms](#5-firearms)
6. [Performance sessions](#6-performance-sessions)
7. [The shot viewer](#7-the-shot-viewer)
8. [Matches and records](#8-matches-and-records)
9. [Print a target](#9-print-a-target)
10. [Settings](#10-settings)
11. [Questions and fixes](#11-questions-and-fixes)
12. [Terms](#12-terms)

---

## 1. Getting around

The tabs across the top are **Loads**, **Inventory**, **Firearms**, **Performance** and **Matches**. On a phone they shrink to icons, in that order. The menu button (☰) at the top right holds **Print a target**, **Settings** and **Help**, with the version running at the bottom.

<img src="images/loads.png" alt="The Loads tab on a phone" width="420">

- **Adding:** each tab's add button (**New Load**, **Add Item**, **Add Firearm**, **Upload Sessions**, **Add Match**) floats at the bottom right, over the list. On Performance it turns into **Compare** while sessions are selected.
- **Help:** ☰ → **Help** opens this manual inside the app. Its links jump to the sections; the arrow button at the top goes back to the contents.

- **Tables** (Loads, Firearms, Performance) on an iPad or computer: when a table is wider than the screen, swipe its middle sideways. The first column (the lot, or the rifle's name) stays on the left and the row's buttons stay on the right.
- **On a phone** the same rows show as cards: the lot (or name) on top, the chosen columns as label and value, and the buttons along the bottom. Above the cards, **Sort** picks the order and the arrow next to it reverses it.
- **Columns and fields:** the column button at the top right of a table chooses its columns. On a phone, the checklist button above the cards chooses the fields each card shows. The phone keeps its own choice, separate from the iPad and computer.
- **Buttons at the end of a row** (edit, delete and others) act on that row.
- **Notes behind a value:** a few values carry an explanation, for example a cost marked `*` or "Jump ?". On a computer, hover over the value; on a phone or tablet, tap it.
- **Refreshing** the page keeps you on the tab you were on.

## 2. First-time setup

This order saves going back and forth:

1. **Settings → Label Generation:** your name for the load labels, and which fields print.
2. **Settings → Inventory:** whether building a load takes components out of inventory, and which components count toward cost per round.
3. **Firearms:** add each rifle (one entry per barrel).
4. **Inventory:** add your bullets, primers, powder and brass, with what you paid.
5. **Loads:** build your first load.
6. **Performance:** add range sessions against those loads.

## 3. Inventory

### Add an item

1. Inventory tab → **Add Item**.
2. Pick the **Category** (Bullets, Brass/Cases, Primers, Powder). The fields change to suit it, for example weight and caliber for bullets.
3. Enter the **Name**, for example `ELD-M`, and the **Brand**, for example `Hornady`.
4. Enter the **Quantity** and **Unit**: `count` for bullets, primers and brass; `lb`, `oz` or `g` for powder.
5. Optional: the **Average cost per unit**, for example `0.55` per bullet or `49` per lb.
6. Save.

<img src="images/inventory.png" alt="Inventory cards with average costs" width="420">

> **Name it the way your loads will.** A load finds its components in inventory by name. A load bullet of `ELD-M` or `Hornady ELD-M` finds an item named `ELD-M`; `ELDM` does not. Capitals don't matter; spelling does.

### Add a purchase (and keep the average cost)

1. On the item's card, tap the **cart** button (Add stock).
2. Enter the **amount** bought and, optionally, the **total price paid**.
3. The dialog shows this purchase's cost per unit and the new average before you save.
4. Tap **Add**.

<img src="images/add-stock.png" alt="The Add stock dialog showing the new average" width="420">

How the average works:

- It is weighted by quantity. Example: 200 bullets on hand at $0.60, plus 100 bought for $70 ($0.70 each), gives (200 × 0.60 + 70) ÷ 300 = **$0.633** each.
- With no price entered, the quantity goes up and the cost stays as it is.
- If the stock on hand has no cost yet, the new price becomes the cost.
- Using stock (building loads) doesn't change the average.
- To correct a cost, edit the item and change **Average cost per unit**.

### Running low

An item at zero shows **Low / Out of Stock** on its card. Building a load that needs more than you have brings up a prompt to add stock on the spot (see [Build a load](#build-a-load)).

## 4. Loads

### Build a load

1. Loads tab → **New Load**.
2. **Lot number** fills itself in from the date. You can type your own instead.
3. Enter the recipe: cartridge, bullet (manufacturer, type, weight), case, powder and charge, primer, COAL, base to ogive (BTO), brass length, times brass fired, annealed.
   - The bullet, case, primer and powder fields suggest names from your inventory as you type.
4. **Rounds Made** is how many you loaded in this batch.
5. Save.

What happens on save:

- **Components not in inventory:** for each one, you can add it to inventory now or skip it. A bullet counts as in inventory only when the name matches and the maker and weight agree wherever both are filled in, so 77 gr Sierra Match Kings are not taken from your 80 gr ones. If the load has no weight and you stock the bullet in two weights, the app can't tell which you mean: add the weight to the load.
- **Not enough in inventory:** for each short item, you can add the stock you actually have (with the price, if you like) or skip it.
- **Inventory is drawn down** by the batch, if that's switched on in Settings → Inventory.
- **Cost per round** is worked out (below).

### Cost per round

When a load is built, the app adds up one round's worth of each counted component at its current average cost:

- Bullet, primer and brass: one each.
- Powder: the charge in grains, converted to the item's unit. Example: 41.5 gr at $45/lb is 41.5 ÷ 7000 × 45 = $0.267.

Things to know:

- The cost is **kept with the load**. Later purchases at other prices, and edits to the load, don't change it.
- **Settings → Inventory → Cost per round includes** chooses which parts count. Brass is off by default because it is reused; when it's on, each round carries the brass's full price.
- A counted part with no cost (not in inventory, or no cost entered) is left out, and the cost shows with `*`. Tap or hover the cost to see which part.
- Loads built before cost tracking show `—` until you fill them in: see [Cost for older loads](#cost-for-older-loads).
- The cost shows in the **Cost/rd** column of the Loads table.

### Cost for older loads

Loads built before cost tracking have no cost per round. To fill them in once:

1. Enter the **Average cost per unit** on each inventory item you use.
2. Settings → Inventory → **Cost for older loads** → **Work out costs**.
3. A message says how many loads got a cost, how many are missing a part (marked `*`), and how many had nothing to cost.

It uses today's average costs and today's choice of counted parts, so old loads get today's prices, not what you paid then. It only fills in loads with no cost, so it never changes one that has a cost, and running it again is safe.

To redo every load instead, for example after correcting inventory costs, check **Recalculate every load** before pressing the button. This replaces the cost each load was given when it was built with one from today's prices. The box clears itself afterwards, so it never stays on by accident.

### Factory ammo

Factory ammo is logged as a load, so its sessions, Compare, the shot viewer and rifle round counts work the same as a handload's. It's for logging only: nothing comes out of inventory, and there's no label.

1. **New Load**, then **Factory** at the top.
2. Fill in the **Maker**, **Product** and the **Lot on the Box**, plus the cartridge and bullet. Each box lot is its own entry; if you don't care which box it was, type any lot.
3. **Rounds per Box** and **Price per Box** give the cost per round.
4. **COAL** and **Base to Ogive** are optional. Measured from a few rounds, they give jump the same as for a handload.

Factory loads are numbered F-0001, F-0002 and so on, apart from your own lots, and the list marks them **Factory**. Their Powder and Charge columns show the maker and product, and the lot on the box. **Kind** at the top of the Loads tab shows only handloads or only factory ammo. Wherever you pick a load, factory ones are listed by name, for example "F-0003 · Federal Gold Medal Match 77 gr, lot 2245A19".

### Print a label

The **label** button on a load's row makes a 50 × 30 mm PDF label (sized for a Niimbot printer). Settings → Label Generation chooses what prints on it.

### Find, sort, export

- Type in the search boxes above the table to filter; tap a column heading to sort.
- Settings → Backup & Restore → **Loads as a spreadsheet (CSV)**: **Export** downloads the Loads table as a CSV file, and **Import** adds the loads in a CSV file.
- The **target** button on a load's row lists that lot's performance sessions.

## 5. Firearms

### Add a rifle

1. Firearms tab → **Add Firearm**.
2. Name, caliber, manufacturer, barrel length and unit, twist as one turn per so many inches (entered as `1:x`), notes.
3. **Rounds before tracking:** rounds the barrel already had.
4. **Expected barrel life (rounds):** optional. The Rounds column turns amber at 80% and red at 100%.

> **One entry per barrel.** When you rebarrel, add a new firearm entry, so the round count and lands measurements start fresh.

### Round count and barrel life

The **ring** button on a rifle's row shows its total rounds and where they came from:

- Rounds before tracking.
- Performance sessions: for each session, the largest of the typed shot count, the saved ShotMarker shots (sighters included) and the chrono shots.
- Match stages scored by hand with no linked session.
- **Rounds fired elsewhere:** add a date, a count and a note (for example "load development") for anything not recorded in a session.

### Lands and jump

The **ruler** button on a rifle's row opens its lands list: where each bullet touches the lands in that rifle.

To add a measurement:

1. Pick the bullet from **From inventory** (this fills in maker, bullet and weight), or type them.
2. Enter the **CBTO at touch** and/or **COAL at touch**.
3. Save. Saving the same bullet again replaces its measurement: there is one entry per bullet.

<img src="images/lands.png" alt="A rifle's lands list" width="420">

Each entry also says:

- **not in inventory** when no inventory bullet has that name, maker and weight.
- **Used by N loads**, or **No load uses this bullet**, which usually means the spelling differs from your loads.

**Jump** is the rifle's touch CBTO for the load's bullet minus the load's BTO. Example: touch 2.250, BTO 2.230, gives **Jump 0.020**. A negative jump shows as **Jam**. In the Performance table's Jump column the heading already says Jump, so the cell shows just **0.020**, or **0.010 jam**.

A session shows its jump when:

1. its load has a BTO, and
2. its rifle's lands list has that bullet.

The bullet match follows the inventory rule: the same name (maker + bullet, or the bullet alone; capitals don't matter, spelling does), and the same maker and weight wherever both are filled in.

Jump appears:

- in the shot viewer's load strip,
- on the comparison cards,
- in the Performance table's **Jump** column (switch it on with the column button).

If more than one lands entry could be the load's bullet (for example the load has no weight and the rifle lists both 140 gr and 147 gr), it shows **Jump ?** (just **?** in the table) instead of guessing. Add the weight (or maker) to the load to fix it.

### Delete a rifle

A rifle that still has performance sessions can't be deleted: the message says how many. Move those sessions to another rifle, or delete them, first. Its round log and lands list go with it.

## 6. Performance sessions

A session is one string, or one set of shots, fired with one load in one rifle at one distance. New sessions come in through **Upload Sessions**, the floating button on the Performance tab: from ShotMarker and Garmin files, or typed in by hand.

### Upload sessions (a whole range day at once)

1. Performance tab → **Upload Sessions**.
2. Choose the ShotMarker `.tar`. Every string is listed with distance, shot count, score and time.
3. Optional: under **Garmin chronograph**, choose the Garmin export. The `.xlsx` (one tab per session) is best; a single CSV also works.
4. At the top, set the **Load**, **Rifle** and **Position** used by every string.
5. Uncheck strings you don't want.
6. Tap **Save**. Each checked string becomes its own session, dated from its shots.

Each row shows small labels for its load, chrono session and anything you changed on it (blue), or something to check (orange).

#### Changing one string before saving

<img src="images/upload.png" alt="Upload sessions with one string open on its Shots tab, one shot left out" width="420">

Tap **Edit** on a row. Its editor has three tabs:

- **Shots:** every shot as a button. Tap one to leave it out; left-out shots aren't saved. **Record**, **Sighters**, **All** and **None** check groups at once. Sighters start checked: they're saved, but they don't count toward the score or stats. The shot count, group and score follow what's checked. **Split between loads** is here too (below).
- **Details:** this string's load, rifle and position (they read "As above" until you change them), date, **distance** and unit, **target face**, **Use score** and notes.
  - Changing the distance unchecks Use score, since a score shot at another distance than ShotMarker was set to doesn't mean much. Check it again if it should count.
  - Picking a different target face scores the shots again on that face straight away: the Shots tab's score and **Preview** show the new score (Preview also shows ShotMarker's own beside it), and saving keeps both. This is how to fix a string ShotMarker was set up on the wrong face for. For a session already saved on the wrong face, change **Target face** in its edit form instead.
- **Chrono:** which chrono session goes with this string. The chrono shots follow the shots checked on the Shots tab.

Tap **Done** to fold the row back up.

#### Preview and Compare

**Preview** on a row opens that string in the shot viewer exactly as it would be saved: the checked shots, the distance, the target face and the chrono shots. Nothing is saved.

- **‹ ›** next to the viewer's ✕ step through all the checked strings (and the one you tapped Preview on); the title shows where you are, for example "(2 of 4)".
- **Compare** (in the viewer, with two or more strings) lists those strings with checkboxes. Pick the ones you want and tap **Compare** for the overlay or side-by-side view, with each string's muzzle and target velocities and group. Closing Compare goes back to the viewer.
- Everything else in the viewer works too, including the **Image** and **Report** exports, so this is also the way to look at a friend's file: load it, view the strings you want, and close without saving. No load or rifle is needed for that.
- Closing the viewer comes back to the list as you left it.

With only a chrono file loaded, each chrono session is listed with its own Preview, which opens the speed chart.

#### How the chrono sessions are matched

- Each string gets the chrono session whose shot times line up with it. This works even when the two devices' clocks differ (a different time zone, or a few seconds off), because the difference is the same all day.
- **One chrono session left running across several strings** goes to each of them. Each string takes only the chrono shots in its own stretch of time.
- A chrono shot can go to only one string.
- The chrono label on each row says how many shots paired. An **orange** label means check it: open **Edit** → **Chrono** for the details, change the session there, or Preview it.

#### Splitting a string between loads

For load development, for example five shots of each charge in one string:

- **Chrono session per load:** if the chrono was stopped and restarted for each load, the string is split for you at each chrono session, and each part gets its own chrono session. Check the split and pick a load for each part.
- **By hand:** open **Edit** on the string, and on the Shots tab tap **Split between loads**, then tap the shot where each new load starts. A blue line marks each start; tap the shot again to join it back. Each part becomes its own row with its own settings, and is saved as its own session. One chrono session left running for all the loads works too: each part takes only its own shots from it.
- **Sighters in a part:** when a part holds sighters, **Count the sighters in this part as record shots** (Shots tab) decides whether they count in that load's group and score. It starts checked when the chrono has the sighters in a session with that load's other shots.

#### Strings already in the app

- **Fully saved** strings are grayed out with "Already saved as …" and can't be checked.
- **Partly saved** strings (some shots saved in an earlier session) show, for example, "12 of 22 shots already saved (A1). Saving takes the other 10." They start unchecked; check one to save the remaining shots as a new session.

### Paper targets (a photo)

In **Upload Sessions**, the **Paper target** line turns a photo of a paper target into a string, like one from ShotMarker. Each photo is one string.

1. Pick the target face: **Printed by this app** for a target from ☰ → **Print a target** (its corner squares and code give the face and scale), or the official face you shot on (SR-1, for example). **CMP Rimfire Sporter (B-19)** is in the list too, though ShotMarker doesn't have it. On official faces, the spots where ring numbers are printed (left, right, above and below the center) are skipped, so add a hole there by hand.
2. Enter the **bullet diameter** in inches.
3. **Choose photo…** and take or pick the photo. Hold the camera square to the target, with the whole page in the picture. An app-printed target can be at an angle or upside down. An official face can be at an angle too when all four corners of its sheet (or of the backer it's stapled to) are in the picture and stand out from what's behind them; otherwise photograph it square on and upright.
4. The straightened target opens with the holes it found circled in green. Check them:
   - **Add**, then tap a hole it missed. Holes in the black are the easiest to miss.
   - **Remove**, then tap a circle that isn't a hole (a printed logo, a mark on the backer). Staples are left out on their own.
   - **Two here**, then tap a hole two bullets went through; tap again to make it one. Orange circles are ones you added or that it thinks are two.
   - **Pinch** to zoom (or the zoom buttons, or the mouse wheel), and drag with one finger to move around. The count at the top is the number of shots.
   - **Press and hold** a circle, then drag it to move it onto the middle of its hole.
   - If the green rings don't sit on the printed ones, tap **Scale**, then the center of the target, then the edge of the black. The holes are measured again from there.
5. **Use these shots** adds the string to the list, dated the day the photo was taken (from the photo itself, or the file's date if the photo doesn't say). **Holes** on its row opens the photo again.

The straightened photo is saved with the session, so the shot viewer can show it later (**Photo**, see [the shot viewer](#7-the-shot-viewer)); each one takes about half a megabyte in the database. From there it's like any other string: **Preview**, **Edit** (load, rifle, distance, leaving shots out), the chrono file, and **Save**. Shots are numbered left to right, since a photo can't tell their order, so a chrono session pairs by shot count only. The distance starts at the face's own (100 yd for SR-1, or the distance the target was printed for); change it on the Details tab if it's wrong. A target printed for a distance that matches no official face is scored on the rings as printed.

### Add a session by hand

For a session with no ShotMarker file:

1. **Upload Sessions** → **Add a session by hand (no files)** at the bottom.
2. Pick the **lot number** (the load), the **firearm**, the date, distance, position.
3. Type whatever numbers you have: velocity average, SD and ES; group size and its X and Y; number of shots; notes.
4. Optional: choose the Garmin export for its muzzle velocities: the `.xlsx` or a CSV. An `.xlsx` with several sessions lists them; pick the one for this session (tap another to swap).
5. Save.

### Chrono velocities in the session form

When you add a chrono file in the session form (by hand, or editing a session), an `.xlsx` with several sessions lists them to pick from; when editing a session with ShotMarker shots, the one that lines up with them in time is picked for you. The chrono shots are then paired with the session's ShotMarker shots:

- **Same count, timing agrees:** paired in order, no questions.
- **Same count, timing disagrees:** you're asked whether to pair by timing (recommended) or by shot order.
- **Different counts:** the **Shot counts don't match** dialog explains what it found and offers:
  - **Best match** (recommended): by shot times if they line up convincingly, otherwise by the velocity pattern.
  - **Align start** or **Align end**, for when you know which end has the extra shots.

Chrono shots outside the string's time (a warm-up, another string) are left out. Muzzle average, SD and ES are worked out from the chrono shots that are checked.

A session with chrono data but no ShotMarker string opens a speed plot in place of the target.

### Compare sessions

1. Select two or more sessions:
   - **Phone or tablet:** press and hold a row (or a card on a phone), then tap the others.
   - **Computer:** shift-click rows.
2. Tap **Compare** in the bar that appears.

Each session gets a card with its load, numbers and target side by side.

<img src="images/compare.png" alt="Two sessions overlaid in Compare" width="420">

**Load development** (the third button, next to Overlay and Side by side) lines the sessions up by powder charge, taken from each load's powder weight:

- A table with each load's charge, muzzle average, SD and ES, the **step** in speed from the load before, group size and **vertical** center (how far the group's center sits above or below aim).
- The smallest step, up or down, is shaded green: the usual first look for a velocity node.
- Two charts against charge: **Muzzle velocity** (average, with a bar for ± 1 SD) and **Vertical center of the group**. A flat stretch in the first is a velocity node; a flat stretch in the second is a forgiving charge.
- **Along the bottom** switches between **Charge** and **Load order**. If any load has no powder weight, the loads are shown in order.
- **Image** and **Report** export this view too.

<img src="images/loaddev.png" alt="Load development: table by charge and two charts" width="420">

**Image** saves a picture of the comparison (the target or targets as shown, then each session's muzzle and target velocities and group); on an iPhone or iPad it opens the share sheet, where **Save Image** puts it in Photos. **Report** opens a printable page with the same, as a table; print it or save it as a PDF from there.

### Edit or delete a session

The row buttons open the shot viewer, the edit form, or delete the session. In the edit form you can also change the **target face** of saved ShotMarker shots; see [Re-scoring](#re-scoring-on-another-target-face).

**Removing shots after saving:** a session with ShotMarker shots shows them at the top of the edit form, as buttons like those in Upload Sessions. Tap a shot to remove it; **Record**, **Sighters**, **All** and **None** check groups at once, and the shot count, group and score follow. When you save, the unchecked shots are removed from the session along with their chrono shots, and the velocity and group figures are worked out again from the shots kept. To bring a removed shot back, use **Replace** in the shot viewer to load the ShotMarker file again.

## 7. The shot viewer

Open it with the **target** button on a session's row.

<img src="images/viewer.png" alt="The shot viewer with a 600 yard string" width="420">

### Moving around

- Pinch or use the **zoom** buttons; **zoom to group** fits the shots; **reset view** goes back.
- Tap a shot (or hover on a computer) for its details: score, position, velocity, time and time since the last shot. The arrow buttons step through the shots.
- **Target / Velocity** switches between the target and a velocity plot, when the session has chrono data.

### Which shots count

The **Shots** list under the target has a box per shot. Unchecked shots are left out of every number. **Record**, **Sighters**, **All** and **None** set them in one go.

### What it shows

- **Group** size, X and Y, in MOA or mil (Settings → Performance Data).
- **Group center:** a blue cross with a line from the aiming point, and its offset, for example "0.6 MOA low · 0.5 MOA right".
- **Photo** (paper targets): the switch at the top left shows the photo the shots came from, each shot circled and numbered (dashed when it's unchecked). Drag to move around; pinch or use the mouse wheel to zoom. Handy for checking the holes against the paper. **Edit holes** opens the photo in the hole editor (Add, Remove, Two here, Scale, press and drag); **Save holes** replaces the session's shots, scored again, and pairs its chrono shots again in shot order.
- **Muzzle** (chrono) and **Target** (ShotMarker) velocity: average, SD and ES.
- **Timing:** first shot to last, and the gaps between shots. ShotMarker doesn't record the start command, so the time to the first shot isn't known.
- **Time limits:** on a match stage with a time limit, it shows the limit and flags a string that went over it, or that has fewer shots than the stage calls for. In fast fire, a pause of more than 20 seconds (the magazine change) starts a new string, and each string is timed on its own.
- The **load strip** at the bottom: cartridge, bullet, powder and charge, COAL, BTO, jump and primer.

### Export

- **Image:** saves a PNG of the target as shown (zoom first for a close-up), with the numbers under it.
- **Report:** opens a printable page with the target, stats, load and a table of every shot. Use **Print / save as PDF** on that page. If nothing opens, allow pop-ups for the site.

Both use the checked shots, and work for unsaved files too.

### Re-scoring on another target face

If a string was fired on a different face than ShotMarker was set to, change the session's **Target face** in its edit form. The shots are scored again from their saved positions, with the same rule the ShotMarker software uses. ShotMarker's original score is kept; the viewer and tables show both, and a match stage uses the re-score.

## 8. Matches and records

### Enter a match

1. Matches tab → **Add Match**.
2. Name, date, location, course of fire, entry type, rifle.
3. The course's stages are copied in. For each stage, either:
   - type the score and X count, or
   - link a Performance session, which fills them from its ShotMarker score.
4. Save. Scores read like ShotMarker's, for example `95-3X`.

Notes:

- **Link sessions by date** pairs the sessions from within a day of the match with its stages, by distance. The session pickers list sessions near the match date first.
- Linking a session also fills in the match date and rifle.
- A session can belong to only one match.
- Editing a course later doesn't change matches already entered, except for time limits, which carry over.

### The match list

The arrow on a match expands its stages: score, string times against the limit, and a button that opens a linked session's shots.

### Records

**Records** (at the top of the Matches tab) shows personal bests per stage, course averages and trends. Course chips pick the course, and the app remembers your choice. A best from a saved session has a button that opens its shots.

## 9. Print a target

☰ → **Print a target**.

1. Pick the **Target face**. **Face is made for** fills in from the face's name (SR is 200 yd, for example); type it in when the name doesn't say.
2. Enter the distance you're **Shooting at**, and pick the **Paper**.
3. When the face is reduced, **Score like full distance** (checked to start) shrinks each ring slightly to allow for the bullet, the way NRA reduced targets are made, so a shot scores what it would at full distance. **Bullet diameter** starts at 0.308", the size official reduced targets are made for; leave it there to print the official target whatever you shoot, or enter your own bullet for rings that score it exactly as at full distance. SR at 100 yd with a 0.308" bullet comes out as an SR-1 (X 1.35", 10 3.35", 9 6.35"). Uncheck it for a straight scale. When the printed rings are an official reduced target, the preview and the PDF name it, such as **NRA/CMP equivalent: SR-1** for SR at 100 yd with the box checked (or MR-31 for MR-1 at 100 yd).
4. The preview shows the page and the printed ring sizes. **Make PDF** opens the print dialog with the target in it on a computer (Chrome, Edge or Firefox). On an iPad or phone the button turns into **Print…** once the PDF is ready; tap it and pick **Print** in the share sheet (or **Save to Files**).

Print it at **Actual size** (100%), not **Fit to page**, and check the scale bar at the bottom with a ruler: it should measure exactly 4 in (10 cm on A4 and A3). Each page also has four corner squares and a small code with the face and scale; they're for reading a photo of the target later. A short line at the middle of each edge is in line with the center of the target, for hanging it straight on the backer. Ring numbers on the black are printed dark gray, so a photo doesn't take them for holes. The heading has blanks for the date, load and rifle.

## 10. Settings

Open Settings from the menu button (☰) at the top right.

- **Backup & Restore:** **Download database backup** saves the whole database (loads, inventory, firearms, sessions, ShotMarker and chrono data, settings) as one file. Download one before big changes, and keep copies somewhere else. **Loads as a spreadsheet (CSV)** exports the Loads table, or imports loads from a CSV; loads whose lot number is already in the log are skipped, so importing an export again adds nothing twice.
- **Label Generation:** your name, the label size, and which fields print. The public label access key lets printing apps fetch label PDFs without logging in; regenerating it breaks old links.
- **Inventory:** whether building a load draws stock down, and which components count toward cost per round.
- **Performance Data:** velocity in fps or m/s; group size in MOA or mil.
- **Courses of Fire:** add and edit courses, and reorder their stages. Each stage has a distance, shot count and optional time limit (seconds, `20 min` or `1:30`). Six Highpower and mid-range courses come set up.
- **Appearance:** Light, Dark, or Device (follows your phone or computer's setting).
- **About:** the version running.

Settings are saved with the **Save** button on the Settings page.

## 11. Questions and fixes

**A session shows no jump.** Check that the load has a BTO, the session has a rifle, and the rifle's lands list has that bullet spelled the same way. On the Lands list, "No load uses this bullet" points to a spelling difference.

**"Jump ?"** More than one lands entry fits the load's bullet. Add the bullet weight (or maker) to the load.

**A cost has `*`.** One of the counted components had no cost when the load was built. Tap the cost to see which. Add the cost to that inventory item; loads built after that will include it.

**"not in inventory" on a lands entry.** No inventory bullet has that name, maker and weight. It's only a warning; jump still works if your loads use the same name.

**A chrono label is orange.** The pairing is weak, or two strings would take the same chrono shots. Open the session in the viewer and check that the muzzle speeds look right next to the shots, or pick another chrono session for that string.

**A string is grayed out in Upload sessions.** All its shots are already saved. If only some are, it isn't grayed out; it imports the rest.

**A firearm won't delete.** It still has sessions; the message says how many.

**"Lot number … is already used by another load."** Every load needs its own lot number. Pick another, or leave it blank for the next one.

**A CSV import skipped loads.** Their lot numbers are already in the log. If the file came from Excel and nothing imported, save it again as **CSV UTF-8**.

**Times look shifted between ShotMarker and the chrono.** That's expected when the clocks differ. Pairing allows for a constant difference, such as a time zone.

**"The black doesn't fit on this paper."** The target's black is wider than the page. Pick larger paper or a shorter shooting distance.

**A printed target measures wrong.** The printer scaled it. Print again at **Actual size** (100%), with no **Fit to page** or **Shrink oversized pages**.

**A paper target photo says to pick the target face.** The app's code or corner squares weren't all in the photo. Take it again with the whole page in it, or pick the face.

**"The black wasn't found."** Photograph an official face square on, with all of the black in the picture and no strong shadow across it.

**The report doesn't open.** Allow pop-ups for the site.

## 12. Terms

- **BTO:** base to ogive, measured on a loaded round with a comparator.
- **CBTO:** cartridge base to ogive. **CBTO at touch** is the CBTO at which the bullet just touches the lands.
- **COAL:** cartridge overall length.
- **Jump:** distance from the ogive to the lands. Here: touch CBTO minus the load's BTO.
- **Jam:** a negative jump; the bullet is into the lands.
- **SD:** standard deviation of velocity. **ES:** extreme spread (fastest minus slowest).
- **MOA / mil:** angular group sizes. 1 MOA is about 1.047 in at 100 yd; 1 mil is 3.6 in at 100 yd.
- **Sighter:** a practice shot before the record shots; ShotMarker labels them S1, S2 and so on.
- **String:** a run of shots on ShotMarker, saved as one session (or split into several).
