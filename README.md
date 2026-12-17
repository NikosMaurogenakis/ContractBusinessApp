# FastSign

FastSign is a web-based electronic signature platform that allows professionals and businesses to prepare, share, sign and manage PDF agreements through a single web application. It is an independent full-stack software project focused on document workflows, usability and secure access.

## Features

- Account registration, email verification, login and password recovery.
- PDF uploads, document previews and configurable signature and form fields.
- Electronic signing workflows for one or multiple recipients through shareable links.
- Document dashboard, search, activity history, reminders, expiration and cancellation.
- Reusable document templates and downloadable signed PDFs with a cryptographic seal.
- Subscription billing and document-related payments through Stripe and Stripe Connect.
- Session management, rate limiting, administrator access protection and background jobs.
- Real-time document updates using Redis and Server-Sent Events (SSE).

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | HTML, CSS, JavaScript, Tailwind CSS |
| Backend | Python 3.11, FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL |
| Cache and messaging | Redis |
| PDF processing | PyMuPDF, Pillow, pyHanko |
| Payments | Stripe, Stripe Connect |
| Infrastructure | Docker Compose, Nginx |
| Testing | pytest |

## Getting started

### Prerequisites

- Docker with Docker Compose v2.
- A local copy of this repository.
- OpenSSL if generating a local PDF signing certificate.

The commands below use Bash (Linux, macOS, WSL or Git Bash).

### 1. Configure the environment

From the repository root:

```bash
cp .env.example .env
touch backend/.env.seal
```

Set your own database password and JWT secret in `.env`. To generate a random secret:

```bash
openssl rand -hex 32
```

Copy the generated value into `SECRET_KEY`. The current Compose configuration expects both `.env` and `backend/.env.seal`; the latter can remain empty when the settings are provided in the root `.env`.

### 2. Configure a local PDF signing certificate

The application requires a PKCS#12 certificate to finalize signed PDFs. Generate a self-signed certificate for local testing only, or provide your own test certificate at the path specified by `FASTSIGN_CERT_HOST_PATH`.

```bash
tmp_dir=$(mktemp -d)
openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
  -subj "/CN=FastSign Local Demo" \
  -keyout "$tmp_dir/key.pem" -out "$tmp_dir/cert.pem"
openssl pkcs12 -export -out backend/app/fastsign.p12 \
  -inkey "$tmp_dir/key.pem" -in "$tmp_dir/cert.pem"
rm -rf "$tmp_dir"
```

Enter a test passphrase when prompted and set `PDF_SEAL_PASSPHRASE` to that value in your local `.env`. The container reads the certificate at `/run/secrets/fastsign.p12`. A self-signed demo certificate is not a trusted production signing certificate.

### 3. Start the application

```bash
docker compose up -d --build
docker compose ps
```

Open **http://localhost:8080**. Nginx serves the frontend and proxies the application APIs to FastAPI on the internal Docker network.

To view backend logs or stop the services:

```bash
docker compose logs -f backend
docker compose down
```

### 4. Try the application

Register a test account, follow the verification link printed in the backend logs, and log in. Upload a sample PDF, configure its signing fields, and test the recipient signing flow with a disposable test document.

Account verification links are printed to the backend console. The registration page also uses a Google reCAPTCHA v3 site key; for local browser registration, configure a development site key for localhost in `frontend/public/register.html` and `frontend/public/js/pages/register.js`, with its corresponding secret in `.env`. Alternatively, when `RECAPTCHA_SECRET_KEY` is empty in local development, registration can be tested directly through the `POST /api/auth/register` API; its JSON body requires `full_name`, `email`, `password` and a nonempty `recaptcha_token`.

Optional integrations such as Stripe, Telegram, administrator authentication and real email delivery require their own configuration. Leave unused integration credentials empty. Use Stripe test-mode keys for development.

## Project structure

```text
backend/
  app/
    core/          Configuration and security
    db/            Database models and connection
    routers/       API endpoints
    schemas/       Request and response validation
    services/      Document, email and other application services
    main.py        FastAPI application
    worker.py      Background worker
  migrations/      Database migration scripts
  tests/           Automated tests
frontend/
  public/          HTML pages and frontend assets
  nginx.conf       Reverse proxy configuration
  Dockerfile       Frontend build
docker-compose.yml
.env.example
```

## Testing

The repository includes pytest tests for PDF filename and page validation, support request validation and development email previews. To run them in the backend container:

```bash
docker compose exec backend pip install pytest
docker compose exec backend python -m pytest tests -q
```

Suggested manual test scenarios include registration and login, invalid PDF uploads, document preparation, recipient signing, cancellation and reminders, as well as attempts to access a document without authorization.

## Security and development notes

- The provided environment template contains placeholders only.
- Keep the real `.env`, `backend/.env.seal`, private keys, certificates, and user-uploaded documents out of version control.
- The example configuration is intended for local development. Production deployment requires HTTPS, private credentials, a properly configured certificate and external services.
