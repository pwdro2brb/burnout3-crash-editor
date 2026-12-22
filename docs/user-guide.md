# User guide

A tour of the editor, one window at a time. In each picture, coloured circles mark the
parts the text explains; the text names every control by its label on screen, with the
colour of its circle in brackets.

The editor has two windows:

- **Crash events on the disc** makes new versions of the Crash levels and builds an ISO
  with them. These changes are permanent: they are in the new ISO.
- **Crash event editor** changes the event that is running in PCSX2, for that session
  only (live editing).

Both have a **Help** button that opens this page. You need your own ISO of
*Burnout 3: Takedown*, USA release (`SLUS-21050`): no game files come with the editor.

- [The start window](#the-start-window)
- [Editing levels on the disc](#editing-levels-on-the-disc):
  [traffic waves](#traffic-waves), [a lane](#a-lane), [a vehicle](#a-vehicle),
  [models](#models), [goals, car and time](#goals-car-and-time), [start and pickups](#start-and-pickups),
  [moving the whole level](#move-the-whole-level), [cameras](#cameras),
  [building the ISO](#build-the-iso), [sharing](#share-your-levels), [limits](#limits)
- [Live editing in PCSX2](#live-editing-in-pcsx2):
  [connect and pause](#connect-and-pause), [choose vehicles](#choose-vehicles),
  [add vehicles behind](#add-vehicles-behind), [top view](#top-view),
  [save your work](#save-your-work)

## The start window

![The start window before connecting](images/guide/start-window.png)

This is the first window the editor opens. From here you can do two things:

- **Waves & models (disc)…** opens the disc window, where you make new versions of the
  levels. The game does not need to be running.
- **Connect** links the editor to Burnout 3 running in PCSX2, and the window then lists
  the event's vehicles as they are in the game. Start the game first.

## Editing levels on the disc

![The disc window on the Traffic waves tab](images/guide/disc-window.png)

- **Open ISO…** (white circle) chooses the ISO whose levels you will edit: your original
  ISO, or one the editor built before (the new edits then go on top of the old ones).
  **Open game folder…** opens a folder with the game's extracted files instead.
- **Level patches…** is the heart of sharing: it builds an edited ISO from a file with
  your edits (a level patch), or makes that file from an edited ISO. See
  [Share your levels](#share-your-levels).
- The **Events** list (grey circle) chooses the level to edit. Type in the box above it
  to search by number, name, track or key.
- **Find session event** selects the event the live editor is connected to.

Each level has five tabs: **Traffic waves**, **Models**, **Goals, car and time**, **Start and
pickups** and **Track paths** (a drawing of the track's roads).

### Traffic waves

The **Traffic waves** tab (pink circle) edits the level's traffic. The traffic comes in
waves: wave 1 loads when the event starts and the others at set times. In a wave you can
change everything: how many cars, which models and the distance between them.

- The **timeline** at the top shows when each wave loads and when late cars drive in.
- The **Wave → lane → vehicle** list (purple circle) holds the waves, each wave's lanes and
  each lane's vehicles. Click a wave to see the wave panel (green circle), a lane to see
  the [lane panel](#a-lane), or a vehicle to see the [vehicle panel](#a-vehicle).
- **+ Add wave** (red circle) adds a wave. **Duplicate**, **Copy** and **Paste** copy a
  wave, also to another level of the same track; **Export JSON…** and **Import JSON…**
  save the waves to a file and load them back.
- The **map** (yellow circle) shows the level and always marks where the player starts
  (red arrow), to use as a reference. Wheel: zoom; drag: move. Click a vehicle to select
  it, or a road to select the lane this wave has there. A road with no lane in this wave
  is chosen for **+ Add lane** instead, and the new lane's first car goes where you
  clicked.
- The **wave panel** (green circle):
  - **Loads at (seconds)** is when the wave appears: type it and click **Apply**. Wave 1
    cannot move or be removed; **Remove wave** removes the others.
  - Below it, choose the lane where the wave's cars appear (a lane is not always the
    whole road) and click **+ Add lane**. The list says which waves already use each
    lane, and **Pick on map** lets you click the lane on the map instead.
- Under the list, the bar shows how much of the level's traffic space is used and how many
  more vehicles fit.

### A lane

![The lane panel](images/guide/lane-panel.png)

Click a lane in the list to see this panel, still in the Traffic waves tab.

- **Speed** (black circle) sets the speed of every car of the lane, in miles per hour; the
  line below shows it in km/h. Click **Apply**. It counts for the cars that appear from
  this wave on.
- **Late cars enter at** (red circle) sets where on the lane (in units) the cars that drive
  in later appear; click **Apply**. **Remove lane** removes the whole lane from the wave.
- **Add several to this lane** (yellow circle) adds a group of cars. Choose the **Model**
  (the list shows the models you can use) and **How many**, then one of:
  - **On the road, every** … **units behind the last**: the cars are on the road when the
    wave loads, one behind the other at that distance (15 units unless you change it);
  - **Drive in from** … **s, one every** … **s**: the cars drive in later, the first at
    that time and then one every so many seconds.

  The blue line says where the new cars will be. Click **+ Add**.

### A vehicle

![The vehicle panel](images/guide/vehicle-panel.png)

Click a vehicle in the list to change that one vehicle.

- **Model** (yellow circle) changes its model. A model marked *not loaded yet* is added to
  the level when you apply (see [Models](#models)).
- **Trailer** (red circle) is only for truck cabs: choose what the truck pulls.
- **Colour** (orange circle) changes the colour. A few vehicles, such as the buses, have
  one colour only; most have several.
- **On the road at (units)** or **Drives in at (s)** (green circle): the vehicle is on the
  road at that point when its wave loads, or drives in at that time, as in the
  [lane panel](#a-lane).
- **Apply** (blue circle) saves the changes. **Duplicate** copies the vehicle into the same
  lane (15 units behind, or 1 s later). **Remove** takes it out; a truck and its trailer
  count as one vehicle here, and so does a tram. **▲ Front** and **▼ Back** move it one
  place in the lane's queue.

<a id="models-and-goals"></a>

### Models

![The Models tab](images/guide/models.png)

Click the **Models** tab (black circle).

- The list (grey circle) shows every traffic model the level loads.
- **Replace selected with** (red circle) swaps the selected model for another one of the
  same group: choose it, then click **Replace model**. A level loads 12 different models
  at most, and the blue line says how many slots are used. To add a model, choose it next
  to **Add a model to the event** and click **+ Add model**. **Remove added model**
  removes one you added.

### Goals, car and time

![The Goals, car and time tab](images/guide/goals-car-and-time.png)

Click the **Goals, car and time** tab (black circle): it holds the rules of the level.

- **Goals and Crashbreaker** (blue circle): **Gold**, **Silver** and **Bronze** are the
  money needed for each medal, at most $999,999 each. The game writes each goal into a
  short text, so a bigger number runs into the next medal on screen, and the editor
  refuses it. **Wrecks for Crashbreaker (6–15)** is how many vehicles must crash before
  the Crashbreaker is ready.
- **Experimental: allow goals above $999,999** is for very hard levels. The editor shows a
  large warning first; then each goal can go up to $9,999,999, and the export also changes
  the game's program so that the longer numbers fit on screen. The highest gold of the
  original levels is $850,000, so a level like this may be impossible to win: beat it
  yourself before you share it. A very busy level can also freeze the game: see
  [more than 64 crashed vehicles](#more-than-64-crashed-vehicles).

![The goals with the experimental mode on](images/guide/big-goals.png)

- **World Tour car** (green circle). In Single Event and with two players, the player picks
  the car. On the World Tour each level gives a car that was chosen for it, and here you
  choose the one for your version of the level:
  - **One of the 67 cars**, which the list groups by series. The player does not need to have
    unlocked it.
  - **Let the player pick any car** opens the garage before the level.
  - **Let the player pick one of the … cars** opens it with that series only.
    ⚠ **A player who has unlocked no car of that series cannot start the level on the World
    Tour.** A new player has only compact cars. The other series come as the World Tour goes
    on, so this is a level to unlock later: say so when you share it. For a level everyone can
    play, give a car or let the player pick any car.

  The last two are experimental: the export also changes the game's program. A car the player
  has not unlocked yet shows as a question mark and cannot be picked.
- **Time** (orange circle). The game gives every level 30 seconds to hit something and 15
  more after the crash, when the score is counted. Type other times, from 5 to 300 seconds:
  - **Seconds to hit something**: when they end with no crash, the event is over.
  - **Seconds after the crash**: give it more to watch the vehicles pile up. A second player
    adds 2 seconds to it, as in the game.

  This is experimental too, because the export also changes the game's program. The countdown
  shows only in the last 5 seconds. More time lets more vehicles crash, and the game freezes
  past 64 of them unless you turn on
  [more than 64 crashed vehicles](#more-than-64-crashed-vehicles). **The game's times** goes
  back to 30 and 15.

### Start and pickups

![The Start and pickups tab](images/guide/start-and-pickups.png)

Click the **Start and pickups** tab (black circle).

- The list (grey circle) shows where the cars start and every pickup and ramp of the level.
  **Shown in** says in which modes each one appears: **normal** is the single-player Crash,
  **A** the split-screen versus (Double Impact) and **B** the co-op (Team Crush). The second
  player's car is only there in those two. Pickups in grey do not appear in a normal Crash.
- The buttons under the list (red circle) work on the item you selected in it:
  - **Place on map** moves the car, pickup or ramp: click the button, then a road on the
    map (green circle). The second player's car goes along with the first one, beside it.
    Pickups and ramps can also go beside a road or in the middle of it: see below.
  - **Flip** turns it around (180°).
  - **Remove** removes the pickup or ramp.
  - **Undo all** brings back the level's original start, pickups, ramps and cameras, and
    undoes a move of the whole level.
- The map (green circle) shows the pickups, the ramps and where the cars start: a red arrow
  for the player, a hollow one for the second player (zoom in to see it). Click one to
  select it. The rings are the track's junctions: click one to choose it as the level's
  new place (see [Move the whole level](#move-the-whole-level)).
- The purple circle holds three pages: **Pickups and ramps**, **Move level** and
  **Cameras**. The first one has:
  - **Pickup** or **Ramp**, the type of the selected item: boost, cash, multipliers… for a
    pickup; low, tall or higher on one side for a ramp. Choose another type to change it.
    **normal**, **A** and **B** are the modes a pickup appears in: tick all three to have it
    in every mode. **Apply** saves the changes.
  - **Height over road** raises or lowers the item, in the game's units; click **Apply**. Most
    pickups are 1.8 over the road: a car catches a higher one only in a jump. The cars drive
    under a ramp raised 1 unit or more, and one a little below the road is a smaller ramp. The
    height counts from the nearest road, and the ground beside a road can be higher or lower
    than it: check those items in the game.
  - **↶ 15°** and **15° ↷** turn the selected ramp.
  - **Place them anywhere, not only on a lane**: tick it, and **Place on map**, **+ Pickup**
    and **+ Ramp** leave the item exactly where you click, such as the middle of the road; a
    ramp then keeps its angle. Without it, the item goes to the closest lane.
  - **+ Pickup** and **+ Ramp** add one: click the button, then the map.
  - **Remove all vehicles, pickups…** empties the level so that you can build it from zero:
    tick what goes (the vehicles, the pickups, the ramps). The waves stay, without lanes.
  - **Copy all from** and **Copy** take the start, the pickups and the ramps of another
    level of the same track (the traffic does not change).

  Zoom in to see the real size of a ramp on the map. Only the players' cars use the ramps:
  the traffic drives through them.

#### Move the whole level

![The Move level page, with J0 chosen on the map](images/guide/move-level.png)

The most interesting part: the **Move level** page (purple circle) moves the whole level
to another place, with its start, pickups, ramps, traffic, and intro and score cameras.

1. In **Track**, choose the track: the level's own track or another one (experimental, see
   below). The tracks with no levels come first, such as the long race tracks, then the
   tracks that have levels, each with how many. **One player only** marks the tracks that
   Team Crush and Double Impact cannot load.
2. In **Place**, choose where the crash happens: a junction (the list says which ones no
   level uses, on another track too). You can also click its ring on the map (green
   circle): no level uses the green ones. For any other place, click **Road spot** and
   then a road on the map. The note under the buttons says which road the car drives in
   on, or why a road cannot be used.
3. Click **Move level**. A window says what the move does and asks how to do it:

![The window that asks how to move the level](images/guide/move-dialog.png)

- **Vehicles and pickups**: they all go with the level. Tick the ones you would rather
  remove, to build the new place from zero.
- **Cameras**: choose **Automatic** to let the editor lay both cameras along the car's
  road, **The level's own camera paths** to take the original ones along (they follow the
  road here as they did at the old place, but they can still go through a building), or
  **I choose** to draw where each camera flies. You can change this later in the
  [Cameras](#cameras) page.

The editor tries to take all the vehicles of the Traffic waves tab and all the pickups to
the new place, but it can't always fit everything perfectly: check them afterwards. That
is why it is best to move the level first, before you edit the waves or the pickups, and
only if you want the crash somewhere else.

A move to another track is experimental and not validated. The level takes the place of
that track's online race stage, so each track takes one moved level; the track's own levels
stay as they are, and trams go with the level. Only the offline single race on such a
track was checked (see the
[README](../README.md#make-a-new-version-of-a-crash-event)).

Two players can play a moved level too, in Team Crush and Double Impact: the second car gets
a place on the road beside the first one, and you can change it in the **Pickups and ramps**
page. The long race tracks are the exception. With two players the game has less memory for
the track, those do not fit, and it stops on the loading screen: the list of tracks says
**one player only** next to them.

#### Cameras

![The Cameras page with two drawn paths](images/guide/cameras.png)

A level has two cameras: the **intro**, which shows the place before you drive, and the
**score** camera, which shows the wrecks after the crash. The **Cameras** page (purple
circle) chooses how they go, in a level you moved or in any other:

1. Click **Draw intro** or **Draw score**, then click the map (green circle) where the
   camera flies, in order. A right-click takes the last point back. Click **Stop drawing**
   when the path is ready.
2. The points are now in the list, with their numbers on the map (purple: intro; teal:
   score). Select one to move it with **Place on map**, to remove it, or to change its
   **height** over the road and, for the intro, what it looks at: ahead, the crash or the
   car. **Apply** changes that point and **To all** every point of that camera.

The list at the top of the page goes back to the automatic path or to the level's own one,
and your points are kept. **Show on the map** shows or hides both paths.

- The score camera shows only the part of its path near the wrecks, and it always looks
  ahead: draw it through the crash area.
- The intro keeps its time (9 to 18 seconds, depending on the level), so a longer path
  flies faster. The page warns when it flies faster than any of the game's own.
- The map shows only the roads, so a camera can go through a building or a tree. Keep the
  points near the roads and not too high: the page warns about a point more than 40 units
  from a road or more than 22 over it, because the edge of the map may show from there.
  Watch both cameras in the game before you share the level.

### Build the ISO

Every tab has **Build ISO copy…** at the bottom:

1. Choose the Burnout 3 ISO that the edits go on (your original, or the ISO you opened).
2. Choose where to save the new ISO.
3. A window shows the progress. When it ends, boot the new ISO in PCSX2 and play.

Start the level from the game's menu: a savestate brings back the old level. If you
edited several levels, the editor asks whether to put them all in the same ISO.
**Export files…** writes the edited files to a folder instead of an ISO.

### Share your levels

Next to the new ISO, the editor writes a level patch (a `.b3patch` file of a few
kilobytes) with only your edits: share that, not the ISO. **Level patches…** →
**Build an ISO from patches…** makes an ISO from the original and any number of patches;
**Make a patch from an edited ISO…** turns an edited ISO into a patch. See
[level patches](level-patches.md).

### Limits

Every level has limits on what it can hold, and each tab shows how close you are: the
traffic space under the waves list, the 12 model slots in Models, and the pickups (20 per
mode) and ramps (5) in Start and pickups.

The game has a limit of its own in the crash: it has room for 64 crashed vehicles, and a
truck with its trailer takes the room of two. When one more crashes, the game freezes. The
editor warns about levels with that many vehicles, but it does not stop you.

#### More than 64 crashed vehicles

![The option for more than 64 crashed vehicles](images/guide/crash-guard.png)

Tick **Experimental: let more than 64 vehicles crash** at the bottom of the **Traffic waves**
tab (red circle), then build the ISO. When the game's 64 places are taken, the wreck that is
farthest from the crash leaves the road and the new one takes its place. Its money still
counts, and so does the vehicle.

- The option changes the game's program, so it works for every level of that ISO. It can be
  the only change: tick it and build the ISO, for example to add vehicles with the
  [live editor](#live-editing-in-pcsx2) afterwards.
- It does not give the game more power: with a lot of vehicles on the road it can still lose
  physics or drawing.
- It was played in PCSX2 only: nobody has tried it on a real console yet.

## Live editing in PCSX2

The live editor changes the event that is running in PCSX2. These changes last until the
event restarts; to repeat a scene, save it in the **Project** tab. It needs a test
installation of PCSX2 with PINE enabled: see the [first-use guide](editor-quickstart.md).

### Connect and pause

![The connection bar](images/guide/live-pause-bar.png)

Live editing needs **PINE** turned on in PCSX2: until it connects, the start window says
how. In PCSX2 1.7.2521, the version the editor was tested with, close PCSX2, set
`EnablePINE=enabled` under `[EmuCore]` in `inis/PCSX2_vm.ini` and start it again. Newer
versions have it under **Tools → Show Advanced Settings**, then **Settings → Advanced →
PINE Settings → Enable** (slot 28011; not tried with the editor). Editing the disc (the
next sections' **Waves & models (disc)…** window) does not need PINE.

With Burnout 3 running in PCSX2, click **Connect** in the start window. Once it is
connected, as in the picture, click **Pause PCSX2** (black circle), or pause PCSX2 itself.

- **Resume** unpauses the game.
- **Finish pending request** finishes a vehicle request that was left halfway, for
  example by loading another state. Use it with the game paused.
- **Cancel queue** drops the groups of a large request that are still waiting; the
  vehicles already made stay.

### Choose vehicles

Once paused, the **Vehicles** tab lists the vehicles up to a certain distance from you.
Click one, or several with Ctrl or Shift; **Last car of each lane** picks the last car of
every queue.

- **Experimental mode (larger amounts and distances)**, at the bottom, lets you put cars
  very close together (0.1 units apart, for example) and add more than 8 at a time, as
  many as fit the road. It can freeze the game or lose physics: save a state first.
- **Speed-eligible** selects every car whose speed can change. Scroll down the right
  panel to **Nominal target (km/h)**, type a speed and click **Apply speed**: it changes
  them all at once, and they speed up gradually.

### Add vehicles behind

![The Add vehicles behind panel](images/guide/live-add-vehicles.png)

Select a vehicle that can be a reference, and these options appear (black circle):

- **Model**: the same model as the selected vehicle, or one of the models the level
  loaded.
- **Single model** or **Alternate models** (then choose which ones).
- **Distance behind** (15 is a good value) and **Amount**.
- **Colour variation (experimental)**.

Click **Add vehicles behind**, then:

1. Put Burnout 3 and the editor side by side.
2. Click **Resume** in the editor (the game must not be paused in its own menu either),
   let it run for about a second, then click **Pause PCSX2**.
3. If a message still says the request is not finished, and no vehicle can be added,
   repeat step 2 until the message goes away. Many vehicles, or long distances, take
   more rounds.

The new vehicles take the speed of the selected vehicle: they start at its top speed.

### Top view

![The Top view tab](images/guide/live-top-view.png)

The **Top view** tab is a map with every vehicle the game loaded. Click a vehicle (a
circle) to select it and edit from there: this is the easiest way to edit.

The red dashed circle (black arrow) is the range around the player where the editor can
change vehicles. You can add cars beyond it, but you can't change their speed
afterwards, because they are out of that range.

### Save your work

The **Project** tab saves what you made so that you can play it again: see
[create an event project](editor-quickstart.md#create-an-event-project).
