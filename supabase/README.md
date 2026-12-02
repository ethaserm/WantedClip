# Setting up accounts (Supabase), step by step

This is done once, by the owner. It takes about 10 minutes and costs nothing.

## 1. Make the project
1. Go to <https://supabase.com> and sign in (with GitHub or an email).
2. Press **New project**. Name it `WantedClip`. Pick the region closest to most of your users. Make a **database password** and save it in a password manager (you will almost never need it).
3. Wait until the project says it is ready.

## 2. Let people sign up straight away
Supabase's built-in email can only send a few emails an hour, so turn off the "confirm your email" step:
1. Open **Authentication**, then **Sign In / Providers** (or **Providers**), then **Email**.
2. Turn **Confirm email** OFF and press **Save**.

(With it off, one account for each computer is what stops people making lots of accounts.)

## 3. Put the rules in
1. Open **SQL Editor**, press **New query**.
2. Open the file `supabase/schema.sql` from this folder, copy ALL of it, paste it in, press **Run**.
3. It should say "Success". You can run it again later; it only adds what is missing.

## 4. Give the app the address and the public key
1. Open **Project Settings**, then **API** (or **API Keys**).
2. Copy the **Project URL** (looks like `https://abcdefgh.supabase.co`) and the **anon** key (long, starts with `eyJ`) or the **publishable** key (starts with `sb_publishable_`).
3. Put them in `wantedclip/cloud.py` (`SUPABASE_URL` and `SUPABASE_ANON_KEY`) and release a new version, or send them to whoever is helping you.

These two are **public on purpose**: they are in every copy of the app. They cannot read or change anything the rules in `schema.sql` do not allow.
**NEVER copy the `service_role` key or the `secret` key** anywhere in this project. Anyone who has it can do anything to your accounts.

## 5. Make yourself the owner
1. Start the app, create your own account (your email, a password).
2. Back in Supabase **SQL Editor**, run this ONE line with your email:
   `update public.profiles set is_admin = true where email = 'you@example.com';`
3. In the app, open **Settings**, then **My account**, press **Check now**. An **Owner / Accounts** page appears in the left menu.

Only you can do step 5.2, because only you can log in to Supabase. Nobody can make themselves the owner from the app.

## What the owner can do (Accounts page)
- See everyone: last seen, app version, a short code of their computer, clips exported (7 days / 30 days / all), projects started, and the rule checks (credit line on or off, watermark on or off and whether a code is in, the connected YouTube channel name).
- **Switch off** an account (with a reason they will see) and **Switch on** again. It stops the app for that person at its next check (every 20 minutes and at start), even without internet.
- **Limit**: clips they can export each month. Empty = no limit.
- **Reset computer**: for a person who changed computer (each account belongs to one computer; each computer has one account). The owner account can be used on any number of computers.
- Downloads of each release file, counted by GitHub (nothing about who).

## What is kept, and what is never kept
Kept: email, a one-way code of the computer, app version, last seen, projects started and clips exported each day, and the rule checks above. Never: videos, links, titles, file names, passwords (Supabase keeps those, scrambled).
People can delete their account and everything kept about it in **Settings**, **My account**.
Because people (some under 18) give you their email and usage, keep the Supabase project private, never export or share the list, and delete accounts when asked.

## Limits to know about
- The app's code is public. Someone who edits their own copy of the files can remove the check. This stops friends and casual users, not people who really try.
- A copy that is never updated, or never goes online, is not reached by a switch-off. Only people on the version with accounts are.
- The free Supabase plan pauses a project that has had no requests for a week. The app asks every 20 minutes, so this will not happen while anyone uses it, and you will be using it every day.
