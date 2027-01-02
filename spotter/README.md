# Target spotter

Watches a target through a fixed camera, finds each new bullet hole, scores it, and shows it live on any phone or
tablet on the same Wi-Fi. Strings save as JSON files. Nothing here needs the internet.

Status: tested on simulated stills and in a desktop browser only. Not yet tried on a real camera, a real target, or
an Android phone.

## How it works
1. The camera takes a still every couple of seconds (`server.py`).
2. You pick the face and tap the edge of the black four times. The service snaps those taps onto the printed
   target (`detect.py`, `refine_points`), so a finger's accuracy is enough.
3. It takes a reference picture, then compares each new still with it. A change that is bullet-sized and stays is a
   new hole. Paper moving in the wind, changing light and shimmer are lined up or ignored.
4. Scores come from the same ring tables as the reloading app (`../static/faces.js`).

## Files
- `server.py`: the service and its page (`static/index.html`).
- `detect.py`: hole detection, numpy only. `faces.py`: faces and scoring.
- `simulate.py`: made-up stills, for tests and for trying the page with no camera.
- `sm_export.py`: the ShotMarker-style export.
- `test_detect.py` (detector, slow), `test_server.py` (service end to end), `test_export.py` (export, needs the app's code beside this folder).

## Try it on a computer first
```
pip install -r requirements.txt
python server.py --sim NRA_MR31            # pretend camera; open http://localhost:5070
python server.py --folder my_stills/       # replay pictures you took of a real target, in name order
```
With `--sim`, add holes by opening `/sim/shoot?x=10&y=5` (millimeters from the center).

## On the phone (Android), tried once
1. Install **Termux** and **Android IP Camera** (both from F-Droid; no accounts).
2. Get the code: `pkg install git python python-numpy python-pillow`, `pip install flask`, then
   `git clone -b live-spotting https://github.com/cody0303/reloading-app` (in Termux's home, not in Download).
3. In Android IP Camera, turn authentication off (or put the login in the address), and set the battery to Unrestricted for
   both apps.
4. Open the camera app and start its server. Then run `sh ~/reloading-app/spotter/ip.sh`: it waits for the snapshot
   address (`http://127.0.0.1:4444/video/snapshot`) and starts the spotter, printing the address to open on the iPad or
   iPhone. (Termux can't open other apps on this phone, so the app is started by hand.)
   Options, which can be combined (`sh ip.sh stream quick`): `stream` reads the camera's video instead of taking stills
   (the newest frame, less waiting; video is turned upright using the phone's gravity sensor (Termux:API, read at start and at Find the target); `--turn 0/90/180/270` overrides it; it also asks the app for a 2048x1536 video size (its `max` only gives 800x600), `--res 2560x1920` or `--res 1920x1080` to pick another, `--res none` to leave the app's setting); `quick` shows a shot one look sooner, with a few more false hits; `keep` saves every
   still.
5. On the page, press Find the target, step back and hold still through the countdown, check the marks, press Start.
6. Keep the phone on external power and shaded.

### Updating the phone
`sh update.sh` in the spotter folder (needs internet) pulls the latest from GitHub and refreshes the home screen buttons.

### One-tap start
Install **Termux:Widget** from F-Droid and add its widget to the home screen. `sh update.sh` makes the buttons (and
refreshes them each time it runs): Spotter, Spotter-Quick, Spotter-Stream, Spotter-Stream-Quick and Spotter-Update.
Run `sh update.sh` once to get them the first time.

## Using it
Press "Find the target": a 5-second countdown (press it again to cancel) while you step back and stop moving the phone or target, then it frees the focus, lets it settle on the target, and locks it. It then finds the black disc. Check that the marks sit on its edge and press Start, or press Undo and tap the four edges yourself (top, right, bottom, left, phone upright). Scores only need the marks to be close, but the x and y positions in the export can be a few degrees turned if the marks were off. Keep shadows and other dark shapes away from the disc.

Mount the camera rigidly, 2 to 3 feet from the target and a little off to one side. After Start, keep the target clear for the few seconds the reference takes. After each string, Save it, then
New string. Press "New reference picture" after a new target goes up with the phone untouched. If the phone moved, press "Setup" and tap the target again.

## Debug info
Tick "Show debug info" at the bottom of the live page for the timing (how long a look takes, how old the picture is when it's
done, pictures skipped), the alignment fit, how much changed, candidates waiting to confirm, the share of the view searched, and the focus
lock's age, plus a picture of the searched area (green), what's left out (red) and what changed in the latest look (yellow).

## Getting strings into the reloading app
Save a string, then use the "For the reloading app" link (one string) or "Download every saved string" (all of them).
The file is a ShotMarker-style export (`sm_export.py`), so in the app it goes through Upload Sessions like a range's
ShotMarker export: pick the file, set the load and rifle, save. Shots carry no velocity. `test_export.py` checks the
file with the app's own decoder and upload endpoint.

## Known limits
- It only looks for holes on the paper. The paper is found from the reference picture (brighter than the wall, around
  the black), so a hole within a few millimeters of the paper's edge, or on a sheet that isn't lighter than what's
  behind it, can be missed. If the paper can't be told from the wall it looks everywhere.
- A shadow moving across the target can cause false hits. Use full sun or full shade.
- A hole that straddles a printed number or ring line may be placed about 1 mm off, or split in two.
- Hole positions in simulation: 0.1 to 1.3 mm from the truth, one 3.5 mm outlier seen in a browser run.
- Speed: about 1 second a look on a desktop, slower on a phone. Not measured there.
- No login. Anyone on the Wi-Fi can use it, so give the network a password.
