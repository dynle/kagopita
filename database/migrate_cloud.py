"""Import private local data into Supabase. Run with python -m database.migrate_cloud."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
from psycopg import Error as DatabaseError

from database.accounts import Accounts
from database.catalog import Catalog
from database.cloud import CloudStore


def migrate(store: CloudStore, source: Path) -> dict[str, int]:
    if not all((source / path).is_file() for path in ("products.csv", "users.csv")):
        raise ValueError("The source directory must contain products.csv and users.csv.")
    catalog = Catalog(source)
    products = catalog.list()
    accounts = Accounts(source)._read()
    if any(row["ROLE"] not in {"admin", "member"} or not row["PASSWORD"].startswith("scrypt$")
           for row in accounts):
        raise ValueError("The source contains an unsupported role or password hash.")
    photos = {product.image_name: catalog.read_photo(product.image_name)
              for product in products if product.image_name}

    store.photos.ensure_private_bucket()
    result = {"products_added": 0, "photos_added": 0, "accounts_added": 0}
    with store.catalog_write() as conn:
        for product in products:
            if conn.execute("select 1 from kagopita.products where id = %s", (product.id,)).fetchone():
                continue
            store.catalog.check_jan(conn, product.jan_code)
            if product.image_name:
                store.photos.write(product.image_name, photos[product.image_name], retry=True)
                result["photos_added"] += 1
            store.catalog.insert(conn, product)
            result["products_added"] += 1
        for row in accounts:
            if store.accounts.insert(conn, row):
                result["accounts_added"] += 1
            elif not conn.execute("select 1 from kagopita.accounts where user_id = %s",
                                  (row["USER_ID"],)).fetchone():
                raise ValueError("A source login ID belongs to another cloud account.")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Directory with private CSV files and images")
    args = parser.parse_args()
    load_dotenv()
    source = args.data_dir or Path(os.getenv("KAGOPITA_DATA_DIR", "database/data"))
    required = ("KAGOPITA_DATABASE_URL", "KAGOPITA_SUPABASE_URL", "KAGOPITA_SUPABASE_SECRET_KEY")
    if not all(os.getenv(key) for key in required):
        parser.exit(1, "Set the three cloud connection variables in the ignored .env file.\n")
    try:
        store = CloudStore.from_env()
        with store.photos.client, store.pool:
            with store.pool.connection() as conn:
                conn.execute(Path(__file__).with_name("cloud.sql").read_text(encoding="utf-8"))
            result = migrate(store, source)
    except DatabaseError:
        parser.exit(1, "Cloud migration could not access or update Postgres. Check the connection and schema.\n")
    except (OSError, ValueError):
        parser.exit(1, "Cloud migration failed. Check source CSVs and photos, cloud uniqueness, and bucket access.\n")
    print(" ".join(f"{key}={value}" for key, value in result.items()))


if __name__ == "__main__":
    main()
