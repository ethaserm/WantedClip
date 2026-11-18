# WantedClip

WantedClip hunts down the best moments of a long video, or of a live stream while you are away, and turns them into vertical Shorts
(9:16) with the speaker or the action kept in frame, animated captions and a hook title. Free, no subscription, and nothing is
uploaded to anyone's servers: it runs on your own computer.

> **Renamed:** this app used to be called FreeOpusClip. Nothing is lost: your projects, settings and add-ons are still found (the old
> data folder `FreeOpusClip` in your user folder is used until you make a `WantedClip` one), the old `FREEOPUSCLIP_*` settings still
> count, and add-ons that import the old name still work.

It comes as a **point-and-click app** (opens in your browser, no commands) and as a command-line tool.

```
long video ──► Whisper ──► AI picks highlights ──► face-tracking reframe ──► captions ──► clip_01.mp4 …
              (words +     (hook / flow / value /     (smooth, camera-          (word-by-word
               timings)      trend score each)          operator style)           highlight)
```

## Use the app (no commands)

**Windows**

1. Install ffmpeg once: open a terminal and run `winget install Gyan.FFmpeg`, then close it.
   **If winget doesn't work** (it's broken on some school/managed laptops): download
   <https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip> and unzip it into your
   **Downloads** folder. The app finds it there by itself, no settings to change. (It also looks next
   to the app, on the Desktop, in Documents, and in `C:\`.)
2. Install [Python](https://www.python.org/downloads/) if you don't have it (tick **"Add python.exe to PATH"**). **Python 3.12 is the best choice** (3.10 to 3.13 work too). A brand-new Python (3.14 or 3.15) can fail at the first install, because some parts are not made for it yet: the start files look for a suitable Python by themselves (they use `find_python.bat`, so a second Python next to a newer one is fine) and, if there is none, offer to install 3.12 with winget (`winget install Python.Python.3.12`).
3. Unzip this folder anywhere and **double-click `Start WantedClip.bat`**.
   The first time it installs what it needs (a few minutes). Then the app opens in your browser.

**Updating:** double-click **`Update WantedClip.bat`**: it fetches the latest version over this folder (your projects are kept, they live in your own WantedClip folder).

**Mac / Linux:** install ffmpeg (`brew install ffmpeg` / `sudo apt install ffmpeg`), then run `./start.sh`.

In the app: drop a video in (or paste a YouTube link), click **Get clips**, wait for the progress bar,
and download your clips. Keep the black window open while you use it; close it to stop the app.

What you can do in it:

- Pick how many clips, how long they should be, and what to look for ("funny moments", "money advice"...).
  Paste several video links at once and they are queued one after another.
- See each clip's score (hook / flow / value / trend) and why it was picked.
- Trim a clip's start and end, rename it, edit its hook text, then re-export just that clip.
  **Add a clip** from any moment you choose, or remove one you don't want.
- **Titles & hooks with AI:** keep the same moments but have the AI write catchier titles and hook lines.
- **Caption designer** (the **Design** button): font, text / highlight / outline colours, size, position, words
  per line, and the hook box, with a live preview of a real frame from your video.
- **Edit caption text:** fix words the speech recognition got wrong; each word keeps its timing.
- **Format:** vertical 9:16, square 1:1, portrait 4:5 or widescreen 16:9.
- **Tighten:** cut "um"/"uh" sounds and long pauses so clips move faster. Picture, sound and captions stay in sync.
  The label on each clip says how many seconds it saved.
- **Post text:** a short description and hashtags for TikTok, Instagram Reels or YouTube Shorts, one click to copy.
  Uses the AI if you have one, and a simple built-in version if you don't.
- **Stream Clip** (`Stream Clip.bat`, or `python -m wantedclip.streamclip STREAM --chat CHAT`): the pitch is that when GTA 6 launches you can clip hours of streams **without watching any of them**. It counts chat messages in 5-second slots, compares each slot with the stream's own normal chat speed (a rolling median, so a busy stream is judged against itself), ranks the spikes, and clips from a bit **before** each spike began, because chat reacts after the moment. One command gives you a `clips/` folder of the top moments plus `moments.txt` / `moments.csv` (when, how many times normal chat speed, score). Give it the stream video and its chat log, or just a link: YouTube VODs download their chat replay through yt-dlp, and Twitch VODs need `pip install chat-downloader` once. Chat files it understands: chat-downloader JSON, TwitchDownloaderCLI JSON, yt-dlp `live_chat.json`, or plain text lines like `1:23:45 message`. Options: `--top 10`, `--lead 15` (seconds before the spike began), `--tail 10`, `--min-score 3` (lower finds more), `--shorts` (vertical 9:16 with an end card), `--dry-run` (only list the moments). Chat with more "clip it", "lol", "omg" and emoji gets a small boost.
- **Streams tab** (in the app, next to Downloader): add a channel and walk away. Paste a Twitch or YouTube channel or live link, choose how sensitive it is, and press Start watching. It waits for the channel to go live (checking every minute), records it, reads the live chat, and clips the moments the chat goes wild, from a little before each one. Chat commands (`!uptime`), bot messages (Nightbot and friends) and promo lines are not counted. Every moment gets a rating from 0 to 100 and the words chat spammed ("LOL x39"). Moments rated above your **auto-clip** setting become clips by themselves; the rest are only **flagged** and you press **Clip it** on the ones you like; **Clip now** clips the last 45 seconds whenever you want. **Build-up** (15 seconds to 5 minutes) is how much comes before the moment. The clips are added to an ordinary project (made when the first clip is, so a stream that gives no clip leaves no empty project, and its recording is deleted when nothing was clipped; named after the channel, default framing "Follow the action"), so you export them like any other clip: your export folder, day folder, end card, own music and original-sound settings all apply, and "Export every clip by itself" (on by default) turns each clip into a finished vertical video, with the title and your folder and day-folder settings, as soon as it is cut. Without it a clip is only a cut point in the project until you press Export; the card has an **Export clips by themselves** button (it also exports the clips made so far) and an **Auto-export: on** button to switch it off. Up to 12 streams at once. **Notify me** shows a browser notification when a clip is made. YouTube chat is read through yt-dlp (the same tool that records the stream, kept up to date for YouTube's changes), so it needs nothing extra; Twitch chat needs a free helper, and the page has a one-click **Install the chat helper** button. The watch ends when you close the app, but the recordings and projects stay; when a recording ends it is converted to .mp4 so it plays in the app. Twitch and YouTube are supported (Kick is not, yet). **Disk space:** the recording is saved on your computer exactly as the stream sends it (no re-encoding), roughly 1 to 2.5 GB per hour at 720p, so a 6-hour stream is about 6 to 15 GB, and "As far back as it goes" can add many hours at once. The card shows how big it is and how much space is free. When the stream ends the recording becomes an .mp4 and the extra .ts file is deleted; deleting the project deletes its recording; a watch stops by itself, keeping everything so far, when the disk has under 2 GB left. Your exported clips are small and separate. **Automatic music:** set **Original sound** to **Remove it** (once, in Settings, to have it for every project) and the app adds a built-in track under the clip by itself. The three moods (hype, dark, chill) are made inside the app from simple sounds, so nothing is copyrighted and there is nothing to download or choose; **Automatic** picks the mood from how strong the clip is (Auto Clip and the Streams tab use it too). A song you chose yourself always wins, and **Auto music: None** keeps the clip silent. **Facecam layouts** (Framing: "Game on top, streamer's face in its own box below" and "Streamer's face on top, game below"): for gameplay with a facecam in the corner, the facecam is cut out of its corner and gets its own full-width panel, and the game picture gets another panel with that corner cropped away (so the streamer is not shown twice and the picture is centred on the game); what is left of the game is squeezed a little to fit a panel slightly shorter than before. The two panels are stacked in the tall frame with the title above. A huge facecam box (more than about a third of the picture) leaves the game picture whole. The facecam is a small face that stays in one place in the left or right third of the picture (seen in at least 30% of the looks); its box is snapped to the overlay's real border when the picture shows one. With no facecam found or no face finder on the computer, the game picture is cropped to the tall frame and follows the player (see "Follow the player"); a wide output has no room for two panels and uses the whole-screen layout. **Captions on stream clips:** a stream project has no transcript, so when a stream clip is exported the app first listens to just that clip (the speech model of your Settings, once per clip, about 10 to 20 seconds on a laptop) and puts the words into the project, so the clip is captioned like any other. Music or game noise that a speech model mishears as "thank you for watching" is dropped, a model that fails never blocks the export (the clip just has no captions), and setting the caption style to None skips the listening. **Squeezed to fit** (Framing): the whole widescreen picture is stretched to fill the full width of the tall frame, nothing cropped, so it looks squeezed in from the sides (the look of "Jynxi moments" Shorts). The title sits in the black space above it for the whole clip and the captions sit over the middle of the picture. Auto Clip has it as recipe E (used with `--keep 5`). **Watermark:** every exported video carries an animated name mark that plays over and over, every 5.4 seconds: the letters arrive one by one with a strong ease-out, a soft light travels across them, then they leave the way they came. There is no setting for it. The owner turns it off by double-clicking `Licence.bat` and typing the owner's licence code; the code is not in any file: the app only keeps a slow, salted fingerprint of it, so the zip can be shared safely. `Watermark On.bat` removes the code again. Clips exported earlier keep what they had: export them again. This stops casual use; anyone who edits the Python files themselves can still remove it. **Preview cut:** plays the original video; if your browser cannot play it (a stream recording is an MPEG-TS file until the stream ends, some downloads are .mkv or HEVC), the app makes a small playable copy of just that clip in a few seconds and plays that. Exporting never needed this: clips exported from a live recording are normal vertical H.264/AAC videos. **Closing the app does not forget your streams:** the app writes down which streams it is watching (`watches.json` in your WantedClip folder). Close the window, the black terminal, or lose power, and when you start the app again it watches those streams again by itself (the card's "What happened" says "Picked up again after the app was closed"). If it was recording a stream, it also looks back over the minutes it missed (up to about 15, as far as YouTube lets a stream be rewound). A stream you stopped yourself, and a stream that has ended, are not brought back. The radar remembers which streams it already told you about and which watches it started, so it does not repeat itself. Clips made before the restart stay in their own project in the Projects list; the picked-up watch makes a new project. **A watch never gives up by itself:** if a stream cannot be opened (YouTube changed something, the link is wrong, the network is down) or the recording keeps dropping, the card turns red ("Could not record: trying again"), shows the reason and the exact words yt-dlp said, and tries again after 20 s, 40 s, 60 s... (at most every 5 minutes) until it works or you press Stop. For YouTube it also tries other kinds of client (web_safari, tv, mweb, android_vr) when the first is refused. The red card has an **Update the downloader** button (updates yt-dlp, then restart the app). `Start WantedClip.bat` and `Auto Clip.bat` also look for a newer yt-dlp by themselves before they start (at most once a day, and a failed check never stops the app). **Look back choices:** "The last 15 minutes (quick)" uses YouTube's normal rewind, which only reaches back about 15 minutes. "The last hour", "The last 3 hours" and "The whole stream" cannot use it, because YouTube only lets the stream be fetched from its start: they download everything so far in a separate download, then keep the last hour or 3 hours (or all of it) before finding the loud moments, so they cost the same disk space and time as the whole stream while they run. **Twitch note:** the download from the start of a Twitch stream is the channel's past broadcast, and many channels only let subscribers watch those (the card then says so in plain words and the live part is still recorded). "The last 15 minutes (quick)" does not need it. **Whole-stream look back:** a normal rewind only reaches back as far as YouTube offers the recorder (often just 15 minutes). Choose "The whole stream, from its very start" to download everything before you joined in a separate yt-dlp download ("live from start"), join the picture and sound, and find the loudest moments of the whole thing. Those clips go into their own project, "... (before you joined)", with an "Open the earlier part" button; at most the 40 strongest moments are kept. This is a big download (several GB for a long stream, and it can take a long time), so the watch stops it and throws it away if you stop the watch or the disk runs low, and the raw files are deleted once joined. If it fails the card says why and the live watch carries on. **Look back** (on by default, "The last hour"): when you add a stream that is already live, the recorder starts that far back (YouTube keeps a rewind window on streams that allow it), downloads the part you missed, and finds its loudest moments, where the sound jumps far above the stream's normal level. YouTube keeps no chat from before you joined, so this part goes by sound, not chat. The moments appear on the card as "35 min before you joined", rated the same way and clipped or flagged by the same "clip by itself" rating; chat moments are held back until the recording has caught up with live. It is a bonus: if the stream cannot be rewound, or the look back fails, the card says so and the live watch carries on. If the chat cannot connect (helper missing, chat turned off, YouTube refusing), the recording carries on and the card says why, with a **What happened** fold showing the last log lines; the chat reconnects by itself. If the recording drops while the stream is still live, it reconnects as a new project ("Part 2") instead of giving up (up to 5 tries). The card always shows why a watch stopped. The network parts have only been tested with simulated streams and one short real test.
- **Live Stream Clip** (`Live Stream Clip.bat`, or `python -m wantedclip.streamclip LINK --live`): for a stream that is live right now (YouTube, or Twitch, which you can use without an account). It records the stream (yt-dlp, 720p by default to save disk space) and reads the live chat (`pip install chat-downloader`, installed by the .bat the first time), learns the stream's normal chat speed from the previous 5 minutes, and as soon as a spike has finished it cuts a clip from just before it began, about a minute after the moment. Nothing happens in the first 5 minutes (`--warmup`) while it learns what normal is. Live mode is stricter than the finished-stream mode (`--min-score 4`) so a small blip does not hide a real moment, and a much stronger spike close to a weak one is still clipped. Clips are numbered in the order they happened; `moments.txt` ranks them. If clips start too early or too late, change `--latency` (seconds the recording runs behind the chat, default 15). Stop with Ctrl+C, or it stops when the stream ends. The computer must stay on, and a long stream's recording is several GB (`--quality 480` for less). The live part has only been tested with simulated chat and a simulated clock, not against a real stream.
- **Auto Clip from your Google Drive folder** (Settings → "Auto Clip: take the videos from this folder", or `--folder` on the command line): choose a folder of videos, for example one in your Google Drive (it shows up as the G: drive when Google Drive for desktop is running, e.g. `G:\My Drive\Videos to clip`), and choose how many clips to make from each video (4 to 12, 8 to start). Then every run of `Auto Clip.bat` (or the scheduled one) clips every video in that folder and the folders inside it, oldest first, up to 5 videos a run and no new video after 3 hours. Each video gets that many clips with different formats (recipes A to H), and each finished video is moved into a `done` folder inside your folder. A video that arrived in the last 2 minutes waits for the next run (it may still be syncing); a video that gives no clips twice is left alone (listed in `autoclip\failed.txt`). The clips go to the export folder from Settings, so point that at your Drive `Ready to post` folder to have them back in Drive. The computer must be on and Google Drive for desktop running.
- **Auto Clip** (`Auto Clip.bat`, or `python -m wantedclip.autoclip`): clips videos with no clicking. Put video links (one per line) in `autoclip\links.txt` and/or video files in `autoclip\inbox`. For each video it finds clips, keeps the best 4 and gives each a different format (recipes A to D: follow the action + dynamic zoom, whole screen on black, blurred background + vivid look, centre crop + cinematic look), exports them with your Settings (export folder, day folder, own music, original sound, end card), writes the AI title and description and `post notes.txt`, then moves the video to `autoclip\done.txt`. `Schedule Auto Clip.bat` sets a Windows task for the days and time you choose (it also runs when the PC is next on). Close the app window while it runs; the log is `autoclip\last-run.txt`. It does 2 videos per run by default (`--max-videos`).
- **Original sound** (Options → Original sound, or `--sound keep|low|off`): keep the video's own sound, turn it down to 30%, or remove it. With it removed and your own music chosen (the music row), only your music is in the clip, so licensed music in the source video is not. With no music chosen it is silent. Each clip's `post notes.txt` block also has `FORMAT`, `SOURCE TYPE` and a one-line `RECIPE` (framing, zoom, captions, look, title, ending, sound, music, length) so the planner can compare results by recipe.
- **A folder for each day** (Settings → "A folder for each day inside it?"): with an export folder set, each day's clips can go in a folder made for you on the day you export, named with the date (`2026-11-11`) or `Day 01`, `Day 02`... counted from a start date you choose (the start date is Day 01). The `post notes.txt` goes in the same folder. Point the export folder at your Drive `Ready to post` folder and the Day folders match the posting plan.
- **Title on screen** (Options → Title on screen, or `--title-text`): by default the top of every clip shows the video's own name for the whole clip, shortened ("Grand Theft Auto VI Trailer 1 | Rockstar Games [4K]" becomes "GTA VI Trailer 1"), taken from the video's title or file name. Choose "A hook line, first 3 seconds" for the old behaviour. It is on the project's name, so rename the project to change the words.
- **Endings** (Options → Ending, or `--ending off|loop`): a clip just stops, or (the default) the last half second blends back into the first frame, so a Short loops without a jump (more replays, more watch time). The clip's length does not change. The old "Full trailer on the channel" end card has been removed for good: it is never drawn, and old settings that asked for it become the loop or nothing. Clips you exported earlier still have it until you export them again (they show "Edited: export again to apply").
- **Follow the action** (Framing → that option, or `--reframe action`): for gameplay and trailers with no talking face. The crop follows whatever moves on screen (a car, a fight), leaning a little toward the middle, and stays put when nothing moves. "Always follow the face" switches to this automatically when it finds no face. Gameplay clips are also picked by on-screen movement, loudness and cuts, and ratings now compare each clip with everything considered in the video.
- **Whole screen on black, title on top** (Framing → that option, or `--reframe letterbox` on the command line): the whole picture, uncropped, in the middle of a black canvas, with the clip's hook text as a white title above it for the whole clip. Good for gameplay and trailers. Colours and position can still be changed in Design.
- **YouTube downloads need a JavaScript runtime now.** The app installs the downloader with its helper (`yt-dlp[default]`, plus `deno` on 64-bit Windows) and switches on any runtime it finds (deno, node, bun or quickjs), even one that isn't on the PATH. If downloads fail with "not available" or "sign in", run `Update Downloader.bat`.
- **YouTube Shorts post pack:** Post text now starts on YouTube Shorts and gives each clip a title (under 70 characters), a description, 5 hashtags and 20 to 25 tags for the Tags box in YouTube Studio. All of it is in `post notes.txt`. The video's name is given to the AI as context.
- **Names and words to expect:** type names the video says (e.g. `Lucia, Jason, Vice City`) in the start-screen options (`--vocab` on the command line). They are given to the speech step as hints, together with the video's name, so captions spell them right. Changing them makes the speech step run again.
- **YouTube downloads need a helper.** `Start WantedClip.bat` now checks for it and fetches the portable one by itself when the computer has none (the pip one only exists for 64-bit Windows, so a Windows ARM laptop used to show "no JavaScript runtime"). If Options still shows "YouTube downloads helper: Missing", double-click `Install Download Helper.bat` (about 30 MB, works on every Windows laptop; `Update Downloader.bat` does the same when pip cannot add it).
- **Smarter picks:** sponsor reads and ads ("sponsored by", "use code", "link in the description", free trials...) and "like and subscribe" lines are never picked, whichever scorer is used. Loud, energetic moments get a boost. If the AI picks an ad anyway, it is thrown out.
- **Colour look and fade:** give every clip a colour look (vivid, punchy, cinematic, warm, cool, vintage, black and white) and fade it in from black and out at the end, picture and sound (`--grade` and `--fade` on the command line).
- **Disguise mode:** Settings has a switch that makes the whole app look like a plain study-notes page, with everything renamed. It only changes the look, is remembered in that browser, and Alt+Shift+D switches it from anywhere.
- **Background for the whole-screen layout:** choose **Black** or **Blurred picture** (`--backdrop black|blur` on the command line). Blurred keeps the whole picture in the middle with a dimmed, blurred copy filling the space above and below, and the title still on top.
A layout for each clip:** every clip card has a **Layout** choice. Use the project's framing for most clips, and set one clip to "Whole screen on black" (or the reverse) when it looks better that way, then export that clip again.
- **Zoom:** a slow push-in, or a punch-in that changes camera with each sentence (eased, never flutters).
- **Audio:** **Even out volume** (about -14 LUFS, what the big platforms aim for) and **Background music**: choose one
  track once, and it plays quietly under every clip, ducking while someone talks.
- **Brand:** in the **Design** window, add your **logo** (corner, size, strength) and a **progress bar** (colour, edge,
  thickness), both shown in the live preview. **Looks** save your whole setup (captions, brand, audio, format, tighten,
  zoom) under a name: apply one to any project, or start a new project from it.
- **Find a moment:** search what was said ("compound interest"), see every place it comes up, and make a clip from one
  with a click (it starts at the beginning of that sentence). **Find more clips** looks through the video again
  (optionally about a topic) and adds only moments that don't overlap your current clips.
- **Downloader** (the tab at the top): paste YouTube links, choose quality (or sound only), and the files are saved on your computer under `WantedClip/downloads`. One click sends a finished download to clipping. **Live streams** are recorded as they happen (for a length you choose, or until you press Stop), and then you make clips from the recording; paste the link as usual and the app notices it is live. Same limits as everywhere: no private, members-only or age-restricted videos (see Settings → YouTube login for the last one).
- **Private add-ons:** extra tabs and features can live in a folder on your own computer, `WantedClip/extras/<name>/` (in your user folder, outside the app, so updates never touch it). An add-on can have `extension.py` (`setup(ctx)` adds routes under `/api/x/<name>/`), `extension.js` (adds a tab with `FOC.addTab`) and `extension.css`. Only loaded on your own computer, never on the website version, and a broken one is skipped.
- **Pick moments by action:** for trailers and gameplay, where hardly anyone talks, the app picks the most exciting stretches by how fast the shots cut and how loud the sound gets, and starts the clip where things start happening. It switches on by itself when a video has little talking (`Pick moments by` on the home screen, or `--pick auto|text|action` on the command line). Free: no AI needed. Titles come from any words in the clip, otherwise "Action at 1:23" (use the Groq titles button for better ones).
- **Sort and select:** sort clips by order found, best score, or order in the video; tick some and **Export selected**.
  The progress bar shows roughly how much time is left.
- **Files for other apps:** each clip has a **.srt / .vtt** caption file (matching the exported video, including your
  caption edits and Tighten) and a **cover image**.
- **Download all (.zip):** every exported clip plus its caption file and cover image, and a `clips.txt` listing titles,
  hooks, times and post text.
- Preview the cut before exporting, then download, or open the folder where everything is saved
  (`WantedClip` in your user folder).
- **Keep watching while the laptop is closed** (Streams tab → "Keep watching"): while a stream is watched (or the radar is on) the app tells Windows the computer is in use, so it does not go to sleep from being idle (the screen can still turn off). Closing a laptop's lid is a separate Windows setting that normally means sleep, which stops every watch: the card shows what the lid does now and has one button, **Keep watching with the lid closed** (it makes closing the lid do nothing, plugged in and on battery, for the current power plan), and **Back to normal** undoes it. Shutting down or restarting cannot be avoided: start the app again and it picks the streams up (see "Closing the app does not forget your streams"). Double-click **`Start With Windows.bat`** once and the app starts by itself, minimised, every time you sign in (**`Stop Starting With Windows.bat`** undoes it). A closed laptop that is recording gets warm: keep it plugged in and in the open. "Check my setup" also warns when closing the lid would stop the watches.
- **Replacing or deleting the app folder ("file in use"):** when the app ends, everything it started (stream recorders, downloaders, the JavaScript helper) now ends with it, so the folder is not left locked. If Windows still says a file is in use, double-click **`Stop WantedClip.bat`**: it closes the app, its black window and every helper it started (and nothing else), then you can delete the folder. Still stuck? Close any File Explorer or terminal window that is open inside the folder, or restart the computer once. Your settings, projects and streams are kept in your own WantedClip folder, not in the app folder, so you can always extract a new zip into a new folder and start from there.
- **The radar finds the biggest streams, not just the first few YouTube lists:** each look asks YouTube two ways (the live streams with the most viewers first, and the ones it thinks fit best), for your words and for the first word with "live", "early access", "gameplay" and "launch" added (those are in many big streams' titles), a few at a time, then lists everything it found with the biggest first. A stream whose title does not contain your words ("SPEED PLAYS THE NEW GAME") still cannot be found; use **Add a channel or live link yourself** for those. Twitch streams are only looked at when you add a free Twitch key (radar settings, "Phone alerts and Twitch").
- **The radar records nothing by itself (new default):** it finds big live streams and tells you, and a stream is only recorded when you press **Watch it**. To let it record by itself again, open the radar card and switch on "Record big streams by itself when they go live" (a setting saved by an older version is treated as off until you switch it on yourself). Watches you started and the app remembers (see "Closing the app does not forget your streams") still come back after a restart, because you started them.
- **"The stream ended" is only said when it is true:** when a recording stops, the app asks YouTube/Twitch whether the stream is still live; it only decides the stream is over if two looks about 45 seconds apart both say so. A look that fails (no network, a certificate problem, YouTube's robot check) no longer counts as "ended": the watch records again straight away instead, and the card's "What happened" says what it did.
- **Late to a stream? It goes back and clips what you missed.** On the Streams tab, the radar card has **If I am late to a stream, go back and clip what I missed** (default: the whole stream). It is used by the **Watch it** button and by the streams the radar watches by itself. YouTube only lets a quick rewind reach back about 15 minutes; "The last hour", "The last 3 hours" and "The whole stream" download the stream from its very start (several GB for a long stream, it can take a while), find the loudest moments and put their clips in a project "... (before you joined)" (the 40 strongest), while the live part is clipped as it happens. Choose "Off" or "The last 15 minutes (quick)" to save disk space. Not tested on a real long stream yet.
- **Format of the clips from streams** (Streams tab, the card above the radar): choose the **Framing** (follow the action, squeezed to fit, game on top with the streamer's face below, and the others), the **Captions**, the **Title** and the **Shape** (vertical, square, portrait, widescreen) of the clips a stream makes by itself. Captions, Title and Shape can say "Same as my Settings". The change applies to new clips and to the streams being watched now (clips already exported show as out of date: export them again). Sound, music, folders and the end of the clip still follow your Settings, and you can still change a single clip in its project. **Defaults:** framing **"Game on top, streamer's face in its own box below"** (the usual streamer layout), the streamer's name as the title, and the captions follow your Settings. **Titles:** "(part 3)" and "(before you joined)" are never shown on screen any more. The **Title** choices are the streamer's name for the whole clip, **a line from what they say** (the strongest opening phrase of the clip's own words, or the streamer's name when nobody speaks; it shows for the first 3 seconds), or **No title**. **Follow the player** is a new framing for third-person games (GTA): the crop stays near the middle of the screen, where the character is, and only drifts a little toward movement, so it does not chase cars and passers-by like "Follow the action" can. It is also what a facecam layout uses when the stream has no facecam. **Captions of stream clips** are now made with at least the "small" speech model (the "base" model mishears game sound and shouting far too often; the first use downloads about 460 MB, and a clip takes a little longer), and the speech model is only told the streamer's name and your own vocabulary words.
- **No empty projects from streams:** a watch has no project while it is only recording. The project (named after the channel) appears the moment the first clip is made, either by itself or when you press Clip now or Clip it. A stream that ends with no clip leaves nothing in the Projects list, and its recording is deleted (it is kept while there are flagged moments you could still clip). The same goes for the "before you joined" project: it is only made when moments were found. Streams older versions left behind with no clips in them can be removed in one click: Streams tab, **Delete empty stream projects** (it never touches a watch that is running, a project with clips in it, or a video of your own).
- **If the app stops by itself:** `Start WantedClip.bat` now starts the app again (after 5 seconds, up to 40 times) whenever it stops unexpectedly, and the restarted app picks the streams up where they were. Close the black window, or press Ctrl+C in it, to really stop it. `crash.log` in your WantedClip folder gets a line each time the app starts and stops, any uncaught error from a background thread, and, if the program itself crashes, the stack at that moment; **Check my setup** reads it ("Did the app stop by itself?"). On the Streams tab, if the page loses contact with the app, it keeps showing your streams and says it is trying again, instead of emptying the list.
- **Sound effects** (each clip card → "Sound effects"): add a sound at a moment of the clip: **Whoosh**, **Hit**, **Boom**, **Riser**, **Ding**, **Pop**, **Air horn** or **Record scratch**. They are made inside the app from simple sounds, so nothing is copyrighted and there is nothing to download; **Listen** plays one. Choose the sound, write the moment (like `0:03.5`) or play the exported video, pause where you want it and press "Use the video's time", pick Loud / Medium / Quiet and press **Add**. **Add my own sound** takes a short sound file of yours (under 15 seconds, 6 MB; it is kept in your WantedClip folder and shows up as "Mine: ..."). Up to 20 effects per clip. The clip then says "Edited: export again to apply"; the export lays each effect over everything else (the original sound, the automatic music, or silence if the original sound is removed) at its moment, without changing anything else. Times are seconds into the exported clip.
- **Certificate errors ("CERTIFICATE_VERIFY_FAILED")**: some school and work networks, and some antivirus programs, replace YouTube's security certificate with their own, which the downloader's built-in list of trusted certificates rejects. Every YouTube action in the app (searching, downloading, recording, the radar, Check my setup) now uses the computer's own list of trusted certificates (the one the browser uses), which accepts those. If it still fails, Settings has **Network certificate problem?**: turning it on allows YouTube even when the certificate cannot be checked (only on a network you trust; restart the app after changing it). The error message says all of this in plain words.
- **Check my setup** (Settings → "Check my setup", or "Find out why" on a red stream card): tries everything the app depends on and shows each as OK / Look / Fix this with the fix in plain words: ffmpeg and its caption engine, the program parts, how old the YouTube downloader is, whether the JavaScript helper really runs, whether YouTube and Google can be reached, a real attempt to open a YouTube link (the biggest live stream the radar found, or any link you paste; nothing is downloaded), free disk space, the speech model, the face finder, your export and Auto Clip folders (it really writes a test file in the export folder), the YouTube upload login and the radar. **Copy this report** puts it all in one message you can paste to ask for help. yt-dlp's own words are shown, without the sentence it adds to every error ("please report this issue... latest version") that used to make any failure, even a blocked network, look like an old downloader.
- **Stream radar** (top of the **Streams** tab): switch it on and the app looks every few minutes for **big live streams of your game** ("gta 6" also finds GTA VI, GTA6 and Grand Theft Auto VI, as whole words) on YouTube (nothing to set up) and on Twitch (needs a free Twitch key: make an app at dev.twitch.tv/console and paste its Client ID and Secret; the secret stays on your computer). A stream with at least the number of viewers you set (500 to start) is a **find**: you get a pop-up and a beep in the app, a notification (press "Allow alerts on this computer" once), and, if you set a made-up name under "Phone alerts", a message on your phone through the free ntfy app (only the stream's title and link are sent). With "Start watching them by itself" on (the default), the app also starts an ordinary stream watch on it: it records the stream, looks back over the last 15 minutes, finds the moments, cuts the clips and exports them, using your usual export settings. Limits you can change: how many it watches at once (4 to start, up to 12), and an optional stop time per stream (Never by default: a watch carries on until you press Stop or the stream ends; remember a recording is 1 to 2.5 GB an hour). It never starts a recording when less than 15 GB is free, and any watch stops itself if the disk is almost full. Every find is announced once. **Look now** shows what is live right now, and **Watch it** starts a watch on any stream in the list, big or not. YouTube sometimes asks a computer to prove it is not a robot after many searches: the radar says so in the status line (choose your browser under Settings, YouTube login). It only runs while the app is open, and only on your own computer. The searching has only been tried against simulated answers, not the real sites: if the status line shows a problem, send it to me.
- **Title on screen styles** (Framing's neighbour in "More settings": **Title style**, and in **Design**): the title at the top of the clip is now plain words with a thick black edge and no background (**Clean**, the default, good on any picture), or **Gold** (the same in gold), **Breaking news** (white on a red box), **Soft** (white on a see-through dark box) or **Box** (the old white box with black words). Your own colours in Design still win, and a new style starts from its own colours. The end card follows the same style. Clips exported before need exporting again to get it.
- **Your choices stay put:** every choice on the start screen (Framing, zoom, captions, and so on) is saved the moment you change it, so it no longer springs back to the default when you open another tab and come back.
- **Upload straight to YouTube** (Settings → "YouTube channel", or the **Upload to YouTube** button in a project, or the **YouTube** button on a clip): connect your channel once, then send exported clips to it from the app, each with its own title, description, hashtags and tags (the "Post text" under the clip; clips without any get a basic version made on the spot). Choose who can watch (private, unlisted, public) or **schedule** them (private until the time you choose, then one more every N hours), and a category. Uploads run one after another in the background and carry on from where they stopped if the connection drops. Each clip then shows **On YouTube** with a link, and is not uploaded twice by mistake. Your own computer only (not the website or Colab versions).
  - *One-time setup (about 10 minutes, free):* the app talks to YouTube with a sign-in key that belongs to **you**, so nothing goes through anyone else's server. In Google Cloud: create a project, enable "YouTube Data API v3", open the consent screen (now called Google Auth Platform: Get started, app name WantedClip, Audience External, your email), then under Audience add your own Google address as a test user and press "Publish app" so the login does not run out after 7 days, then under Clients create a client of type **Desktop app**, download its JSON, and choose that file in the app. Then press **Connect channel**, sign in with the Google account that owns the channel and tick every box. The key file and login are saved in `WantedClip/youtube` in your user folder (private, never inside the app folder or a zip). **Disconnect** removes the login and tells Google.
  - *What Google limits, honestly:* (1) a brand-new Google project can upload about **6 videos a day** (each upload costs 1,600 of the free 10,000 daily units; the app stops the batch with a plain message when it is used up, and the allowance resets at midnight Pacific Time). (2) Google can keep every video uploaded by an app **it has not reviewed yet** (for projects made after July 2020) private. The app compares what you asked for with what YouTube says it did, tags such clips **kept private by YouTube**, and gives an **Open in Studio** link: set them to Public there (select them all, Visibility, Public). Try one clip first. Google's free review ("YouTube API Services audit") removes both limits but takes a while. Scheduling is the same: a locked video stays private. Until the review, the app is still a time saver (title, description and tags arrive filled in).

### Faster on Windows with an NVIDIA graphics card (optional)

Speech recognition is the slow part, and an NVIDIA card makes it several times faster. Double-click
**`Enable GPU.bat`** once (it installs about 1 GB of NVIDIA files), then start the app as usual. Open **Settings**:
"Graphics card" should say **Found**. If a graphics-card run ever fails, the app quietly falls back to the
processor, so nothing breaks. AMD and Intel cards aren't supported for this. (This step is the least tested part
of the project: see Status below.)

## Run it in the cloud instead (Google Colab)

Don't want to install anything? Use the notebook in [`colab/WantedClip.ipynb`](colab/WantedClip.ipynb).
Colab does the heavy work on a free Google graphics card, and you use **the normal app** in your browser.

1. Go to <https://colab.research.google.com>, choose **File > Upload notebook**, and pick `WantedClip.ipynb`.
2. **Runtime > Change runtime type > T4 GPU** (free, and much faster for transcribing).
3. Press play on **step 1** (set up, about 3 minutes), then on **step 2** (open the app). Step 2 shows a link and
   a password. Open the link, enter the password, and use the app as usual.

Keep the Colab tab open and your computer awake while you use it. Everything in the session is deleted when it
ends, so download your clips. Uploads through the link are limited to about 95 MB; paste a video link for bigger
videos. If the Cloudflare link doesn't work, switch `open_with` to "Colab's own link". The notebook also has
step-by-step cells (A to D) for using it without the app. It carries its own copy of the code; after changing the
code, rebuild it with `python colab/build_notebook.py`.

## Run it as a website (Hugging Face Spaces)

An always-on site with its own address, usable from any device. Free to start, and you can rent a graphics
card by the hour when you want speed. It sits behind a password you choose.

1. Make a free account at <https://huggingface.co>.
2. **New Space**: name it `wantedclip`, SDK **Docker** (Blank), hardware **CPU basic** (free),
   visibility **Public** (the app itself is locked behind your password).
3. In the Space, **Settings > Variables and secrets > New secret**: `APP_PASSWORD` = the password you want.
   Optional second secret: `GROQ_API_KEY` (free from console.groq.com) to switch on the AI clip picker.
4. **Files > Add file > Upload files**: build the bundle with `python deploy/make_space_bundle.py` (or take
   `WantedClip-Space.zip`), unzip it, and drag everything inside into the Space. Commit.
5. Wait for it to build (about 10 minutes the first time), open `https://<your-username>-wantedclip.hf.space`
   in its own browser tab, and sign in.
6. For speed, **Settings > Space hardware** and pick a GPU. It is billed per hour while it runs, so switch back
   to CPU basic when you're done. Variables you can set: `WANTEDCLIP_DEVICE` (`cpu` if the GPU misbehaves),
   `WANTEDCLIP_MAX_UPLOAD_MB`.

Good to know: the site refuses to start without `APP_PASSWORD`; its storage is wiped whenever it restarts, so
download your clips; the free CPU is slow at transcribing (use short videos); YouTube often blocks links from
hosting providers, so uploading the video is more reliable; Hugging Face may limit very large uploads.

## What it copies from Opus Clip (and what it doesn't)

Built from Opus Clip's publicly described features, using open-source parts. No Opus code or
private API is used.

| Opus Clip feature | Here |
|---|---|
| AI curation / ClipAnything | An LLM reads the transcript and picks self-contained, hook-first moments. "What should we look for?" steers it. |
| Virality score | Each clip gets 0-100 scores for **hook, flow, value, trend** plus a combined score. Opus's real formula isn't public; the weights here (35/25/25/15) are my guess. |
| AI reframe | Follows the speaker's face with smooth panning, hard cuts when the subject jumps, and groups nearby faces. No face found? It uses a blurred "fit" layout instead (good for gameplay and screen recordings). |
| Animated captions | Word-by-word highlighted captions (3 styles) burned in with ffmpeg. |
| Hook title | A title card for the first 3 s, written by the LLM. |
| Caption editor / brand look | Fonts, colours, size and position with a live preview, plus fixing the caption words. |
| Aspect ratios | Vertical, square, 4:5 and widescreen. |
| Remove filler words / pauses | **Tighten** cuts "um"s and long pauses. (Whisper leaves some "um"s out of its transcript, and the app can only cut what the transcript contains. Long pauses are always found.) |
| Post descriptions | Description and hashtags per platform, copy with one click. |
| Brand template | Logo watermark, progress bar, caption fonts and colours, saved as named **Looks**. |
| Background music | One track under every clip, with ducking while someone speaks. |
| Subtitle files | Download .srt / .vtt per clip. |
| Moment search / more clips | Search the transcript and clip from a hit; find more clips on request. |
| Works with no AI at all | "Basic" mode uses a built-in scorer. Weaker, but zero setup. |

**Not built yet:** active-speaker detection and split-screen for 2+ people, B-roll, emoji in captions, dubbing and
translated captions, publishing/scheduling.

## Who picks the highlights

| Option | Cost | Notes |
|---|---|---|
| Smart: local AI | free, private | Needs [Ollama](https://ollama.com) running with any chat model (`ollama pull llama3.1:8b`). The app auto-picks one you've installed. If Ollama isn't running it falls back to Basic. |
| Smart: online AI (Groq) | free tier | Paste a free key from console.groq.com in **Settings**. Stored only on your computer. |
| Basic | free | No AI. Scores moments by hook words, pace and pauses. |

Speed tips for laptops: leave speech recognition on **Fast**, and export at **720×1280**.
Transcription is the slow part and is saved, so re-exporting is quick. The first run downloads the
speech model (a few hundred MB).

## Command line (optional)

```bash
python -m wantedclip "C:\videos\podcast.mp4" --dry-run        # just show which clips it would make
python -m wantedclip "C:\videos\podcast.mp4"                  # render them
python -m wantedclip video.mp4 -n 8 --min 25 --max 50 --find "surprising facts" --caption-style green
python -m wantedclip video.mp4 --tighten natural            # also cut ums and long pauses
python -m wantedclip video.mp4 --both-layouts               # every clip twice: cropped, plus a whole-screen-on-black copy in whole-screen/
python -m wantedclip video.mp4 --normalize --music beat.mp3 --zoom dynamic
python -m wantedclip "https://youtu.be/..." --llm none        # basic mode
```

Output goes to `output/<video name>/`. Edit `highlights.json` (clip start/end seconds) and run the same
command again to re-render with your edits. See `python -m wantedclip --help` for everything.

## How it picks clips

The transcript is split into numbered lines. The LLM is shown `[id|mm:ss] text` and answers with line
**ids**; the code maps those to exact times (small local models can't be trusted to copy timestamps).
Clips always start and end on whole lines, are padded slightly, de-duplicated and ranked.

## Development

```bash
pip install pytest && python -m pytest
```

## Status

What has been verified (about 280 automated tests, plus manual checks):

- Highlight selection, JSON parsing, caption timing, camera-path smoothing, and the whole pipeline
  through real ffmpeg (clip size, audio, duration), caching and hand-edited highlights.
- The app's server: upload, progress, export, trimming, adding and removing clips, stale detection, the
  zip download, formats, security checks (it only answers to this computer and needs a per-session token), and
  the password-protected website mode (also built and run in a real Docker container).
- The app's screens, driven in a real browser (Chromium) with a fake transcript and fake AI.
- Caption designer output (the subtitle file's fonts, colours, sizes, positions), the live preview image, and
  the caption-text editing algorithm.
- **Tighten:** the clip really gets shorter by what the plan says, picture and sound stay the same length,
  every output frame comes from the moment the plan says (checked by brightness-coded test video), and the
  captions land inside the shortened video.
- **Audio:** measured with ffmpeg: quiet and loud sources both land near -14 LUFS when evened out; background music is
  really in the file, and drops by well over 8 dB while a (test) voice is talking, then comes back.
- **Brand:** the logo lands in the chosen corner (checked pixel by pixel, including transparency), and the progress bar
  fills in proportion to how far through the clip a frame is; the live preview and the export agree.
- **Zoom:** the subject really gets bigger by the planned amount, in both the face-following and the blurred layouts.
- **Search / find more:** phrase, nearby-words and word-start matching; new clips never overlap existing ones, and the
  existing clips and their videos are left alone.
- Face-following on a video where a portrait photo slides across a wide frame and cuts back.

**Not yet run for real** (the test machine had no GPU and couldn't reach these), so expect to report bugs:

- Actual Whisper transcription, and actual Ollama/Groq calls with real models. (The AI-written titles, hooks and
  post text are tested with a fake AI that returns the right shape; real models may phrase things differently.)
- The YuNet face detector (the default; downloads a ~230 KB model on first use). Only the Haar
  fallback was exercised.
- Playing exported clips inside the app in Chrome/Edge (the test browser can't decode H.264),
  and the native "Choose a video" file picker.
- Windows specifics: fonts (Impact etc. in the caption designer), paths, and the **Enable GPU.bat** step
  (the logic is unit-tested with a pretend install, but no real NVIDIA card was available).
- The Colab links (Cloudflare tunnel / Colab proxy) and a live Hugging Face Space deployment.
- Background music with a real song and real speech (the test uses tones): the duck depth is tuned by measurement, not by
  ear, so listen to one clip and use the volume choice if it is too loud or too quiet.
- Logo and progress bar on the platforms' own screens: TikTok, Reels and Shorts draw buttons and text over the edges, so
  keep the logo off the bottom-right and check where the bar sits.
- Tighten cuts on real speech: the timings come from Whisper and can be a little off, so listen to a tightened
  clip once before posting. The "natural" level keeps extra air around each cut for this reason.

Only clip videos you have the rights to use.
