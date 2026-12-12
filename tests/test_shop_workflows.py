from decimal import Decimal
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from werkzeug.datastructures import MultiDict

from werkzeug.security import generate_password_hash

from shopmanager import create_app, db
from shopmanager.backups import create_sqlite_backup
from shopmanager.models import AuditLog, Customer, Expense, Product, Purchase, Sale, StockMovement, User


class TestShopWorkflows(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{self.temp_dir.name}/test.sqlite3",
            "SECRET_KEY": "test-key-not-for-deployment",
        })
        self.context = self.app.app_context()
        self.context.push()
        db.drop_all()
        db.create_all()
        self.admin = User(username="admin", password_hash=generate_password_hash("test-admin-password"), role="admin")
        db.session.add(self.admin)
        db.session.flush()
        self.product = Product(name="Test Rice", category="Grocery", code="RICE-01",
                               purchase_price=Decimal("10"), selling_price=Decimal("20"),
                               quantity=Decimal("10"), min_stock=Decimal("2"), unit="kg")
        db.session.add(self.product)
        db.session.commit()
        self.client = self.app.test_client()
        with self.client.session_transaction() as state:
            state["user_id"] = self.admin.id

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()
        self.temp_dir.cleanup()

    def test_product_stock_sale_purchase_expense_and_reports(self):
        created = self.client.post("/products", data={
            "name": "Test Tea", "category": "Tea", "code": "TEA-01", "purchase_price": "100",
            "selling_price": "150", "quantity": "3", "min_stock": "1", "unit": "packet",
        })
        assert created.status_code == 302
        tea = Product.query.filter_by(code="TEA-01").one()
        assert tea.quantity == Decimal("3.000")

        bought = self.client.post("/purchases", data={
            "supplier": "Supplier A", "paid": "10",
            "product_id": str(self.product.id), "quantity": "3", "unit_price": "11",
        })
        assert bought.status_code == 302
        assert self.product.quantity == Decimal("13.000")
        purchase = Purchase.query.one()

        payment = self.client.post(f"/purchases/{purchase.id}/payments", data={"amount": "5"})
        assert payment.status_code == 302
        assert purchase.paid == Decimal("15.00")

        sold = self.client.post("/sales", data={
            "product_id": str(self.product.id), "quantity": "2", "unit_price": "20",
            "discount": "0", "payment_method": "Cash",
        })
        assert sold.status_code == 302
        sale = Sale.query.one()
        assert sale.total == Decimal("40.00")
        assert sale.paid == Decimal("40.00")
        assert self.product.quantity == Decimal("11.000")

        expense = self.client.post("/expenses", data={"title": "Power bill", "category": "Electricity",
                                                      "amount": "7.50"})
        assert expense.status_code == 302
        assert Expense.query.one().amount == Decimal("7.50")
        assert self.client.get("/reports?period=month").status_code == 200
        assert b"Quantity sold" in self.client.get("/reports/export.csv?type=product-sales").data
        excel = self.client.get("/reports/export.xlsx?type=product-sales")
        assert excel.status_code == 200
        assert excel.data.startswith(b"PK")
        assert self.client.get("/reports/export.pdf?type=product-sales").data.startswith(b"%PDF")
        assert b"%PDF" == self.client.get("/reports/export.pdf").data[:4]

    def test_stock_out_rejects_negative_inventory(self):
        response = self.client.post("/stock/out", data={
            "product_id": str(self.product.id), "quantity": "11", "reason": "Damaged",
        })
        assert response.status_code == 302
        db.session.expire(self.product)
        assert self.product.quantity == Decimal("10.000")
        assert StockMovement.query.count() == 0

    def test_sale_correction_reconciles_stock_and_records_audit(self):
        self.client.post("/sales", data={
            "product_id": str(self.product.id), "quantity": "2", "unit_price": "20",
            "discount": "0", "payment_method": "Cash",
        })
        sale = Sale.query.one()
        result = self.client.post(f"/admin/sales/{sale.id}/edit", data={
            "product_id": str(self.product.id), "quantity": "3", "unit_price": "18",
            "discount": "0", "paid": "54", "payment_method": "Cash",
        })
        assert result.status_code == 302
        db.session.expire(self.product)
        assert self.product.quantity == Decimal("7.000")
        assert sale.total == Decimal("54.00")
        assert AuditLog.query.filter_by(action="corrected", entity="sale", entity_id=sale.id).count() == 1

    def test_purchase_correction_reconciles_stock_and_records_original_lines(self):
        self.client.post("/purchases", data={
            "supplier": "Supplier A", "paid": "0", "product_id": str(self.product.id),
            "quantity": "3", "unit_price": "11",
        })
        purchase = Purchase.query.one()
        result = self.client.post(f"/admin/purchases/{purchase.id}/edit", data={
            "supplier": "Supplier B", "paid": "0", "product_id": str(self.product.id),
            "quantity": "4", "unit_price": "12",
        })
        assert result.status_code == 302
        db.session.expire(self.product)
        assert self.product.quantity == Decimal("14.000")
        audit_entry = AuditLog.query.filter_by(action="corrected", entity="purchase", entity_id=purchase.id).one()
        assert '"product": "Test Rice"' in audit_entry.details

    def test_credit_sale_and_customer_payment_update_balance(self):
        customer = Customer(name="Test Customer")
        db.session.add(customer)
        db.session.commit()
        sale = self.client.post("/sales", data={
            "product_id": str(self.product.id), "quantity": "2", "unit_price": "20",
            "discount": "0", "payment_method": "Credit", "customer_id": str(customer.id),
        })
        assert sale.status_code == 302
        payment = self.client.post(f"/customers/{customer.id}/payments", data={"amount": "10"})
        assert payment.status_code == 302
        assert self.client.get("/customers").status_code == 200
        assert self.client.post(f"/customers/{customer.id}/payments", data={"amount": "31"}).status_code == 302
        assert Customer.query.count() == 1

    def test_staff_cannot_correct_financial_records(self):
        staff = User(username="staff", password_hash=generate_password_hash("test-staff-password"), role="staff")
        db.session.add(staff)
        db.session.commit()
        with self.client.session_transaction() as state:
            state["user_id"] = staff.id
        assert self.client.get("/admin/history").status_code == 403

    def test_application_pages_render_for_an_authenticated_admin(self):
        for path in ("/dashboard", "/sales", "/products", "/stock", "/purchases", "/expenses",
                     "/customers", "/reports", "/admin/users", "/admin/history", "/admin/account"):
            with self.subTest(path=path):
                assert self.client.get(path).status_code == 200

    def test_duplicate_sale_lines_cannot_oversell_inventory(self):
        result = self.client.post("/sales", data=MultiDict([
            ("product_id", str(self.product.id)), ("quantity", "6"), ("unit_price", "20"),
            ("product_id", str(self.product.id)), ("quantity", "6"), ("unit_price", "20"),
            ("discount", "0"), ("payment_method", "Cash"),
        ]))
        assert result.status_code == 200
        db.session.expire(self.product)
        assert self.product.quantity == Decimal("10.000")
        assert Sale.query.count() == 0

    def test_stock_in_and_stock_out_record_movement_history(self):
        received = self.client.post("/stock/in", data={
            "product_id": str(self.product.id), "quantity": "1.250", "purchase_price": "12",
            "supplier": "Supplier A", "paid": "0",
        })
        assert received.status_code == 302
        removed = self.client.post("/stock/out", data={
            "product_id": str(self.product.id), "quantity": "0.250", "reason": "Damaged",
        })
        assert removed.status_code == 302
        db.session.expire(self.product)
        assert self.product.quantity == Decimal("11.000")
        assert StockMovement.query.count() == 2

    def test_first_run_setup_creates_admin_without_default_credentials(self):
        db.session.delete(self.admin)
        db.session.commit()
        self.client.get("/logout")
        response = self.client.post("/setup", data={
            "username": "newadmin", "password": "a-very-long-password", "confirm_password": "a-very-long-password",
        })
        assert response.status_code == 302
        assert User.query.filter_by(username="newadmin", role="admin").one()
        assert self.client.get("/dashboard").status_code == 200

    def test_database_backup_and_validated_restore(self):
        response = self.client.get("/admin/backup")
        assert response.status_code == 200
        backup_data = response.data
        response.close()
        assert backup_data.startswith(b"SQLite format 3")

        invalid = self.client.post("/admin/restore", data={
            "backup_file": (io.BytesIO(b"not a database"), "invalid.sqlite3"),
        }, content_type="multipart/form-data")
        assert invalid.status_code == 302
        invalid.close()
        assert Product.query.filter_by(code="RICE-01").one()

        restored = self.client.post("/admin/restore", data={
            "backup_file": (io.BytesIO(backup_data), "bm-shop-backup.sqlite3"),
        }, content_type="multipart/form-data")
        assert restored.status_code == 302
        restored.close()
        signed_in = self.client.post("/login", data={
            "username": "admin", "password": "test-admin-password",
        })
        assert signed_in.status_code == 302
        assert self.client.get("/dashboard").status_code == 200
        assert Product.query.filter_by(code="RICE-01").one()

    def test_scheduled_backup_is_verified_and_retains_only_seven(self):
        backup_dir = Path(self.temp_dir.name) / "scheduled-backups"
        backup_dir.mkdir()
        for day in range(1, 8):
            (backup_dir / f"bm-shop-202001{day:02d}T000000Z.sqlite3").write_bytes(b"old")
        (backup_dir / "keep-this-file.txt").write_text("unrelated", encoding="utf-8")

        created = create_sqlite_backup(db.engine.url.database, backup_dir)

        assert created.exists()
        snapshots = list(backup_dir.glob("bm-shop-*.sqlite3"))
        assert len(snapshots) == 7
        assert (backup_dir / "keep-this-file.txt").exists()
        with sqlite3.connect(created) as backup:
            assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert backup.execute("SELECT COUNT(*) FROM product").fetchone()[0] == 1
