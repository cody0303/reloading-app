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

## On the phone (Android, Termux), not yet tried
1. Install Termux and the IP Webcam app (from F-Droid, or the Play Store for IP Webcam).
2. In Termux: `pkg install python python-numpy python-pillow`, then `pip install flask`. Copy this folder plus
   `faces.js` (from the reloading app's `static/` folder) into it.
3. In IP Webcam, turn on a fixed resolution, lock focus and exposure, and start the server. Find the address of a
   single current picture on its web page (often `/shot.jpg`).
4. `python server.py --camera http://127.0.0.1:8080/shot.jpg`
5. On your iPhone or iPad, join the same Wi-Fi and open `http://<the phone's address>:5070`.

**Android IP Camera (F-Droid, no account):** start its server, then run
`python server.py --camera http://USER:PASSWORD@127.0.0.1:4444/video/snapshot`, with the username and password from its
settings. It can lock focus. Self-signed `https://` addresses work too. Quoted from its README, not yet tried here.

**No Play Store?** Use Termux:API instead of IP Webcam (both from F-Droid):
1. Install the Termux:API app, then in Termux run `pkg install termux-api`. Allow the camera when asked.
2. Check it works: `termux-camera-photo -c 0 test.jpg`. Open `test.jpg` and see that it's the back camera.
3. Run `python server.py --termux-camera` (add `1` for the front camera).
Each still takes a second or two, and there's no focus or exposure lock, so the picture may shift in brightness.

6. Keep the phone on external power, shaded, with battery optimization turned off for Termux and IP Webcam.

## Using it
Press "Find the target": a 5-second countdown (press it again to cancel) while you step back and stop moving the phone or target, then, with the Android IP Camera app, it frees the focus, lets it settle on the target, and locks it. It then finds the black disc. Check that the marks sit on its edge and press Start, or press Undo and tap the four edges yourself (top, right, bottom, left, phone upright). The focus lock only works with the IP Camera app. Scores only need the marks to be close, but the x and y positions in the export can be a few degrees turned if the marks were off. Keep shadows and other dark shapes away from the disc.

Mount the camera rigidly, 2 to 3 feet from the target and a little off to one side. Tap the four edges of the black,
press Start, and keep the target clear for the few seconds the reference takes. After each string, Save it, then
New string. Press "New reference picture" after a new target goes up with the phone untouched. If the phone moved, press "Setup" and tap the target again.

## Updating the phone
`sh update.sh` (in the spotter folder, with internet) pulls the latest from GitHub. `sh go.sh` starts it on the Termux:API
camera, with no internet needed. `sh ip.sh` does the same for the Android IP Camera app (start its server first); give it another address if yours differs.

## One-tap start
Run `sh shortcuts.sh` once on the phone, install **Termux:Widget** from F-Droid, and add its widget to the home screen. It
lists Spotter (Termux camera), Spotter-IPCamera and Spotter-Update. Each start prints the address to open on the iPad, and
keeps the phone awake while it runs.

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
