# Days Since Russia Threatened Nuclear War

A one-page, tongue-in-cheek "days since last accident" board for Russian nuclear threats.

- **index.html**: the website.
- **data/incidents.json**: the threat log that the website reads.
- **scripts/check_news.py**: searches the news every 6 hours for possible threats.
- **scripts/check_reports.py**: filters the hazard reports visitors send in through your Google Form.
- **scripts/approve.py**: adds a threat to the log after you confirm it.
- **data/config.json**: where you paste your Google Form links.
- **.github/workflows/**: tells GitHub when to run those scripts.

Everything runs free on GitHub. You don't need a server and you don't install anything.

---

## One-time setup (about 20 minutes)

### 1. Make a GitHub account
Go to https://github.com/signup and create a free account. Your username will be part of your web address, e.g. `billsmith` → `billsmith.github.io`.

### 2. Create the repository (the project folder)
1. Click the **+** at the top right, then **New repository**.
2. Name: `nuke-tracker` (or whatever you like; it becomes part of the address).
3. Choose **Public**. Free hosting needs this.
4. Check **Add a README file**, then click **Create repository**.

### 3. Upload the main files
1. Unzip the download on your computer.
2. In your new repository, click **Add file → Upload files**.
3. Drag in `index.html`, `README.md`, and the **data** and **scripts** folders.
4. Click **Commit changes**.

### 4. Add the two robot files
Your computer usually hides the `.github` folder, so it's easiest to create these by hand:
1. Click **Add file → Create new file**.
2. In the name box, type exactly: `.github/workflows/check-news.yml`
   (typing the `/` creates the folders automatically.)
3. Open `check-news.yml` from the unzipped folder in Notepad/TextEdit, copy everything, and paste it into the big box.
4. Click **Commit changes**.
5. Repeat for `.github/workflows/approve.yml`.

### 5. Give the robot permission to save
**Settings → Actions → General →** scroll to **Workflow permissions** → choose **Read and write permissions** → **Save**.

### 6. Turn on the website
**Settings → Pages →** under "Build and deployment" set **Source: Deploy from a branch**, **Branch: main**, folder **/ (root)** → **Save**.
After a minute or two your site is live at:
`https://YOUR-USERNAME.github.io/nuke-tracker/`

### 7. Test the news robot
**Actions** tab → (click the green button to enable workflows if asked) → **Check the news** → **Run workflow**.
After it finishes (about a minute), it will either do nothing, which means nothing new was found, or open an Issue for you to review.

### 8. Set up hazard reports from visitors (about 10 minutes)
This puts a working **File a hazard report** button on the site. Until you do it, the button says "Hazard reports open soon."

**Make the form**
1. Go to https://forms.google.com and start a **Blank** form.
2. Title: `Hazard Report: Russian Nuclear Threat`
   Description: `Spotted a Russian official or state TV host threatening the West with nukes? Paste the news link. A robot checks it, then a human confirms it before the counter resets. Please don't include personal information.`
3. Add these questions **in this order**. The filter reads them by position.
   1. `Link to the news article`: **Short answer**, turn on **Required**. Click the ⋮ menu → **Response validation** → **Text** → **URL**.
   2. `Who made the threat? (optional)`: **Short answer**.
   3. `Anything we should know? (optional)`: **Paragraph**. Click ⋮ → **Response validation** → **Length** → **Maximum character count** → `500`.
4. **Settings** tab → **Responses**: set "Collect email addresses" to **Do not collect**, and make sure **Limit to 1 response** is **off**, so visitors don't need to sign in.

**Connect it to a sheet and publish the responses**
5. **Responses** tab → **Link to Sheets** → **Create a new spreadsheet**.
6. In that spreadsheet: **File → Share → Publish to web**. In the first box pick **Form Responses 1**, in the second pick **Comma-separated values (.csv)** → **Publish** → copy the link it shows.
   (This makes the responses sheet viewable by anyone who has that link. It's a long random link and nobody else will see it, but that's another reason the form says not to include personal information.)

**Tell the site about it**
7. Back in the form, click **Send** → the 🔗 link tab → copy the form link.
8. In your GitHub repository open `data/config.json` → pencil icon → paste the two links between the quotes:
   ```
   {
     "report_form_url": "PASTE THE FORM LINK HERE",
     "responses_csv_url": "PASTE THE PUBLISHED CSV LINK HERE"
   }
   ```
   → **Commit changes**. The button goes live within a couple of minutes.

**What the filter does with each report.** It runs automatically with the news check every 6 hours. A report becomes an issue for you **only** if it:
- is a working web link,
- comes from a known news outlet (the `NEWS_SITES` list in `scripts/check_reports.py`; add more there),
- was published in the last 7 days (when the article shows its date),
- passes the same strict rules (a Russian official + a nuclear word + a threat word),
- and hasn't already been flagged or logged.

Reports that pass show up as **"📝 Reader report: …"** issues. You confirm or close them the same way as the robot's. Everything else is dropped silently. The full list of submissions is always in your Google Sheet, and the reason each one was dropped is in the **Actions** tab log.

Heads-up: some big sites (Reuters, the Wall Street Journal and others) block robots. When that happens the filter judges the report by the words in the link, and the issue tells you so. Open those links before confirming.

---

## Day-to-day: approving threats

When the robot finds something, it opens an **Issue** titled "🚨 Possible threat: …". GitHub emails you, and the free **GitHub mobile app** will notify you.

- **Real threat aimed at the West?** Open the issue → **Labels** (right side, or the gear icon on mobile) → pick **confirmed**. The counter resets within a few minutes, and the issue closes itself.
- **False alarm?** Just **Close issue**. Nothing changes.

**Add a threat the robot missed:** open a **New issue**, give it a short title (that becomes the summary), paste the article link(s) in the body, optionally add a line `Date: 2026-12-06`, create it, then add the **confirmed** label.

**Undo a mistake:** open `data/incidents.json` in the repository, click the pencil icon, delete that entry (everything from its `{` to its matching `},`), and commit.

**Fill in "Who":** confirmed threats show the who column as "—" until you add it. Edit `data/incidents.json` the same way and type a name into `"who": ""`.

---

## Tuning the strict rules
Open `scripts/check_news.py` and edit the four word lists near the top:
- **WHO**: Russian officials and TV personalities.
- **NUCLEAR**: nuclear words.
- **THREAT**: threat words.
- **EXCLUDE**: headlines containing these are skipped (power plants, opinion pieces, etc.).

A headline has to match at least one word from each of the first three lists and none from EXCLUDE.

## Good to know
- The robot (news and reader reports) runs every 6 hours on GMT: 00:07, 06:07, 12:07 and 18:07. In Minnesota that's 6:07 PM, 12:07 AM, 6:07 AM and 12:07 PM in winter, an hour later in summer. GitHub sometimes runs scheduled jobs 10 to 30 minutes late.
- After you confirm a threat, the site can take up to about 5 minutes to show it.
- The whole site runs on GMT. "Today" flips at midnight GMT (6 PM Central in winter, 7 PM in summer). The YES/NO answer says YES only on a day with a confirmed threat.
- The count starts the first time the news robot runs (step 7). Until then the page shows day one.
