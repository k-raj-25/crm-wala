# NoBroker leads

Every enquiry NoBroker sends the firm becomes a lead in CRM Wala on its own, with the status **Awaiting review**, the tag `nobroker` and no owner, the same as 99acres leads.

## Why it reads email

NoBroker has no lead API for owners, builders or agents, and its login is a one-time code sent to a phone, so the CRM cannot log in to NoBroker on the firm's behalf the way it does for 99acres. What NoBroker does send is an **email alert for every enquiry**. The CRM reads those alerts from the mailbox they go to.

## Connect (owner, 2 minutes)

1. Go to **Integrations → NoBroker → Connect**.
2. If the company email is set up in **Settings → Email**, pick **Use the company email** (the default when it exists). Otherwise pick **Use a different mailbox** and enter the address NoBroker writes to and its **app password** (Gmail / Google Workspace: myaccount.google.com/apppasswords). Gmail, Outlook/Hotmail, Zoho, Yahoo and Rediffmail servers are filled in from the address; for anything else enter the IMAP server.
3. Press **Connect NoBroker**. The mailbox login is checked straight away; a wrong password shows the server's message and nothing is saved.
4. NoBroker mail from the **last 7 days** is read at once. After that the inbox is checked **every 15 minutes**.

Only mail from NoBroker whose subject looks like an enquiry (interested, enquiry, contact, lead, visit, call back, …) is read. Newsletters and listing tips are left alone. The inbox is opened read-only: nothing is marked read, moved or deleted. The password is stored encrypted.

**Manage** shows when the mailbox was last checked and what was found, has **Check now**, and lets you change the mailbox. A revoked app password turns the card to **Reconnect**; a mail-server outage shows **Error** and the next check retries by itself.

### Numbers hidden by NoBroker

Some NoBroker alerts show the number masked (98XXXXXX10). Those can't be called, so no lead is made unless the alert also has an email address. The Manage panel says how many alerts had the number hidden; open those in NoBroker.

## Optional: push and forwarding

**Manage → Other ways to bring NoBroker leads in** has:

- a **lead push link** (`/api/v1/inbound/nobroker/<token>`) for NoBroker's team if they can send leads to a CRM for your account. It takes one record, a list, or `{"leads": [...]}`, as JSON or form fields. A NoBroker lead id (`lead_id`, `enquiry_id`, …) prevents duplicates.
- the **email forwarding webhook**, for firms that would rather forward the alerts with an inbound email service (SendGrid/Postmark/Mailgun inbound parse or Zapier Email Parser) than connect a mailbox. Mail from nobroker.in / nobroker.com is recognised. The same alert read from the mailbox and forwarded is added once (same Message-ID).

## Hosting

The 15-minute check runs as the `jobs.sync_nobroker` Celery beat task, and through `POST /api/v1/internal/run-jobs` for hosts without a worker. The server needs outbound access to the mail server on port 993 (IMAP over SSL).

## What is filled in

Name, phone, email, city/locality, budget and message are read from "Label: value" lines or the alert's HTML table. The property in "interested in your property …" is kept in the description and linked to the project whose name appears in it. BHK and buy/rent are read from the text, AI clean-up (if switched on) flags brokers and spam, and a buyer who enquired before (on any portal) gets the tag `repeat enquiry`.
