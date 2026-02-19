Scan the `Recruiting/Camp Invites/` folder for all image files using the Glob tool. Read every image file using the Read tool — Claude can read images directly.

For each image, extract the following fields:
- **School** — the university or program sending the invite
- **Camp Type** — e.g. ID Camp, Elite ID Camp, Residential Camp, College ID Clinic
- **Date(s)** — specific dates or date ranges
- **Location** — venue name, city, state
- **Grades/Eligibility** — who the camp is open to
- **Cost** — if listed
- **Registration URL** — any link to register
- **Contact** — any email or contact person listed
- **Source** — the image filename (e.g. IMG_4027)

Then open `Recruiting/Camp Invite Tracker.md` and do the following:

1. **Add new entries** — if a camp from an image is not already in the tracker (match on school + date), add a new row
2. **Update existing entries** — if the camp is already tracked but any field is missing or outdated, update it
3. **Set status** automatically:
   - If the camp date has already passed (compare to today's date): set status to `expired`
   - If the camp date is within 30 days from today: set status to `⚠️ upcoming` and note the urgency
   - If the camp date is in the future beyond 30 days: set status to `invited`
   - If no date is given: set status to `invited`
4. **Do not duplicate** — if the exact school + date combination already exists in the tracker, skip it
5. **After processing**, print a summary of:
   - How many new entries were added
   - How many entries were updated
   - Any camps flagged as ⚠️ upcoming (within 30 days)
   - Any camps where a registration URL or date is missing

Today's date should be inferred from the system. Always compare dates carefully when setting status.
