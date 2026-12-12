from datetime import datetime, timezone

from sqlalchemy import CheckConstraint

from . import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default="staff")
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Product(db.Model):
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_product_quantity_nonnegative"),
        CheckConstraint("min_stock >= 0", name="ck_product_min_stock_nonnegative"),
        CheckConstraint("purchase_price >= 0", name="ck_product_purchase_price_nonnegative"),
        CheckConstraint("selling_price >= 0", name="ck_product_selling_price_nonnegative"),
    )
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False, index=True)
    category = db.Column(db.String(100), nullable=False, default="Other Products")
    code = db.Column(db.String(80), unique=True)
    purchase_price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    selling_price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    quantity = db.Column(db.Numeric(12, 3), nullable=False, default=0)
    min_stock = db.Column(db.Numeric(12, 3), nullable=False, default=0)
    unit = db.Column(db.String(30), nullable=False, default="piece")
    supplier = db.Column(db.String(160))
    expiry_date = db.Column(db.Date)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Purchase(db.Model):
    __table_args__ = (
        CheckConstraint("total >= 0", name="ck_purchase_total_nonnegative"),
        CheckConstraint("paid >= 0 AND paid <= total", name="ck_purchase_paid_in_range"),
    )
    id = db.Column(db.Integer, primary_key=True)
    supplier = db.Column(db.String(160), nullable=False, default="")
    purchased_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    total = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    paid = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    note = db.Column(db.String(300))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    lines = db.relationship("PurchaseLine", cascade="all, delete-orphan")


class PurchaseLine(db.Model):
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_purchase_line_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_purchase_line_price_nonnegative"),
    )
    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchase.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    quantity = db.Column(db.Numeric(12, 3), nullable=False)
    unit_price = db.Column(db.Numeric(12, 2), nullable=False)
    product = db.relationship("Product")


class SupplierPayment(db.Model):
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_supplier_payment_amount_positive"),
    )
    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchase.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    paid_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    note = db.Column(db.String(300))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


class Sale(db.Model):
    __table_args__ = (
        CheckConstraint("subtotal >= 0 AND discount >= 0 AND discount <= subtotal",
                        name="ck_sale_discount_in_range"),
        CheckConstraint("total >= 0 AND paid >= 0 AND paid <= total",
                        name="ck_sale_payment_in_range"),
    )
    id = db.Column(db.Integer, primary_key=True)
    sold_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    subtotal = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    discount = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    payment_method = db.Column(db.String(20), nullable=False, default="Cash")
    paid = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    voided = db.Column(db.Boolean, nullable=False, default=False)
    lines = db.relationship("SaleLine", cascade="all, delete-orphan")


class SaleLine(db.Model):
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_sale_line_quantity_positive"),
        CheckConstraint("unit_price >= 0 AND cost_price >= 0", name="ck_sale_line_price_nonnegative"),
    )
    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer, db.ForeignKey("sale.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    quantity = db.Column(db.Numeric(12, 3), nullable=False)
    unit_price = db.Column(db.Numeric(12, 2), nullable=False)
    cost_price = db.Column(db.Numeric(12, 2), nullable=False)
    product = db.relationship("Product")


class StockMovement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    quantity = db.Column(db.Numeric(12, 3), nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.String(40), nullable=False)
    reference = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    product = db.relationship("Product")
    user = db.relationship("User")


class Expense(db.Model):
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_expense_amount_positive"),
    )
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="Other")
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    spent_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    note = db.Column(db.String(300))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    phone = db.Column(db.String(40))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class CustomerPayment(db.Model):
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_customer_payment_amount_positive"),
    )
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    paid_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    note = db.Column(db.String(300))
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    action = db.Column(db.String(80), nullable=False)
    entity = db.Column(db.String(80), nullable=False)
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    user = db.relationship("User")
