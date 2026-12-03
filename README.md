# Dynamic QR generator on Vercel (free)

Create QR codes, change where they point anytime, and see scan stats:
scans per day, iPhone vs Android, browser, country and city.
No IP addresses are stored.

You need: a free GitHub account, a free Vercel account. No coding.

---

## Step 1: Put the files on GitHub
1. Go to github.com, sign in, click **+ → New repository**.
2. Name it e.g. `my-qr`, choose **Private**, click **Create repository**.
3. Click **uploading an existing file**, drag in `app.py`, `requirements.txt`
   and `README.md`, then click **Commit changes**.

## Step 2: Create the project on Vercel
1. Go to vercel.com and **sign up with GitHub** (Hobby plan, free).
2. Click **Add New → Project**, pick your `my-qr` repository, click **Import**.
3. **Project Name matters**: it becomes your address, e.g. `myqr-shop` →
   `https://myqr-shop.vercel.app`. This address is printed inside every QR code,
   so choose one you'll keep.
4. Click **Deploy**. (The site will show a database error for now. That's expected.)

## Step 3: Add the free database
1. In your project, open the **Storage** tab → **Create Database** → choose **Neon** (Postgres).
2. Pick the **Free** plan and a region close to you (e.g. Singapore or Mumbai if offered).
3. Connect it to your project. Vercel adds `DATABASE_URL` for you automatically.

## Step 4: Set your password and address
In the project: **Settings → Environment Variables**, add two:

| Name | Value |
|---|---|
| `ADMIN_PASSWORD` | a strong password you'll remember |
| `BASE_URL` | your address from step 2, e.g. `https://myqr-shop.vercel.app` (no slash at the end) |

## Step 5: Redeploy
**Deployments** tab → click the **⋯** on the latest one → **Redeploy**.

## Step 6: Use it
Open `https://YOUR-PROJECT.vercel.app/admin`.
Log in with any username and your `ADMIN_PASSWORD`.

- **Create:** enter a name and destination, then click the QR image to download the PNG.
- **Change destination:** edit the URL and click **Save**. Printed codes keep working.
- **Stats:** click the scan count next to a code.
- **Pause:** temporarily turns a code off.

**Test with your phone before printing anything.**

---

## Good to know
- **Don't change `BASE_URL` or rename the project after printing codes:** old codes would break.
  If you later buy your own domain, add it under Settings → Domains *before* printing,
  and set `BASE_URL` to it.
- **First scan after a quiet period can take a second longer:** the free database sleeps when idle.
- **Free plan terms:** Vercel's Hobby plan is for personal, non-commercial use.
  If you start using it for a business, move to a paid plan or another host.
- **Locations** come from Vercel's built-in approximate geolocation (country/city), so they can be off,
  especially on mobile data.
- **Updating the code later:** upload the changed file to GitHub. Vercel redeploys automatically.
