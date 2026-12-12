import os
import sqlite3
from pathlib import Path

import click

from shopmanager import create_app, db
from shopmanager.backups import DEFAULT_RETENTION, create_sqlite_backup
from shopmanager.models import Product, StockMovement, User

app = create_app()


@app.cli.command("backup-db")
@click.option("--retention", default=DEFAULT_RETENTION, show_default=True, type=click.IntRange(min=1))
def backup_db(retention):
    """Create and verify a SQLite backup, pruning old application backups."""
    if db.engine.dialect.name != "sqlite":
        raise click.ClickException("Automated backup currently supports SQLite databases only.")
    backup_directory = os.environ.get(
        "BACKUP_DIR", str(Path(app.instance_path) / "backups")
    )
    try:
        backup_path = create_sqlite_backup(db.engine.url.database, backup_directory, retention)
    except (OSError, sqlite3.Error, ValueError) as error:
        raise click.ClickException(f"Backup failed: {error}") from error
    click.echo(f"Verified backup created: {backup_path}")


@app.cli.command("seed-demo")
def seed_demo():
    """Create a small set of demo products and opening stock for the first admin."""
    admin = User.query.filter_by(role="admin", active=True).first()
    if not admin:
        raise SystemExit("Create the first administrator in the browser before seeding demo products.")
    demo_products = [
        ("Demo Mineral Water", "Bottles", "DEMO-WATER", 35, 55, 24, "bottle"),
        ("Demo Tea Pack", "Tea", "DEMO-TEA", 210, 275, 12, "packet"),
        ("Demo Sugar", "Sugar", "DEMO-SUGAR", 145, 180, 15, "kg"),
        ("Demo Biscuits", "Biscuits", "DEMO-BISCUIT", 30, 45, 20, "packet"),
        ("Demo Milk", "Milk and Dairy", "DEMO-MILK", 110, 140, 10, "litre"),
        ("Demo Detergent", "Surf and Detergents", "DEMO-SURF", 180, 230, 8, "packet"),
        ("Demo Cold Drink", "Cold Drinks", "DEMO-DRINK", 70, 100, 18, "bottle"),
        ("Demo Rice", "Grocery", "DEMO-RICE", 280, 350, 10, "kg"),
    ]
    created = 0
    for name, category, code, buy, sell, stock, unit in demo_products:
        if Product.query.filter_by(code=code).first():
            continue
        product = Product(name=name, category=category, code=code, purchase_price=buy,
                          selling_price=sell, quantity=stock, min_stock=5, unit=unit,
                          supplier="Demo Supplier")
        db.session.add(product)
        db.session.flush()
        db.session.add(StockMovement(product_id=product.id, quantity=stock, kind="in",
                                     reason="Opening stock", reference="Demo data",
                                     created_by=admin.id))
        created += 1
    db.session.commit()
    print(f"Added {created} demo products.")
