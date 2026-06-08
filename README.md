# Automated Cold Outreach Pipeline

A production-ready CLI automation tool for a cold outreach workflow:

1. Ocean.io finds similar company domains from a seed domain.
2. Prospeo finds decision-makers at those companies.
3. Prospeo enriches the decision-makers with verified work emails.
4. Brevo sends personalized outreach emails after a human confirmation checkpoint.

The whole pipeline runs as one command:

```bash
python main.py stripe.com
```

## Setup

```bash
git clone <your-repo-url>
cd outreach-pipeline
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and add your API keys:

```bash
OCEAN_API_KEY=your_ocean_api_key
PROSPEO_API_KEY=your_prospeo_api_key
BREVO_API_KEY=your_brevo_api_key
SENDER_EMAIL=outreach@yourdomain.com
SENDER_NAME=Sachin
MOCK_MODE=false
DRY_RUN_EMAILS=true
DEMO_MODE=false
TEST_RECEIVER_EMAIL=your_test_email@gmail.com
MAX_COMPANIES=5
MAX_CONTACTS_PER_COMPANY=2
MAX_EMAIL_LOOKUPS=10
PROSPEO_MAX_PAGES_PER_COMPANY=3
```

## Run

```bash
python main.py stripe.com
```

The CLI will:

- Validate the seed domain.
- Save Ocean.io results to `data/ocean_results.json`.
- Save Prospeo results to `data/prospeo_results.json`.
- Save verified email enrichment results to `data/eazyreach_results.json`.
- Print a clean summary table.
- Ask `Send emails now? yes/no:`.
- Save final send results to `data/final_results.json`.

## Email Enrichment

The updated assignment guidance says to use Prospeo instead of Eazyreach for emails.

Stage 2 uses Prospeo Search Person to find decision-makers and LinkedIn URLs.
Stage 3 uses Prospeo Enrich Person with `only_verified_email=true` to reveal verified work emails.

`DEMO_MODE=true` is still available for rehearsals. It prevents paid email enrichment and attaches `TEST_RECEIVER_EMAIL` to every contact with:

```json
{
  "email_status": "mock_verified"
}
```

This lets you test the full pipeline and Brevo send flow without spending enrichment credits.

For the real Prospeo email-enrichment flow:

```bash
DEMO_MODE=false
```

Then run the pipeline again. The Prospeo enrichment stage will keep only verified, deliverable, or valid work emails.

## Environment Variables

| Variable | Purpose |
| --- | --- |
| `OCEAN_API_KEY` | API key for Ocean.io lookalike company search. |
| `PROSPEO_API_KEY` | API key for Prospeo people search. |
| `BREVO_API_KEY` | API key for Brevo transactional email sending. |
| `SENDER_EMAIL` | Sender email used by Brevo. |
| `SENDER_NAME` | Sender name used in Brevo and email body. |
| `MOCK_MODE` | `true` uses fixture Ocean/Prospeo data so the demo costs zero credits. |
| `DRY_RUN_EMAILS` | `true` prevents Brevo from sending and logs what would have been sent. |
| `DEMO_MODE` | `true` skips Prospeo email enrichment and mocks verified emails. |
| `TEST_RECEIVER_EMAIL` | Email used for every contact in demo mode. |
| `MAX_COMPANIES` | Maximum similar company domains to keep from Ocean.io. |
| `MAX_CONTACTS_PER_COMPANY` | Maximum decision-makers to keep per company. |
| `MAX_EMAIL_LOOKUPS` | Maximum Prospeo email enrichment lookups when demo mode is off. |
| `PROSPEO_MAX_PAGES_PER_COMPANY` | Maximum Prospeo pages to scan per domain before returning partial results. |

## API Endpoint Constants

The code uses realistic placeholder endpoint constants that can be swapped easily if your account documentation uses a different route:

- `OCEAN_LOOKALIKE_ENDPOINT` in `stages/ocean.py`
- `PROSPEO_PEOPLE_SEARCH_ENDPOINT` in `stages/prospeo.py`
- `PROSPEO_ENRICH_PERSON_ENDPOINT` in `stages/eazyreach.py`
- `BREVO_SEND_EMAIL_ENDPOINT` in `stages/brevo.py`

Brevo's default endpoint is set to `https://api.brevo.com/v3/smtp/email`.

## Expected Output Example

```text
Cold Outreach Pipeline
Seed domain: stripe.com

[1/4] Ocean.io: Finding similar companies...
[2/4] Prospeo: Finding decision-makers...
[3/4] Prospeo: Enriching verified emails...

Pipeline Summary
Seed domain: stripe.com
Companies found: 5
Decision-makers found: 8
Verified/mock emails: 8

Ready Contacts
Name             Title              Company        Email
Jane Smith       VP Sales           example.com    your_test_email@gmail.com
Alex Lee         Head of Growth     sample.io      your_test_email@gmail.com

Send emails now? yes/no:
```

## Zero-Credit Mock Demo

Use this when rehearsing before an interview:

```bash
MOCK_MODE=true DEMO_MODE=true DRY_RUN_EMAILS=true MAX_COMPANIES=2 MAX_CONTACTS_PER_COMPANY=1 python main.py stripe.com
```

This does not call Ocean.io, Prospeo, or Brevo. It still exercises the complete orchestration, JSON writes, summary table, and send checkpoint.

## Debugging

API request and response metadata is written to:

```text
data/api_debug.log
```

Authentication headers are redacted. Response bodies are truncated to keep the log readable.

## Known Limitations

- Ocean.io and Prospeo endpoint paths can vary by plan or API version. Update the endpoint constants if your vendor docs show different URLs.
- The API parsers are intentionally flexible, but exact response fields may need small adjustments once real responses are observed.
- Demo mode intentionally sends all mock contacts to one test email. Keep `DEMO_MODE=true` until you are ready to spend Prospeo enrichment credits.
- The CLI asks for confirmation before Brevo sends, but it does not manage unsubscribe lists or compliance workflows. Add those before production outreach at scale.
