# BeFood Backend

Django REST API for the BeFood meal subscription service. It serves the customer app
(Android and Flutter Web), the React web client, the admin panel and the deliveryman client.
Real customers, real wallet balances and daily deliveries depend on it.

Read before changing code:

- [Production safety rules](docs/engineering/PRODUCTION_SAFETY.md): mandatory for every change
- [Business rules](docs/engineering/BUSINESS_RULES.md): wallet, subscription, delivery and fee behaviour
- [Architecture](docs/engineering/ARCHITECTURE.md): apps, clients, jobs, deployment
- `.cursor/rules/*.mdc`: coding conventions. `rule-precedence.mdc` says which rule wins.
- `openspec/specs/`: behaviour specs per feature

## Hard rules

1. **A push or merge to `main` deploys to production immediately.** Work on a branch and open a
   pull request. Never push to `main`. Never merge without the owner's explicit approval.
2. **Always set `DJANGO_ENV=local`** before any `manage.py` command. Never run a command, test,
   shell or script against the production database.
3. **Never change a wallet balance directly.** Use `wallet/services/ledger.py` or
   `wallet/services/funding.py`, inside a transaction, with an idempotency key.
4. **Never break an installed app.** Old Android versions stay in use. New request fields are
   optional with a safe default; existing response fields are not removed, renamed or retyped.
5. **Never commit secrets, databases, customer data or `.env` files.** This repository is public.
   Report a security problem to the owner privately, not in an issue, commit or pull request.
6. **Never delete a customer, wallet, transaction, subscription or delivery row** to fix a problem.
   Correct money with a new compensating ledger entry.

## Commands

```bash
export DJANGO_ENV=local
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test <app> --parallel 4        # parallel runs need `pip install tblib`
python manage.py spectacular --file /tmp/schema.yml
```

Production runs PostgreSQL. Run anything that touches wallet, orders, referrals or row locking
on a local PostgreSQL too: SQLite ignores `varchar` limits and `select_for_update` restrictions.

The full suite has known failing tests. Compare with `main` before blaming your change, and do
not skip or delete a test to make the run pass.

## Conventions

- Business logic goes in `<app>/services/`; views and serializers stay thin.
- New public resources expose a UUID `public_id`, never the integer id.
- Separate serializers per client (admin web, customer, deliveryman).
- Business dates use `Asia/Dhaka`; the server and cron run in UTC.
- Money is `Decimal`, two places, in BDT. Never `float`.
- Code, comments, docs and commit messages are in English. Reply to the owner in Bangla.
- An API change is checked against the mobile app and the web client before merging.

## Workflow for a feature or bug fix

Analyse, plan, implement on a branch, add tests, open a pull request that states customer impact,
migration impact, client compatibility and rollback, then wait for approval. After an approved
merge, follow the deploy run and the checks in the production safety document.
