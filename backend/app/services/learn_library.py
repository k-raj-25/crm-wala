"""Starter guides for Real Estate Learning: sales training, property knowledge, real estate information and useful links.

Every company gets these once, the first time anyone opens Real Estate Learning or the Learn & Grow front page. They are
ordinary Learn & Grow items after that (created_by is empty, shown as "Starter guide"), so the owner can edit, reorder or
remove them; removed ones don't come back. Article text uses a tiny format the app understands: "## " starts a heading,
"- " a bullet, "1. " a numbered step, and a blank line a new paragraph.

Facts are kept general on purpose (rules, rates and limits change): where a number is given, the guide says to check it.
"""
from __future__ import annotations

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import LearnItem, Workspace

VERSION = 1
CATEGORIES = ["Sales training", "Property knowledge", "Real estate information", "Useful resources"]


def _a(category: str, title: str, minutes: int, description: str, body: str) -> dict:
    return {"category": category, "title": title, "kind": "article", "minutes": minutes, "description": description, "body": body.strip()}


def _l(title: str, url: str, description: str) -> dict:
    return {"category": "Useful resources", "title": title, "kind": "link", "minutes": None, "description": description, "url": url, "body": None}


STARTER: list[dict] = [
    # ---- Sales training -------------------------------------------------------------------------------------------------
    _a("Sales training", "The first call: a simple script", 5, "Open, understand the need and book the site visit in about three minutes.", """
Call within five minutes of a new lead. The sooner you call, the more likely they pick up and still remember the enquiry.

## Open (15 seconds)
- "Hi, this is <your name> from <company>. You asked about <project> on <portal>. Is this a good time for two minutes?"
- If it isn't, agree a time and save it as a follow-up in the CRM before you hang up.

## Understand (2 minutes)
- Buying to live in, or as an investment?
- Which areas or sectors? How far from work or school is fine?
- How many bedrooms do they need?
- What is the budget, and will they take a home loan?
- When do they want to buy or move?
- Who else decides: spouse, parents, a partner?

## Next step (30 seconds)
- Offer two site-visit slots: "Saturday 11 AM or Sunday 4 PM?"
- Send the project details on WhatsApp right after the call.
- Write their answers on the lead so anyone can pick it up.

Tip: listen more than you talk. Repeat their need back in one line, for example "So, a 3 BHK near Golf Course Road, ready to move, around 2.5 crore."
"""),
    _a("Sales training", "Running a great site visit", 6, "What to do before, during and after a visit so it turns into a booking.", """
## Before
- Confirm the visit the evening before and again that morning, with the location pin.
- Know the project: tower status, flats still available, prices, offers and the possession date.
- Shortlist two or three flats that fit the buyer. Not ten.

## During
- Start with the location and approach road, then the amenities, then the flat.
- Show the flat at the time of day it looks best.
- Point out what matters to this buyer: a school nearby, parking, sunlight, Vastu, the view.
- Notice what they like and what they don't. Write it down after.

## After
- Ask: "Of the flats we saw, which one did you like most?"
- Send the price sheet and payment plan for that flat on WhatsApp the same day.
- Log the visit in the CRM and set the next follow-up within 48 hours.
"""),
    _a("Sales training", "Handling common objections", 6, "Calm answers to \"too expensive\", \"I'll think about it\" and \"prices will fall\".", """
An objection is a question. Answer it calmly, then ask for the next step.

## "The price is too high"
- Ask "Too high compared to what?" to learn what they are comparing it with.
- Break the price down: price per sq ft of carpet area, and what is included (parking, club, power backup).
- Show a smaller size, another floor in the same project, or a nearby project within budget.

## "I'll think about it"
- Ask gently what is holding them back: price, location, timing or the family's approval.
- Offer a second visit with the family.

## "Prices will fall, I'll wait"
- Share how prices in the area moved recently, from your own deals or the builder's price lists.
- Waiting also costs: rent paid meanwhile, and the best flats in a good tower go first.

## "The other project is better"
- Never run the other project down. Compare fairly: location, the builder's record, possession date, carpet area and the total cost.
"""),
    _a("Sales training", "Follow-ups that don't annoy", 4, "A simple rhythm, and something new to say every time.", """
- Follow up within 24 hours of every call or visit.
- Every message should bring something new: a photo, a floor plan, a price update, an offer or a resale option.
- For an active buyer a good rhythm is day 1, day 3, day 7, then once a week.
- Mix calls and WhatsApp. At the end of each chat, ask when to talk next and put it in the CRM.
- If they go quiet for three weeks, send one friendly "Still looking?" message before marking the lead lost.
- Never send the same template twice.
"""),
    _a("Sales training", "Closing: from \"yes\" to the booking", 5, "Spot buying signals and make the booking steps easy.", """
## Buying signals
- Questions about the payment plan, possession, registration or loan.
- They want to bring the family again, or ask to "hold" a flat.

## Make it easy
- Sum up the deal in one message: flat, price, payment plan, offers and what is included.
- Explain the steps: booking amount, application form, KYC (PAN, Aadhaar, photos), then the allotment letter and the agreement.
- Fix a date and place for the booking, and keep the builder's team informed.

## After the booking
- Update the deal in the CRM.
- Thank the client, and once the booking is done, ask if a friend or relative is also looking.
"""),
    _a("Sales training", "WhatsApp manners with clients", 3, "Small habits that make you look professional.", """
- Message between 9 AM and 9 PM.
- Introduce yourself in the first message.
- Keep messages short. Send a brochure or floor plan with one line that says what it is.
- Use voice notes only if the client uses them first.
- Don't forward builder group messages or offers you haven't checked.
- Reply the same working day, even if only to say you'll check and get back.
"""),
    _a("Sales training", "Working with NRI buyers", 4, "Time zones, video visits, family and payments.", """
- Plan calls for their time zone and note it on the lead.
- Video site visits work well: show the approach road, the tower, the flat and the view.
- They often decide with family in India, so involve the family early.
- NRIs can generally buy homes and commercial property in India, but not agricultural land, plantations or farmhouses. Payments come through normal banking channels (NRE, NRO or FCNR accounts). Ask them to confirm details with their bank or CA.
- A power of attorney is common when they can't travel for registration.
"""),
    # ---- Property knowledge ---------------------------------------------------------------------------------------------
    _a("Property knowledge", "Carpet, built-up and super area", 4, "Explain flat sizes to a buyer in one minute.", """
## The three areas
- Carpet area: the usable floor inside the flat's walls. Under RERA it leaves out the outer walls, service shafts and exclusive balconies or terraces, but includes inside partition walls.
- Built-up area: carpet area plus the walls, and often the balconies.
- Super area (super built-up): built-up area plus a share of common areas such as lobbies, lifts, stairs and the clubhouse.

## Loading
The difference between super area and carpet area is called loading. In high-rises it is often 25 to 40 percent.
Example: 1,000 sq ft carpet with 35 percent loading is about 1,350 sq ft super area.

Tip: under RERA, builders must quote carpet area. Compare projects on price per sq ft of carpet area, never super area.
"""),
    _a("Property knowledge", "Ready to move or under construction?", 4, "The trade-offs to explain to every buyer.", """
## Ready to move
- The buyer sees exactly what they get and can move in or rent it out at once.
- No GST once the building has its Occupancy Certificate (OC).
- Usually costs more.

## Under construction
- Lower price and easier payment plans.
- GST applies (check the current rate; it is lower for affordable housing).
- Risk of delay: check the RERA completion date and the builder's record.

## Questions to ask
- Has the OC been received?
- What completion date is registered with RERA?
- How much of the tower is built?
"""),
    _a("Property knowledge", "Reading a floor plan", 4, "What to look for beyond the total area.", """
- Find the north arrow first. Many buyers care about facing; east and north entrances are popular for Vastu.
- Check each room's size in feet, not just the total. A 10 by 10 ft bedroom is tight for a double bed and wardrobe.
- Look for wasted space: long corridors and odd corners.
- Check where the kitchen and bathrooms are, and that rooms have windows on outside walls.
- Check balcony sizes, and whether another tower is close in front.
- Ask for the plan of the exact flat, not only the typical floor plan.
"""),
    _a("Property knowledge", "Choosing the floor and facing", 3, "Help buyers pick the right flat in a tower.", """
- Lower floors: quick to reach, good for elderly parents; less view, sometimes more noise and dust.
- Middle floors: a balance of view, access and price.
- Higher floors: better views, light and air, less noise; floor rise charges often apply, and they depend more on lifts and power backup.
- Park facing, corner and road facing flats often carry preferential location charges (PLC).
- West facing rooms get strong afternoon sun in north Indian summers.
"""),
    _a("Property knowledge", "Quick quality checks on a visit", 4, "A checklist for a ready flat or sample flat.", """
- Walls: cracks, damp patches, uneven plaster.
- Floors: tap the tiles; a hollow sound means they are badly fixed.
- Doors and windows: open and close every one.
- Bathrooms: water pressure, floor slope towards the drain, leak marks on the ceiling below.
- Electricals: enough points, the MCB board, power backup capacity.
- Common areas: lifts per tower, fire safety, parking allotment, water source and sewage plant.
"""),
    # ---- Real estate information ----------------------------------------------------------------------------------------
    _a("Real estate information", "RERA in five minutes", 5, "What the law says, and how buyers can check a project.", """
The Real Estate (Regulation and Development) Act, 2016 protects home buyers. Each state has its own RERA authority and website.

## What it requires
- Projects on more than 500 sq m of land, or with more than 8 flats, must be registered before they are advertised or sold.
- Every registered project has a RERA number. Put it in your ads and share it with buyers.
- The builder must keep 70 percent of buyers' money in a separate account for that project.
- The builder can't take more than 10 percent of the price as an advance before a written agreement for sale is registered.
- Agents must register with RERA too, and quote their number.

## How buyers use it
- Check the project's approvals, progress updates and promised completion date on the state RERA website.
- Complain to RERA if the builder delays or breaks the agreement.
"""),
    _a("Real estate information", "Documents to check before buying", 5, "For a new flat, a resale flat, and the buyer's own KYC.", """
## New flat (from the builder)
- RERA registration and the approved building plan
- Proof the builder owns the land or has the licence
- Allotment letter and the builder-buyer agreement
- Payment plan and receipts for every payment
- For a ready flat: the Occupancy Certificate (OC) and Completion Certificate

## Resale flat
- The chain of earlier sale deeds (title chain) and the seller's own sale deed
- OC, latest property tax and maintenance receipts
- Society NOC, where the society needs one
- If the seller has a loan: the bank's statement of dues; the bank releases the original papers when it is paid off

## Buyer's KYC
- PAN, Aadhaar, photos and address proof

Tip: for a resale flat or any large purchase, suggest a lawyer checks the title.
"""),
    _a("Real estate information", "Total cost: more than the price", 5, "Every charge to put on an all-inclusive cost sheet.", """
- Base price: rate per sq ft times the area
- Preferential location charges (PLC): floor, park facing, corner
- Car parking, covered or open
- Club membership, power backup and other one-time charges
- External and infrastructure development charges (EDC/IDC), where listed separately
- Interest-free maintenance security (IFMS) and advance maintenance
- GST on under-construction flats
- Stamp duty and registration fee, paid at registration. Rates differ by state, and many states charge less when a woman is the buyer.
- Loan processing, legal fees and brokerage, if any

Tip: always give the client an all-inclusive cost sheet, not only the base price.
"""),
    _a("Real estate information", "Home loan basics for your buyers", 5, "How much a bank lends, eligibility, and how EMIs work.", """
## How much the bank lends
RBI limits the loan to a share of the property value: up to 90 percent for loans up to ₹30 lakh, 80 percent for ₹30 to 75 lakh, and 75 percent above ₹75 lakh. The buyer pays the rest, plus stamp duty and registration, themselves.

## Eligibility
- Income, age, existing EMIs and credit score (750 or more helps).
- The property's approvals: banks lend only on approved projects.
- Rule of thumb: all EMIs together within about half of take-home pay.

## Good to know
- Floating rates move with the RBI repo rate; fixed rates are usually higher.
- For an under-construction flat the bank pays the builder in stages, and the buyer pays interest only (pre-EMI) until the full loan is paid out.
- A sanction letter early on makes the deal faster.
- Tax benefits on principal and interest exist; limits change, so ask the buyer to check with a CA.
"""),
    _a("Real estate information", "Taxes when buying and selling", 4, "TDS on purchase and capital gains, in plain words.", """
- TDS on purchase: when the price is ₹50 lakh or more, the buyer deducts 1 percent TDS from the payment to the seller and deposits it online. If the seller is an NRI the TDS is higher and worked out differently, so a CA should handle it.
- Capital gains: a property sold within 24 months is a short-term gain, taxed at the seller's slab rate; after 24 months it is long-term, with its own rate and some exemptions, for example reinvesting in another home.
- Circle rate: if the deal value is well below the government circle rate, tax can apply on the difference.

Tax rules change most years. Suggest a CA for exact figures.
"""),
    _a("Real estate information", "Buying a resale flat: the steps", 4, "From agreeing the price to handing over the keys.", """
1. Agree the price and what is included: furniture, fittings, parking.
2. Check the documents: title chain, OC, society NOC, loan status.
3. Sign an agreement to sell and pay the token amount.
4. The buyer arranges the loan; the seller's bank releases the original papers once its loan is paid.
5. Pay the balance (deducting TDS where it applies), pay stamp duty and register the sale deed at the sub-registrar's office.
6. Transfer the society membership, electricity, water and property tax records (mutation).
7. Hand over the keys, with maintenance dues cleared.
"""),
    _a("Real estate information", "Real estate words, explained", 6, "A glossary of the terms buyers ask about.", """
- BHK: bedroom, hall, kitchen. A 3 BHK has three bedrooms.
- BBA: builder-buyer agreement.
- OC: Occupancy Certificate, the local authority's permission to live in the building.
- CC: Completion Certificate.
- PLC: preferential location charges, for a better floor or view.
- EDC / IDC: external and infrastructure development charges.
- IFMS: interest-free maintenance security.
- Circle rate: the government's minimum value of a property for stamp duty.
- Mutation: changing the owner's name in the local records.
- Encumbrance: a loan or legal claim on a property.
- Possession letter: the builder's letter handing over the flat.
- Sale deed / conveyance deed: the registered document that transfers ownership.
- Freehold / leasehold: owned outright, or owned for a lease period.
- Floor rise: an extra charge per floor as you go up.
- Loading: how much bigger the super area is than the carpet area.
- Token amount: the first payment that holds a flat.
"""),
    # ---- Useful resources -----------------------------------------------------------------------------------------------
    _l("Haryana RERA", "https://haryanarera.gov.in", "Check a Haryana project's RERA registration, approvals and progress, and agents' registrations."),
    _l("UP RERA", "https://www.up-rera.in", "RERA for Uttar Pradesh projects, including Noida and Greater Noida."),
    _l("Haryana land records (Jamabandi)", "https://jamabandi.nic.in", "Land ownership records and registered deeds in Haryana."),
    _l("Income Tax e-filing (TDS on property)", "https://www.incometax.gov.in", "Where buyers pay TDS on a property purchase online."),
    _l("CIBIL credit score", "https://www.cibil.com", "Buyers can check their credit score before applying for a home loan."),
]


def ensure_starter(ws: Workspace, commit: bool = True) -> bool:
    """Adds the starter guides to a company once. Returns True when it added them. Never inside a training workspace.
    `commit=False` leaves the commit to the caller (the demo seed adds everything in one transaction)."""
    if ws.sandbox_of or (ws.settings or {}).get("learn", {}).get("starter") == VERSION:
        return False
    with bypass_scope():
        locked = db.session.query(Workspace).filter(Workspace.id == ws.id).with_for_update().one()
        if (locked.settings or {}).get("learn", {}).get("starter") == VERSION:
            return False
        from sqlalchemy import func

        last = db.session.query(func.max(LearnItem.position)).filter(LearnItem.workspace_id == ws.id, LearnItem.section == "library").scalar() or 0
        for n, it in enumerate(STARTER, start=1):
            db.session.add(LearnItem(workspace_id=ws.id, section="library", position=last + n, audience=[], created_by=None,
                                     **{k: it.get(k) for k in ("category", "title", "kind", "minutes", "description", "url", "body")}))
        settings = dict(locked.settings or {})
        settings["learn"] = {**settings.get("learn", {}), "starter": VERSION}
        locked.settings = settings
        if commit:
            db.session.commit()
        else:
            db.session.flush()
    return True
