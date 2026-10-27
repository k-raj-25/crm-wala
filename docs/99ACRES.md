# 99acres leads

Every enquiry on the firm's 99acres listings and projects becomes a lead in CRM Wala on its own, tagged `99acres`. By default it goes straight to a salesperson, who is notified (see **Settings → Lead assignment** for who gets them and how they are chosen). If the owner picks **Review portal leads first** there, enquiries instead wait with the status **Awaiting review** and no owner until the owner (or an admin) picks who handles each one and moves it to **New enquiry**.

## Connect (owner, 2 minutes)

1. Go to **Integrations → 99acres → Connect**.
2. Enter the username (or email) and password of the firm's **99acres advertiser account**, the one used on 99acres.com to see responses.
3. Press **Connect 99acres**. The login is checked with 99acres straight away. If it is wrong, 99acres' own message is shown and nothing is saved.
4. Enquiries from the **last 7 days** are brought in at once. After that the CRM asks 99acres for new ones **every 15 minutes**.

The password is stored encrypted and is only ever sent to 99acres. **Manage** shows when 99acres was last checked, has a **Check now** button, and lets you change the login. If the password is changed on 99acres, the card turns to **Reconnect** and shows 99acres' message instead of silently missing leads. If 99acres is down, the card shows **Error** and the next check retries by itself.

If 99acres answers "access denied" or something the CRM can't read, ask your 99acres account manager to switch on **API access (responses API / CRM integration)** for the account. Some accounts need it enabled before the login works from outside 99acres.com.

## Optional: instant lead push

The 15-minute check is enough for most firms. To get each enquiry the moment it arrives, open **Integrations → 99acres → Manage → Get enquiries the moment they arrive**, copy the **lead push link**, and email it to your 99acres account manager asking them to switch on **lead push** to that URL. 99acres posts each enquiry as XML (form field `Xml`); the CRM answers `<status>Y</status>` per query id. JSON and form posts also work.

An enquiry that arrives both ways (push and the 15-minute check) is added once, because both carry the same 99acres query id.

## Optional: forwarded emails

Firms without API access can forward 99acres "response" emails to the inbound email webhook shown in the same panel (via SendGrid/Postmark/Mailgun inbound parse or Zapier Email Parser). Mail from 99acres is recognised and turned into a lead.

## Hosting

The 15-minute check runs as the `jobs.sync_99acres` Celery beat task, and also through `POST /api/v1/internal/run-jobs` for hosts without a worker (the GitHub Actions scheduler in `.github/workflows/jobs.yml`). Nothing else needs configuring. `NINETYNINE_ACRES_PULL_URL` overrides the 99acres responses-API URL, only needed if 99acres gives the firm a different one.

## What is filled in

| 99acres | CRM lead |
|---|---|
| Name | first / last name |
| Phone, Email | phone, email |
| QryInfo (message) | description, plus BHK, buy/rent, budget read from it |
| CmpctLabl (listing) | description; linked to the project whose name appears in it |
| ProjId / ProdId | `custom.portal_property_id` |
| QueryId | `custom.portal_enquiry_id` (used to avoid duplicates) |
| everything else | `custom.portal_raw` |

The same buyer enquiring again (on 99acres or elsewhere) gets the tag `repeat enquiry` and a pointer to the existing lead.
