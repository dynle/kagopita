# Vercel and Supabase deployment

The `deploy/vercel-supabase` branch keeps React and FastAPI on the same origin.
Vercel runs `app:app` from the repository root and builds the frontend with npm.
The Mac launcher `python run_local.py` uses the same Supabase project and
retains the model selected on that device. OpenJev recognition runs on the Mac.
Hosted Jev recognition uses the shared daily limits. Use Vercel Hobby and Supabase Free. TypeSafe usage is
billed separately. [TypeSafe pricing](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost)

## Connect and migrate

1. Sign in with `npx vercel login` and link the root to the `kagopita` project
   under the intended Hobby account. Use a Supabase Free project in Tokyo when
   creating one, to match the configured Vercel region.
2. In Supabase, copy the transaction pooler URL from **Connect** and the project
   URL and secret key from the dashboard. Put them in the ignored root `.env` as
   `KAGOPITA_DATABASE_URL`, `KAGOPITA_SUPABASE_URL` and
   `KAGOPITA_SUPABASE_SECRET_KEY`. The pooler uses port 6543 and the driver
   requires TLS and disables prepared statements.
3. From the root, run `.venv/bin/python -m database.migrate_cloud`. This creates
   the database schema and a private `kagopita-products` bucket. It copies the
   local product rows, referenced JPEGs, and account rows. It preserves passwords
   as scrypt hashes and keeps existing IDs, JAN strings, prices, roles, and
   points. Existing cloud rows are kept on rerun. A conflicting JAN or login ID
   owned by a different record stops the migration. Run it again to confirm
   zero additional rows. Keep the source directory private.
4. Add the three cloud settings and `TYPESAFE_API_KEY` as sensitive Production
   environment variables in Vercel. The settings in `.env.example` include
   optional Jev configuration. Keep secrets out of Git, browser variables, and
   chat. An isolated Supabase project can be used for preview testing.

## Signup approval

Before deploying, apply [database/cloud.sql](../database/cloud.sql) to the
shared database. For an existing installation, run just the
`create table if not exists kagopita.pending_signups` statement as the
application schema owner. The server needs select, insert and delete on that
table. Update both servers that share the accounts database.

Set these server-side variables in Vercel Production and the ignored Mac
`.env`. Use a separate database and mail settings for previews.

- `KAGOPITA_PUBLIC_URL` is the canonical HTTPS production origin, without a path.
- `KAGOPITA_APPROVAL_EMAIL` receives all requests. Confirm access to this mailbox.
- `KAGOPITA_EMAIL_FROM` is a sender on a verified Resend domain. For a
  [test to the Resend account owner](https://resend.com/docs/knowledge-base/403-error-resend-dev-domain),
  use `onboarding@resend.dev`. A personal Gmail address can receive requests
  but cannot serve as the Resend sender.
- `RESEND_API_KEY` is a Resend sending key. Disable click tracking on the
  sending domain to avoid link rewriting. See [Resend tracking settings](https://resend.com/blog/introducing-custom-tracking-domain).

[Resend email API](https://resend.com/docs/api-reference/emails/send-email)

Restart the Mac server and redeploy Vercel. Restrict access to previous
deployments that can still write accounts. Review existing members before
opening access. Existing accounts retain their permissions.

Submit **登録する** in a private window. The applicant should see an approval
notice and be unable to sign in or use recognition. The email identifies
the applicant by their self-reported name and login ID. Verify the person
before selecting **登録を承認する** on the review page. Each link works once
and expires after 24 hours. Ignore unwanted requests. The applicant can
then sign in on either server. Missing mail settings or a rejected send
block registration. Expired requests are cleared on the next signup.

For legacy CSV installations only, set `KAGOPITA_INITIAL_MASTER_PASSWORD`
privately to bootstrap the first administrator, then rotate it from the
admin screen and remove the setting. Existing local master hashes take
precedence. Cloud administrator signup stays disabled.

## Verify and release

- Run the existing Python suite and frontend build and tests. To exercise the
  hosted path against real local Postgres with mocked Storage and Jev, set
  `KAGOPITA_TEST_POSTGRES` to a local server DSN with permission to create a
  disposable database. Run `.venv/bin/python -m pytest -q tests/test_cloud.py`.
- Push the deployment branch. From a clean checkout of that verified commit,
  run `npx vercel deploy --prod`. Record the production URL and commit in
  [progress](PROGRESS.md).
- On the production URL, verify new member approval and login, existing account login,
  camera preview with HTTPS, manual pricing, and the disabled OpenJev option.
  Confirm that members are denied catalog and photo management and admins can
  use them. Verify that a signed-in session and data survive redeployment.
  Confirm the test image and number of requests with the project owner before
  making a paid Jev test call. One recognition reserves one use, even if Jev
  returns an error. The outline stage may make additional Jev calls.
- After production verification, tag the verified commit `v0.1.0-vercel.1`
  and push the tag. Keep the deployment branch separate from `main`.

The Vercel deployment caps photo requests at 4 MiB including multipart overhead. Kagopita
enforces a daily total of 30 recognitions for the site and 10 per account,
resetting at midnight in Japan. Manual pricing is still available at the limit.
Supabase accounts use the administrator roles preserved by migration. Cloud CSV commits are transactional. Use an admin CSV
export before bulk changes when a separate snapshot is needed.
