# NITC MarketSpace Full Stack

A compact FastAPI + PostgreSQL marketplace with one backend file and one frontend file.

## Features

- Argon2 password hashing
- JWT session in secure, HTTP-only cookie
- Shared server-side accounts, products and orders
- Precise category and subcategory filters
- Product image upload, backend MIME and size validation
- Buyer purchases and seller sales dashboards
- Direct call buttons after ordering
- UPI or cash settlement directly with the seller
- Seller/admin payment confirmation
- Admin metrics and all-order management
- 2% potential platform-fee accounting for the monetization model

## Local run

```bash
python -m venv .venv
source .venv/bin/activate # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload
```

Open http://127.0.0.1:8000. The default local admin is `admin@nitcmarketplace.com` / `ChangeMeNow123!`. Change it before deployment.

## Free deployment, low effort

1. Create a free PostgreSQL project on Neon and copy its connection string.
2. Push this folder to a GitHub repository.
3. In Render, create a Blueprint from the repository. Render reads `render.yaml`.
4. Add these environment variables when requested:
   - `DATABASE_URL`: Neon connection string
   - `ADMIN_EMAIL`: your private admin email
   - `ADMIN_PASSWORD`: a long unique password
5. Deploy. Render generates `SECRET_KEY`, sets HTTPS cookies, installs packages and starts FastAPI.
6. Visit `/api/health` to confirm `{"ok": true}` and `/docs` for the API console.

Do not use SQLite on a free ephemeral host. It is included only for easy local development.

## Payment model implemented

This build intentionally does not hold customer funds. The buyer chooses UPI or cash, places the order and receives a call button. The seller sees the buyer's phone, calls immediately, accepts payment directly, then marks payment Paid and the order Completed.

To collect money automatically later, integrate a licensed payment provider and create orders and signature verification on the backend. Never trust payment success reported only by browser JavaScript.

## Monetization model

Recommended launch sequence:

1. Free basic listings to build liquidity.
2. Featured listing: ₹10 to ₹25 for 24 hours.
3. Seller Pro: ₹99 per month for featured credits, analytics and priority placement.
4. Success fee: 2% only on seller-confirmed completed orders. The database already calculates `platform_fee` and admin potential-fee totals.
5. Sponsored placements from nearby cafés, stationery stores, laundry and transport providers.

Start with featured listings and sponsorships. Do not enforce transaction fees until there is sufficient repeat usage. Prices and demand assumptions must be tested with students before launch.

## Production checklist

- Set a strong admin password and secret
- Restrict registration to approved NITC email domains if required
- Add email/OTP verification and password reset
- Add rate limiting and abuse monitoring
- Move images to object storage when volume grows
- Add privacy policy, terms, prohibited-items policy and grievance contact
- Use a payment provider only after business and compliance review

## Listing approval and inventory workflow

- Registration requires choosing a Buyer or Seller account.
- Only Seller and Admin accounts can access or call the listing API.
- New seller listings begin as pending and remain private until an admin approves them.
- Sellers provide available quantity from 1 to 999.
- Buyers select quantity in the product-detail modal.
- Stock is decremented when an order is created and restored once if that order is cancelled.
- Quantity zero remains visible as Sold Out and further orders are rejected.
- Recommended image: 1200 x 900 pixels, 4:3 ratio, centered product, plain background, JPG/PNG/WebP under 1.5 MB.

## Free email OTP registration

Registration is two-step: profile submission sends a six-digit email OTP, and the account is created only after the OTP is verified. Codes expire after 5 minutes, allow at most 5 incorrect attempts, and cannot be resent more than once per minute.

For a small beta, use Gmail SMTP with a Google App Password. Enable 2-Step Verification on the sender Google account, create an App Password, and configure these Render environment variables: `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM`. Never commit an App Password to GitHub.
