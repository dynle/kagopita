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

## Verify and release

- Run the existing Python suite and frontend build and tests. To exercise the
  hosted path against real local Postgres with mocked Storage and Jev, set
  `KAGOPITA_TEST_POSTGRES` to a local server DSN with permission to create a
  disposable database. Run `.venv/bin/python -m pytest -q tests/test_cloud.py`.
- Push the deployment branch. From a clean checkout of that verified commit,
  run `npx vercel deploy --prod`. Record the production URL and commit in
  [progress](PROGRESS.md).
- On the production URL, verify new member signup, existing account login,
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
