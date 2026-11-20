# WantedClip on a server (use it from your phone on its own)

The app runs on a server that is always on and watches the streams, records, clips and exports by itself. Your phone (or any device) is a
window onto it: open one private address, sign in with a password, and you see the same streams, clips and Editor everywhere. Your own PC can
be off.

**What it costs:** an Oracle "Always Free" server is free (see below). A small paid server is about £4 to £8 a month. Tailscale (the private
link) and ntfy (phone alerts) are free.

**The one real risk:** YouTube often treats servers in data centres as robots, so the recorder can fail with "Sign in to confirm you're not
a bot". The fix is to give the server your YouTube login (step 5). Try it with one stream before you rely on it.

## 1. Get a server

Pick one:

* **Oracle Cloud "Always Free" (free).** Sign up at oracle.com/cloud/free (it asks for a card to prove you are a person; it is not charged for
  the free machine). Create an *instance*: image **Ubuntu 24.04**, shape **VM.Standard.A1.Flex** (ARM) with 4 CPUs and 24 GB memory, and a
  boot volume of 100 to 200 GB. Download the SSH key it offers. If it says "out of capacity", try again later or another region.
* **Any small VPS** (Hetzner, DigitalOcean, Vultr, ...): Ubuntu 24.04, at least 2 CPUs, 4 GB memory and 80 GB disk (recordings are big:
  about 3 GB an hour for each stream at 1080p; old footage without clips is deleted by itself).

## 2. Put the app on it and run one command

From your PC (Windows PowerShell), with `WantedClip-latest.zip` in the current folder and the server's address in place of `SERVER_IP`
(for Oracle the user is `ubuntu`):

```
scp WantedClip-latest.zip ubuntu@SERVER_IP:~
ssh ubuntu@SERVER_IP
```

On the server:

```
sudo apt-get install -y unzip
unzip WantedClip-latest.zip
cd WantedClip
bash deploy/server/install.sh
```

The script installs Docker and Tailscale, shows a link to sign in to Tailscale, asks you to choose a password, starts the app and prints the
address to open. The first start builds the app, which takes a few minutes. It starts again by itself after a crash or a server restart.

## 3. Open it on your phone

1. Install the free **Tailscale** app on your phone and sign in with the same account you used in step 2. Switch it on.
2. Open the address the script printed, for example `http://100.101.102.103:8795/`, and sign in with your password.
3. Add it to your home screen (the browser menu, "Add to Home screen") so it opens like an app.

Only your own devices can reach it: the app listens only on the Tailscale address, not on the internet.

## 4. Connect your YouTube channel

In the app: Settings, **YouTube channel**, add your Google key file, press **Connect channel**. Sign in on the phone. Google ends on a page that
says it can't be reached: that is expected. Copy the **whole address** from the address bar (it starts with `http://127.0.0.1`), paste it into
the box under the Connect button and press **Finish**. (Or copy the `youtube` folder of your PC's WantedClip folder into `data/youtube` on the
server: the login works from any machine.)

## 5. If YouTube says "confirm you're not a bot"

Open a **private window** on your PC, sign in to YouTube, and export your cookies with a "cookies.txt" browser extension (the app's error
message explains why a private window works best). Copy the file to the server as `deploy/server/data/cookies.txt`
(`scp cookies.txt ubuntu@SERVER_IP:~/WantedClip/deploy/server/data/`). The app uses it for every YouTube action. Cookies run out after a
while: export a fresh file when it complains. Then Settings, **Check my setup**, tells you if YouTube opens.

## Everyday

* **Phone alerts:** Streams, radar settings, Phone alerts: choose a made-up name, install the free **ntfy** app, subscribe to the same name.
* **Update:** upload the new zip, unzip it over the old folder, run `bash deploy/server/install.sh` again (it keeps your password and data).
* **Look at it:** `sudo docker logs --tail 50 wantedclip`.
* **Back up:** copy the `deploy/server/data` folder (projects, settings, YouTube login).
* **Stop it:** `cd deploy/server && sudo docker compose down`.

## Good to know

* Oracle may switch off a free machine it thinks is idle. A machine that is busy watching streams is not idle.
* If you ever want the app open to the whole internet instead of Tailscale, put an HTTPS front (for example Caddy with a free DuckDNS name)
  in front of it first: the login travels in the clear on plain http.
* Not tested here on a real server (only built and run in a container): tell me what the script prints if a step fails.
