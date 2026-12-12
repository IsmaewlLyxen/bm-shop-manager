from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import (
    Blueprint, Response, abort, flash, redirect, render_template, request, session,
    url_for,
)
from sqlalchemy import func, or_, text
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from .models import (
    AuditLog, Customer, CustomerPayment, Expense, Product, Purchase, PurchaseLine,
    Sale, SaleLine, StockMovement, SupplierPayment, User,
)

bp = Blueprint("main", __name__)
ZERO = Decimal("0")
UNIT_CHOICES = ["piece", "bottle", "packet", "kg", "gram", "litre", "carton", "dozen"]
CATEGORIES = [
    "Bottles", "Cold Drinks", "Sugar", "Tea", "Surf and Detergents", "Ice Cream",
    "Biscuits", "Snacks", "Milk and Dairy", "Food Items", "Grocery",
    "General Store Items", "Other Products",
]
PAYMENT_METHODS = ["Cash", "JazzCash", "Easypaisa", "Credit"]
OUT_REASONS = ["Damaged", "Expired", "Personal Use", "Other"]
REPORT_TYPES = {"sales", "products", "stock", "expenses", "purchases", "credits", "product-sales"}


class SafeCSVWriter:
    def __init__(self, stream):
        self.writer = csv.writer(stream)

    def writerow(self, row):
        safe_row = [
            f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
            for value in row
        ]
        self.writer.writerow(safe_row)


def requested_report_type():
    report_type = request.args.get("type", "sales")
    if report_type not in REPORT_TYPES:
        abort(400, "Unknown report type.")
    return report_type


def current_user():
    user_id = session.get("user_id")
    return db.session.get(User, user_id) if user_id else None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user or not user.active:
            session.clear()
            return redirect(url_for("main.login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user().role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def money(raw, label="Amount", allow_zero=True):
    try:
        value = Decimal(raw or "0").quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} must be a valid number.")
    if not value.is_finite() or value < 0 or (not allow_zero and value == 0):
        raise ValueError(f"{label} must be {'greater than zero' if not allow_zero else 'zero or more'}.")
    return value


def quantity(raw, label="Quantity"):
    try:
        value = Decimal(raw or "0").quantize(Decimal("0.001"))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} must be a valid number.")
    if not value.is_finite() or value <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    return value


def stock_level(raw, label="Stock level"):
    try:
        value = Decimal(raw or "0").quantize(Decimal("0.001"))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} must be a valid number.")
    if not value.is_finite() or value < 0:
        raise ValueError(f"{label} must be zero or more.")
    return value


def audit(action, entity, entity_id=None, details=""):
    db.session.add(AuditLog(
        user_id=current_user().id if current_user() else None,
        action=action, entity=entity, entity_id=entity_id, details=details,
    ))


def begin_inventory_transaction():
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))


def parse_datetime(value):
    if not value:
        return datetime.now().replace(second=0, microsecond=0)
    return datetime.fromisoformat(value)


@bp.app_context_processor
def template_context():
    return {
        "current_user": current_user(),
        "categories": CATEGORIES,
        "units": UNIT_CHOICES,
        "payment_methods": PAYMENT_METHODS,
        "today": date.today().isoformat(),
    }


@bp.route("/")
def home():
    if not User.query.first():
        return redirect(url_for("main.setup"))
    if not current_user():
        return redirect(url_for("main.login"))
    return redirect(url_for("main.dashboard"))


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if User.query.first():
        return redirect(url_for("main.login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if len(username) < 3 or len(username) > 80:
            flash("Username must be between 3 and 80 characters.", "error")
        elif len(password) < 12:
            flash("Use a password with at least 12 characters.", "error")
        elif password != confirm:
            flash("The passwords do not match.", "error")
        else:
            admin = User(username=username, password_hash=generate_password_hash(password), role="admin")
            db.session.add(admin)
            audit("created", "initial admin", details=f"Initial administrator {username}")
            db.session.commit()
            session.clear()
            session["user_id"] = admin.id
            session.permanent = True
            flash("Administrator created. Welcome to BM Shop Manager.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("setup.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if not User.query.first():
        return redirect(url_for("main.setup"))
    if current_user():
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = User.query.filter_by(username=username, active=True).first()
        if user and check_password_hash(user.password_hash, request.form.get("password", "")):
            session.clear()
            session["user_id"] = user.id
            session.permanent = True
            return redirect(url_for("main.dashboard"))
        flash("Username or password is incorrect.", "error")
    return render_template("login.html")


@bp.post("/logout")
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("main.login"))


@bp.route("/dashboard")
@login_required
def dashboard():
    start = datetime.combine(date.today(), time.min)
    tomorrow = start + timedelta(days=1)
    sales = Sale.query.filter(Sale.sold_at >= start, Sale.sold_at < tomorrow, Sale.voided.is_(False)).all()
    purchases = Purchase.query.filter(Purchase.purchased_at >= start, Purchase.purchased_at < tomorrow).all()
    customer_cash_today = db.session.query(func.coalesce(func.sum(CustomerPayment.amount), 0)).filter(
        CustomerPayment.paid_at >= start, CustomerPayment.paid_at < tomorrow
    ).scalar()
    expenses_today = db.session.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
        Expense.spent_at >= start, Expense.spent_at < tomorrow
    ).scalar()
    sold_profit = sum((line.unit_price - line.cost_price) * line.quantity
                      for sale in sales for line in sale.lines) - sum((sale.discount for sale in sales), ZERO)
    total_stock_value = db.session.query(func.coalesce(func.sum(Product.quantity * Product.purchase_price), 0)).filter(
        Product.active.is_(True)
    ).scalar()
    items = Product.query.filter(Product.active.is_(True)).all()
    month_start = datetime.combine(date.today().replace(day=1), time.min)
    expiry_limit = date.today() + timedelta(days=30)
    monthly = db.session.query(
        func.strftime("%Y-%m-%d", Sale.sold_at), func.sum(Sale.total)
    ).filter(Sale.sold_at >= month_start, Sale.voided.is_(False)).group_by(
        func.strftime("%Y-%m-%d", Sale.sold_at)
    ).order_by(func.strftime("%Y-%m-%d", Sale.sold_at)).all()
    return render_template(
        "dashboard.html", sales=sales, purchases=purchases,
        sales_total=sum((s.total for s in sales), ZERO),
        purchases_total=sum((p.total for p in purchases), ZERO),
        cash_received=sum((s.paid for s in sales), ZERO) + Decimal(str(customer_cash_today or 0)),
        profit=sold_profit - Decimal(str(expenses_today or 0)),
        expenses_total=expenses_today or ZERO, products=items,
        low_stock=[p for p in items if p.quantity <= p.min_stock],
        out_of_stock=[p for p in items if p.quantity <= 0],
        expiring=[p for p in items if p.expiry_date and date.today() <= p.expiry_date <= expiry_limit],
        stock_value=total_stock_value or ZERO, monthly=monthly,
    )


@bp.route("/products", methods=["GET", "POST"])
@login_required
def products():
    if request.method == "POST":
        try:
            name = request.form.get("name", "").strip()
            if not name or len(name) > 160:
                raise ValueError("Enter a product name up to 160 characters.")
            product = Product(
                name=name, category=request.form.get("category", "Other Products"),
                code=request.form.get("code", "").strip() or None,
                purchase_price=money(request.form.get("purchase_price"), "Purchase price"),
                selling_price=money(request.form.get("selling_price"), "Selling price"),
                quantity=stock_level(request.form.get("quantity"), "Opening quantity"),
                min_stock=stock_level(request.form.get("min_stock"), "Minimum stock"),
                unit=request.form.get("unit", "piece"),
                supplier=request.form.get("supplier", "").strip() or None,
                expiry_date=date.fromisoformat(request.form["expiry_date"]) if request.form.get("expiry_date") else None,
            )
            if product.unit not in UNIT_CHOICES or product.category not in CATEGORIES:
                raise ValueError("Choose a valid category and unit.")
            db.session.add(product)
            db.session.flush()
            if product.quantity:
                db.session.add(StockMovement(
                    product_id=product.id, quantity=product.quantity, kind="in",
                    reason="Opening stock", reference="Opening balance", created_by=current_user().id,
                ))
            audit("created", "product", product.id, f"Created {product.name}; opening quantity {product.quantity}")
            db.session.commit()
            flash("Product added.", "success")
            return redirect(url_for("main.products"))
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            flash("Product could not be saved. Check required fields and ensure the code is unique. " + str(exc), "error")
    q = request.args.get("q", "").strip()
    query = Product.query.filter_by(active=True)
    if q:
        query = query.filter(or_(Product.name.ilike(f"%{q}%"), Product.code.ilike(f"%{q}%"),
                                 Product.category.ilike(f"%{q}%")))
    return render_template("products.html", products=query.order_by(Product.name).all(), search=q)


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@login_required
def edit_product(product_id):
    product = db.get_or_404(Product, product_id)
    if request.method == "POST":
        try:
            before = f"{product.name}|{product.purchase_price}|{product.selling_price}|{product.quantity}"
            product.name = request.form.get("name", "").strip()
            product.category = request.form.get("category", "Other Products")
            product.code = request.form.get("code", "").strip() or None
            product.purchase_price = money(request.form.get("purchase_price"), "Purchase price")
            product.selling_price = money(request.form.get("selling_price"), "Selling price")
            new_qty = stock_level(request.form.get("quantity"), "Quantity")
            product.min_stock = stock_level(request.form.get("min_stock"), "Minimum stock")
            product.unit = request.form.get("unit", "piece")
            product.supplier = request.form.get("supplier", "").strip() or None
            product.expiry_date = date.fromisoformat(request.form["expiry_date"]) if request.form.get("expiry_date") else None
            if not product.name or product.category not in CATEGORIES or product.unit not in UNIT_CHOICES:
                raise ValueError("Product name, category and unit are required.")
            delta = new_qty - product.quantity
            if delta:
                product.quantity = new_qty
                db.session.add(StockMovement(
                    product_id=product.id, quantity=delta, kind="adjustment",
                    reason="Admin correction", created_by=current_user().id,
                ))
            audit("updated", "product", product.id, f"Before: {before}; after: {product.name}|{product.purchase_price}|{product.selling_price}|{product.quantity}")
            db.session.commit()
            flash("Product updated and stock correction recorded.", "success")
            return redirect(url_for("main.products"))
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            flash("Product could not be updated. Check that the product code is unique. " + str(exc), "error")
    return render_template("product_edit.html", product=product)


@bp.post("/products/<int:product_id>/archive")
@admin_required
def archive_product(product_id):
    product = db.get_or_404(Product, product_id)
    product.active = False
    audit("archived", "product", product.id, product.name)
    db.session.commit()
    flash("Product archived; transaction history was preserved.", "success")
    return redirect(url_for("main.products"))


@bp.route("/stock", methods=["GET"])
@login_required
def stock():
    return render_template("stock.html", products=Product.query.filter_by(active=True).order_by(Product.name).all(),
                           movements=StockMovement.query.order_by(StockMovement.created_at.desc()).limit(100).all(),
                           reasons=OUT_REASONS)


@bp.post("/stock/in")
@login_required
def stock_in():
    try:
        begin_inventory_transaction()
        product = db.get_or_404(Product, int(request.form.get("product_id", "0")))
        qty = quantity(request.form.get("quantity"))
        price = money(request.form.get("purchase_price"), "Purchase price")
        supplier = request.form.get("supplier", "").strip()[:160]
        purchased_at = parse_datetime(request.form.get("date"))
        paid = money(request.form.get("paid"), "Paid amount")
        if paid > qty * price:
            raise ValueError("Supplier payment cannot exceed the purchase total.")
        purchase = Purchase(supplier=supplier or product.supplier or "", purchased_at=purchased_at,
                            total=qty * price, paid=paid, created_by=current_user().id)
        db.session.add(purchase)
        db.session.flush()
        db.session.add(PurchaseLine(purchase_id=purchase.id, product_id=product.id, quantity=qty, unit_price=price))
        product.quantity += qty
        product.purchase_price = price
        if supplier:
            product.supplier = supplier
        db.session.add(StockMovement(product_id=product.id, quantity=qty, kind="in", reason="Purchase",
                                     reference=f"Purchase #{purchase.id}", created_by=current_user().id))
        audit("created", "purchase", purchase.id, f"{qty} {product.unit} of {product.name} from {supplier}")
        db.session.commit()
        flash(f"Stock received. Purchase #{purchase.id} recorded.", "success")
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(f"Stock-in was not saved: {exc}", "error")
    return redirect(url_for("main.stock"))


@bp.post("/stock/out")
@login_required
def stock_out():
    try:
        begin_inventory_transaction()
        product = db.get_or_404(Product, int(request.form.get("product_id", "0")))
        qty = quantity(request.form.get("quantity"))
        reason = request.form.get("reason", "")
        if reason not in OUT_REASONS:
            raise ValueError("Choose a valid stock-out reason.")
        if product.quantity < qty:
            raise ValueError("Not enough stock available.")
        product.quantity -= qty
        db.session.add(StockMovement(product_id=product.id, quantity=-qty, kind="out", reason=reason,
                                     created_by=current_user().id))
        audit("created", "stock movement", product.id, f"Removed {qty} {product.unit}; reason: {reason}")
        db.session.commit()
        flash("Stock-out saved.", "success")
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(f"Stock-out was not saved: {exc}", "error")
    return redirect(url_for("main.stock"))


def form_lines():
    ids = request.form.getlist("product_id")
    quantities = request.form.getlist("quantity")
    prices = request.form.getlist("unit_price")
    if not ids or not (len(ids) == len(quantities) == len(prices)):
        raise ValueError("Add at least one complete product line.")
    lines = []
    for product_id, raw_qty, raw_price in zip(ids, quantities, prices):
        product = db.get_or_404(Product, int(product_id))
        if not product.active:
            raise ValueError(f"{product.name} is archived and cannot be used in a transaction.")
        qty = quantity(raw_qty)
        price = money(raw_price, "Unit price", allow_zero=False)
        lines.append((product, qty, price))
    return lines


@bp.route("/sales", methods=["GET", "POST"])
@login_required
def sales():
    if request.method == "POST":
        try:
            begin_inventory_transaction()
            lines = form_lines()
            subtotal = sum((q * price for _, q, price in lines), ZERO)
            discount = money(request.form.get("discount"), "Discount")
            if discount > subtotal:
                raise ValueError("Discount cannot exceed the subtotal.")
            total = subtotal - discount
            method = request.form.get("payment_method", "Cash")
            if method not in PAYMENT_METHODS:
                raise ValueError("Choose a valid payment method.")
            customer_raw = request.form.get("customer_id", "")
            customer_id = int(customer_raw) if customer_raw else None
            if customer_id:
                db.get_or_404(Customer, customer_id)
            if method == "Credit" and not customer_id:
                raise ValueError("Select a customer for a credit sale.")
            paid = money(request.form.get("paid") or str(total), "Amount received") if method != "Credit" else ZERO
            if paid > total:
                raise ValueError("Amount received cannot exceed the final amount.")
            if paid < total and not customer_id:
                raise ValueError("Select a customer to track an unpaid balance.")
            requested_by_product = {}
            for product, qty, _ in lines:
                requested_by_product[product.id] = requested_by_product.get(product.id, ZERO) + qty
            for product, requested in ((db.get_or_404(Product, pid), qty)
                                       for pid, qty in requested_by_product.items()):
                if product.quantity < requested:
                    raise ValueError(f"Not enough stock for {product.name}.")
            sale = Sale(subtotal=subtotal, discount=discount, total=total,
                        payment_method=method, paid=paid, customer_id=customer_id,
                        created_by=current_user().id)
            db.session.add(sale)
            db.session.flush()
            for product, qty, price in lines:
                product.quantity -= qty
                db.session.add(SaleLine(sale_id=sale.id, product_id=product.id, quantity=qty,
                                        unit_price=price, cost_price=product.purchase_price))
                db.session.add(StockMovement(product_id=product.id, quantity=-qty, kind="out",
                                             reason="Sale", reference=f"Sale #{sale.id}",
                                             created_by=current_user().id))
            audit("created", "sale", sale.id, f"Total PKR {total}; payment: {method}")
            db.session.commit()
            if request.form.get("print_receipt"):
                return redirect(url_for("main.receipt", sale_id=sale.id))
            flash(f"Sale #{sale.id} saved.", "success")
            return redirect(url_for("main.sales"))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            flash(f"Sale was not saved: {exc}", "error")
    recent = Sale.query.order_by(Sale.sold_at.desc()).limit(50).all()
    return render_template("sales.html", products=Product.query.filter_by(active=True).order_by(Product.name).all(),
                           customers=Customer.query.order_by(Customer.name).all(), recent=recent)


@bp.route("/sales/<int:sale_id>/receipt")
@login_required
def receipt(sale_id):
    sale = db.get_or_404(Sale, sale_id)
    return render_template("receipt.html", sale=sale)


@bp.route("/purchases", methods=["GET", "POST"])
@login_required
def purchases():
    if request.method == "POST":
        try:
            begin_inventory_transaction()
            lines = form_lines()
            supplier = request.form.get("supplier", "").strip()[:160]
            total = sum((qty * price for _, qty, price in lines), ZERO)
            paid = money(request.form.get("paid"), "Paid amount")
            if paid > total:
                raise ValueError("Supplier payment cannot exceed the purchase total.")
            purchase = Purchase(supplier=supplier, total=total, paid=paid,
                                purchased_at=parse_datetime(request.form.get("date")),
                                note=request.form.get("note", "").strip()[:300],
                                created_by=current_user().id)
            db.session.add(purchase)
            db.session.flush()
            for product, qty, price in lines:
                product.quantity += qty
                product.purchase_price = price
                if supplier:
                    product.supplier = supplier
                db.session.add(PurchaseLine(purchase_id=purchase.id, product_id=product.id,
                                            quantity=qty, unit_price=price))
                db.session.add(StockMovement(product_id=product.id, quantity=qty, kind="in",
                                             reason="Purchase", reference=f"Purchase #{purchase.id}",
                                             created_by=current_user().id))
            audit("created", "purchase", purchase.id, f"Total PKR {total}; supplier: {supplier}")
            db.session.commit()
            flash(f"Purchase #{purchase.id} saved and stock updated.", "success")
            return redirect(url_for("main.purchases"))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            flash(f"Purchase was not saved: {exc}", "error")
    return render_template("purchases.html", products=Product.query.filter_by(active=True).order_by(Product.name).all(),
                           purchases=Purchase.query.order_by(Purchase.purchased_at.desc()).limit(100).all())


@bp.post("/purchases/<int:purchase_id>/payments")
@login_required
def supplier_payment(purchase_id):
    try:
        begin_inventory_transaction()
        purchase = db.get_or_404(Purchase, purchase_id)
        amount = money(request.form.get("amount"), "Payment", allow_zero=False)
        if amount > purchase.total - purchase.paid:
            raise ValueError("Payment cannot exceed the remaining purchase balance.")
        purchase.paid += amount
        db.session.add(SupplierPayment(purchase_id=purchase.id, amount=amount,
                                       note=request.form.get("note", "").strip()[:300],
                                       created_by=current_user().id))
        audit("created", "supplier payment", purchase.id, f"PKR {amount}")
        db.session.commit()
        flash("Supplier payment recorded.", "success")
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(f"Payment was not recorded: {exc}", "error")
    return redirect(url_for("main.purchases"))


@bp.route("/expenses", methods=["GET", "POST"])
@login_required
def expenses():
    if request.method == "POST":
        try:
            title = request.form.get("title", "").strip()
            if not title:
                raise ValueError("Enter an expense description.")
            expense = Expense(title=title[:160], category=request.form.get("category", "Other"),
                              amount=money(request.form.get("amount"), "Amount", allow_zero=False),
                              spent_at=parse_datetime(request.form.get("date")),
                              note=request.form.get("note", "").strip()[:300],
                              created_by=current_user().id)
            db.session.add(expense)
            db.session.flush()
            audit("created", "expense", expense.id, f"{expense.title}: PKR {expense.amount}")
            db.session.commit()
            flash("Expense recorded.", "success")
            return redirect(url_for("main.expenses"))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            flash(f"Expense was not saved: {exc}", "error")
    return render_template("expenses.html", expenses=Expense.query.order_by(Expense.spent_at.desc()).limit(100).all())


@bp.route("/customers", methods=["GET", "POST"])
@login_required
def customers():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Customer name is required.", "error")
        else:
            customer = Customer(name=name[:160], phone=request.form.get("phone", "").strip()[:40] or None)
            db.session.add(customer)
            db.session.flush()
            audit("created", "customer", customer.id, name)
            db.session.commit()
            flash("Customer added.", "success")
            return redirect(url_for("main.customers"))
    all_customers = Customer.query.order_by(Customer.name).all()
    balances = {}
    for customer in all_customers:
        billed = db.session.query(func.coalesce(func.sum(Sale.total - Sale.paid), 0)).filter(
            Sale.customer_id == customer.id, Sale.voided.is_(False)
        ).scalar()
        received = db.session.query(func.coalesce(func.sum(CustomerPayment.amount), 0)).filter(
            CustomerPayment.customer_id == customer.id
        ).scalar()
        balances[customer.id] = Decimal(str(billed or 0)) - Decimal(str(received or 0))
    return render_template("customers.html", customers=all_customers, balances=balances)


@bp.post("/customers/<int:customer_id>/payments")
@login_required
def customer_payment(customer_id):
    customer = db.get_or_404(Customer, customer_id)
    try:
        amount = money(request.form.get("amount"), "Payment", allow_zero=False)
        billed = db.session.query(func.coalesce(func.sum(Sale.total - Sale.paid), 0)).filter(
            Sale.customer_id == customer.id, Sale.voided.is_(False)
        ).scalar()
        received = db.session.query(func.coalesce(func.sum(CustomerPayment.amount), 0)).filter(
            CustomerPayment.customer_id == customer.id
        ).scalar()
        balance = Decimal(str(billed or 0)) - Decimal(str(received or 0))
        if amount > balance:
            raise ValueError("Payment cannot exceed the customer's outstanding balance.")
        db.session.add(CustomerPayment(customer_id=customer.id, amount=amount,
                                       note=request.form.get("note", "").strip()[:300],
                                       created_by=current_user().id))
        audit("created", "customer payment", customer.id, f"PKR {amount}")
        db.session.commit()
        flash("Customer payment recorded.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(f"Payment was not recorded: {exc}", "error")
    return redirect(url_for("main.customers"))


@bp.route("/reports")
@login_required
def reports():
    period = request.args.get("period", "month")
    now = datetime.now()
    if period == "day":
        start = datetime.combine(date.today(), time.min)
    elif period == "week":
        start = datetime.combine(date.today() - timedelta(days=date.today().weekday()), time.min)
    elif period == "year":
        start = datetime(now.year, 1, 1)
    else:
        period, start = "month", datetime(now.year, now.month, 1)
    end = datetime.now() + timedelta(seconds=1)
    sales_rows = Sale.query.filter(Sale.sold_at >= start, Sale.sold_at < end, Sale.voided.is_(False)).order_by(
        Sale.sold_at.desc()).all()
    purchase_rows = Purchase.query.filter(Purchase.purchased_at >= start, Purchase.purchased_at < end).order_by(
        Purchase.purchased_at.desc()).all()
    expense_rows = Expense.query.filter(Expense.spent_at >= start, Expense.spent_at < end).order_by(
        Expense.spent_at.desc()).all()
    profit = sum((line.quantity * (line.unit_price - line.cost_price)
                  for sale in sales_rows for line in sale.lines), ZERO)
    profit -= sum((sale.discount for sale in sales_rows), ZERO)
    total_sales = sum((s.total for s in sales_rows), ZERO)
    total_expenses = sum((e.amount for e in expense_rows), ZERO)
    return render_template("reports.html", period=period, sales=sales_rows, purchases=purchase_rows,
                           expenses=expense_rows, profit=profit - total_expenses,
                           total_sales=total_sales, total_expenses=total_expenses)


@bp.get("/reports/export.csv")
@login_required
def report_csv():
    report_type = requested_report_type()
    return Response(build_report_csv(report_type), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=bm-shop-{report_type}.csv"})


def build_report_csv(report_type):
    stream = io.StringIO()
    writer = SafeCSVWriter(stream)
    if report_type == "products":
        writer.writerow(["Product", "Category", "Code", "Quantity", "Unit", "Purchase price", "Selling price", "Stock value"])
        for p in Product.query.order_by(Product.name):
            writer.writerow([p.name, p.category, p.code or "", p.quantity, p.unit, p.purchase_price, p.selling_price,
                             p.quantity * p.purchase_price])
    elif report_type == "stock":
        writer.writerow(["Date", "Product", "Movement", "Quantity", "Reason", "Reference"])
        for m in StockMovement.query.order_by(StockMovement.created_at.desc()).all():
            writer.writerow([m.created_at, m.product.name, m.kind, m.quantity, m.reason, m.reference or ""])
    elif report_type == "expenses":
        writer.writerow(["Date", "Description", "Category", "Amount", "Note"])
        for e in Expense.query.order_by(Expense.spent_at.desc()).all():
            writer.writerow([e.spent_at, e.title, e.category, e.amount, e.note or ""])
    elif report_type == "purchases":
        writer.writerow(["Date", "Purchase", "Supplier", "Total", "Paid", "Balance"])
        for p in Purchase.query.order_by(Purchase.purchased_at.desc()).all():
            writer.writerow([p.purchased_at, p.id, p.supplier, p.total, p.paid, p.total - p.paid])
    elif report_type == "credits":
        writer.writerow(["Customer", "Phone", "Outstanding (PKR)"])
        for c in Customer.query.order_by(Customer.name):
            billed = db.session.query(func.coalesce(func.sum(Sale.total - Sale.paid), 0)).filter(
                Sale.customer_id == c.id, Sale.voided.is_(False)).scalar()
            received = db.session.query(func.coalesce(func.sum(CustomerPayment.amount), 0)).filter(
                CustomerPayment.customer_id == c.id).scalar()
            writer.writerow([c.name, c.phone or "", Decimal(str(billed or 0)) - Decimal(str(received or 0))])
    elif report_type == "product-sales":
        writer.writerow(["Product", "Quantity sold", "Sales (PKR)", "Cost (PKR)", "Gross profit (PKR)"])
        rows = db.session.query(
            Product.name, func.sum(SaleLine.quantity), func.sum(SaleLine.quantity * SaleLine.unit_price),
            func.sum(SaleLine.quantity * SaleLine.cost_price)
        ).join(SaleLine, SaleLine.product_id == Product.id).join(Sale, Sale.id == SaleLine.sale_id).filter(
            Sale.voided.is_(False)
        ).group_by(Product.id).order_by(Product.name).all()
        for name, qty, total, cost in rows:
            writer.writerow([name, qty, total, cost, Decimal(str(total or 0)) - Decimal(str(cost or 0))])
    else:
        writer.writerow(["Date", "Sale", "Subtotal", "Discount", "Total", "Paid", "Payment"])
        for s in Sale.query.filter_by(voided=False).order_by(Sale.sold_at.desc()).all():
            writer.writerow([s.sold_at, s.id, s.subtotal, s.discount, s.total, s.paid, s.payment_method])
    return stream.getvalue()


@bp.get("/reports/export.xlsx")
@login_required
def report_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    report_type = requested_report_type()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = report_type[:31].replace("-", " ").title()
    headers = None
    for row_index, row in enumerate(csv.reader(io.StringIO(build_report_csv(report_type))), start=1):
        if row_index > 1:
            row = [
                float(Decimal(value)) if headers[index] and any(
                    keyword in str(headers[index]).lower()
                    for keyword in ("quantity", "price", "amount", "total", "paid", "balance",
                                    "discount", "subtotal", "profit", "cost", "value")
                ) and value else value
                for index, value in enumerate(row)
            ]
        sheet.append(row)
        if row_index == 1:
            headers = row
            for cell in sheet[row_index]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="16794B")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 12), 36)
        sheet.column_dimensions[column[0].column_letter].width = width
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return Response(output.getvalue(),
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=bm-shop-{report_type}.xlsx"})


@bp.get("/reports/export.pdf")
@login_required
def report_pdf():
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

    output = io.BytesIO()
    doc = SimpleDocTemplate(output, pagesize=landscape(A4))
    report_type = requested_report_type()
    rows = list(csv.reader(io.StringIO(build_report_csv(report_type))))[:5001]
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#16794b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#dce6df")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f8f4")]),
    ]))
    report_title = report_type.replace("-", " ").title()
    doc.build([Paragraph(f"BM Shop Manager - {report_title} Report", getSampleStyleSheet()["Title"]),
               Spacer(1, 14), table])
    return Response(output.getvalue(), mimetype="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=bm-shop-{report_type}.pdf"})


@bp.route("/admin/users", methods=["GET", "POST"])
@admin_required
def users():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "staff")
        if len(username) < 3 or len(password) < 12 or role not in ("admin", "staff"):
            flash("Use a username of at least 3 characters and a password of at least 12 characters.", "error")
        else:
            user = User(username=username, password_hash=generate_password_hash(password), role=role)
            db.session.add(user)
            try:
                db.session.flush()
                audit("created", "user", user.id, f"Created {role} account {username}")
                db.session.commit()
                flash("User account created.", "success")
                return redirect(url_for("main.users"))
            except IntegrityError:
                db.session.rollback()
                flash("That username is already in use.", "error")
    return render_template("users.html", users=User.query.order_by(User.username).all())


@bp.route("/admin/users/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_user(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user().id:
        abort(403)
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        role = request.form.get("role", "")
        password = request.form.get("password", "")
        if len(username) < 3 or role not in ("admin", "staff") or (password and len(password) < 12):
            flash("Use a valid username and role; reset passwords must be at least 12 characters.", "error")
        elif user.role == "admin" and user.active and role != "admin" and User.query.filter_by(
            role="admin", active=True
        ).count() <= 1:
            flash("Keep at least one active administrator account.", "error")
        else:
            user.username, user.role = username, role
            if password:
                user.password_hash = generate_password_hash(password)
            audit("updated", "user", user.id, f"Account updated: role={role}; password reset={bool(password)}")
            try:
                db.session.commit()
                flash("User account updated.", "success")
                return redirect(url_for("main.users"))
            except IntegrityError:
                db.session.rollback()
                flash("That username is already in use.", "error")
    return render_template("user_edit.html", user=user)


@bp.post("/admin/users/<int:user_id>/toggle")
@admin_required
def toggle_user(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user().id:
        flash("You cannot deactivate your own account.", "error")
    elif user.role == "admin" and user.active and User.query.filter_by(role="admin", active=True).count() <= 1:
        flash("Keep at least one active administrator account.", "error")
    else:
        user.active = not user.active
        audit("updated", "user", user.id, f"Active set to {user.active}")
        db.session.commit()
        flash("User account updated.", "success")
    return redirect(url_for("main.users"))


@bp.route("/admin/account", methods=["GET", "POST"])
@login_required
def account():
    user = current_user()
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        username = request.form.get("username", "").strip()
        if not check_password_hash(user.password_hash, current_password):
            flash("Current password is incorrect.", "error")
        elif len(username) < 3 or len(new_password) < 12:
            flash("Username must have 3 characters and the new password at least 12.", "error")
        else:
            user.username = username
            user.password_hash = generate_password_hash(new_password)
            audit("updated", "account", user.id, "Username/password changed")
            try:
                db.session.commit()
                flash("Account updated. Please sign in again.", "success")
                session.clear()
                return redirect(url_for("main.login"))
            except IntegrityError:
                db.session.rollback()
                flash("That username is already in use.", "error")
    return render_template("account.html", user=user)


@bp.route("/admin/history")
@admin_required
def history():
    return render_template("history.html", entries=AuditLog.query.order_by(AuditLog.created_at.desc()).limit(300).all())


@bp.route("/admin/sales/<int:sale_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_sale(sale_id):
    if request.method == "POST":
        begin_inventory_transaction()
    sale = db.get_or_404(Sale, sale_id)
    if sale.voided:
        abort(404)
    if request.method == "POST":
        try:
            new_lines = form_lines()
            subtotal = sum((q * price for _, q, price in new_lines), ZERO)
            discount = money(request.form.get("discount"), "Discount")
            if discount > subtotal:
                raise ValueError("Discount cannot exceed subtotal.")
            total = subtotal - discount
            paid = money(request.form.get("paid"), "Amount received")
            if paid > total:
                raise ValueError("Paid amount cannot exceed final amount.")
            if paid < total and not sale.customer_id:
                raise ValueError("A customer is required to track an unpaid balance.")
            method = request.form.get("payment_method", sale.payment_method)
            if method not in PAYMENT_METHODS:
                raise ValueError("Choose a valid payment method.")
            if method == "Credit" and not sale.customer_id:
                raise ValueError("A customer is required for a credit sale.")
            old_lines = list(sale.lines)
            deltas = {}
            for line in old_lines:
                deltas[line.product_id] = deltas.get(line.product_id, ZERO) + line.quantity
            for product, qty, _ in new_lines:
                deltas[product.id] = deltas.get(product.id, ZERO) - qty
            for product_id, delta in deltas.items():
                product = db.get_or_404(Product, product_id)
                if product.quantity + delta < 0:
                    raise ValueError(f"Not enough stock to make this correction for {product.name}.")
                product.quantity += delta
                if delta:
                    db.session.add(StockMovement(
                        product_id=product.id, quantity=delta, kind="adjustment",
                        reason="Sale correction", reference=f"Sale #{sale.id}",
                        created_by=current_user().id,
                    ))
            before = {
                "subtotal": str(sale.subtotal), "discount": str(sale.discount),
                "total": str(sale.total), "paid": str(sale.paid),
                "lines": [{
                    "product": line.product.name, "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price), "cost_price": str(line.cost_price),
                } for line in old_lines],
            }
            for line in old_lines:
                db.session.delete(line)
            for product, qty, price in new_lines:
                db.session.add(SaleLine(sale_id=sale.id, product_id=product.id, quantity=qty,
                                        unit_price=price, cost_price=product.purchase_price))
            sale.subtotal, sale.discount, sale.total, sale.paid = subtotal, discount, total, paid
            sale.payment_method = method
            after = {
                "subtotal": str(subtotal), "discount": str(discount), "total": str(total),
                "paid": str(paid), "payment_method": method,
                "lines": [{
                    "product": product.name, "quantity": str(qty), "unit_price": str(price),
                } for product, qty, price in new_lines],
            }
            audit("corrected", "sale", sale.id,
                  f"Before: {json.dumps(before, ensure_ascii=False)}; after: {json.dumps(after, ensure_ascii=False)}")
            db.session.commit()
            flash("Sale corrected and inventory reconciled.", "success")
            return redirect(url_for("main.reports"))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            flash(f"Sale correction was not saved: {exc}", "error")
    return render_template("record_edit.html", record=sale, record_type="sale",
                           products=Product.query.filter_by(active=True).order_by(Product.name).all())


@bp.route("/admin/purchases/<int:purchase_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_purchase(purchase_id):
    if request.method == "POST":
        begin_inventory_transaction()
    purchase = db.get_or_404(Purchase, purchase_id)
    if request.method == "POST":
        try:
            new_lines = form_lines()
            total = sum((q * price for _, q, price in new_lines), ZERO)
            paid = money(request.form.get("paid"), "Paid amount")
            if paid > total:
                raise ValueError("Paid amount cannot exceed purchase total.")
            old_lines = list(purchase.lines)
            deltas = {}
            for line in old_lines:
                deltas[line.product_id] = deltas.get(line.product_id, ZERO) - line.quantity
            for product, qty, _ in new_lines:
                deltas[product.id] = deltas.get(product.id, ZERO) + qty
            for product_id, delta in deltas.items():
                product = db.get_or_404(Product, product_id)
                if product.quantity + delta < 0:
                    raise ValueError(f"Existing stock has already been sold; cannot remove that amount of {product.name}.")
                product.quantity += delta
                if delta:
                    db.session.add(StockMovement(product_id=product.id, quantity=delta, kind="adjustment",
                                                 reason="Purchase correction", reference=f"Purchase #{purchase.id}",
                                                 created_by=current_user().id))
            before = {
                "supplier": purchase.supplier, "total": str(purchase.total), "paid": str(purchase.paid),
                "lines": [{
                    "product": line.product.name, "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price),
                } for line in old_lines],
            }
            for line in old_lines:
                db.session.delete(line)
            for product, qty, price in new_lines:
                db.session.add(PurchaseLine(purchase_id=purchase.id, product_id=product.id,
                                            quantity=qty, unit_price=price))
                product.purchase_price = price
            purchase.total, purchase.paid = total, paid
            purchase.supplier = request.form.get("supplier", "").strip()[:160]
            after = {
                "supplier": purchase.supplier, "total": str(total), "paid": str(paid),
                "lines": [{
                    "product": product.name, "quantity": str(qty), "unit_price": str(price),
                } for product, qty, price in new_lines],
            }
            audit("corrected", "purchase", purchase.id,
                  f"Before: {json.dumps(before, ensure_ascii=False)}; after: {json.dumps(after, ensure_ascii=False)}")
            db.session.commit()
            flash("Purchase corrected and inventory reconciled.", "success")
            return redirect(url_for("main.reports"))
        except (ValueError, TypeError) as exc:
            db.session.rollback()
            flash(f"Purchase correction was not saved: {exc}", "error")
    return render_template("record_edit.html", record=purchase, record_type="purchase",
                           products=Product.query.filter_by(active=True).order_by(Product.name).all())


@bp.post("/admin/sales/<int:sale_id>/void")
@admin_required
def void_sale(sale_id):
    begin_inventory_transaction()
    sale = db.get_or_404(Sale, sale_id)
    if sale.voided:
        flash("Sale is already voided.", "error")
    else:
        for line in sale.lines:
            product = db.get_or_404(Product, line.product_id)
            product.quantity += line.quantity
            db.session.add(StockMovement(product_id=product.id, quantity=line.quantity, kind="adjustment",
                                         reason="Sale void", reference=f"Sale #{sale.id}",
                                         created_by=current_user().id))
        sale.voided = True
        audit("voided", "sale", sale.id, f"Sale total PKR {sale.total}; inventory restored")
        db.session.commit()
        flash("Sale voided; the record remains in history and stock was restored.", "success")
    return redirect(url_for("main.reports"))


@bp.route("/admin/backup")
@admin_required
def backup():
    import os
    import sqlite3
    import tempfile
    from flask import after_this_request, current_app, send_file
    engine = db.engine
    if engine.dialect.name != "sqlite":
        abort(400, "Backup download is currently supported for SQLite deployments.")
    fd, backup_path = tempfile.mkstemp(
        prefix="bm-shop-backup-", suffix=".sqlite3", dir=current_app.instance_path
    )
    os.close(fd)
    os.chmod(backup_path, 0o600)
    try:
        with sqlite3.connect(engine.url.database) as source:
            with sqlite3.connect(backup_path) as target:
                # The SQLite backup API produces a consistent copy during live writes.
                source.backup(target)
    except sqlite3.Error:
        os.unlink(backup_path)
        raise

    @after_this_request
    def remove_temporary_backup(response):
        response.call_on_close(lambda: os.path.exists(backup_path) and os.unlink(backup_path))
        return response

    return send_file(backup_path, mimetype="application/x-sqlite3", as_attachment=True,
                     download_name=f"bm-shop-backup-{date.today().isoformat()}.sqlite3")


@bp.route("/admin/restore", methods=["POST"])
@admin_required
def restore():
    from pathlib import Path
    import sqlite3
    upload = request.files.get("backup_file")
    if not upload or not upload.filename:
        flash("Choose a database backup file.", "error")
        return redirect(url_for("main.dashboard"))
    target_path = Path(db.engine.url.database)
    temp_path = target_path.with_suffix(".restore.tmp")
    try:
        payload = upload.read()
        if not payload or len(payload) > 256 * 1024 * 1024:
            raise ValueError("Backup file is empty or exceeds 256 MB.")
        with open(temp_path, "wb") as target:
            target.write(payload)
        with sqlite3.connect(f"file:{temp_path}?mode=ro", uri=True) as conn:
            result = conn.execute("PRAGMA integrity_check").fetchone()
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            required = {"user", "product", "sale", "purchase", "expense"}
            if result[0] != "ok" or not required.issubset(tables):
                raise ValueError("The uploaded file is not a valid BM Shop Manager database.")
        with sqlite3.connect(target_path) as live_db:
            live_db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.session.remove()
        db.engine.dispose()
        temp_path.replace(target_path)
        flash("Database restored. Sign in again to continue.", "success")
        session.clear()
        return redirect(url_for("main.login"))
    except (ValueError, OSError, sqlite3.Error) as exc:
        if temp_path.exists():
            temp_path.unlink()
        flash(f"Restore failed; the current database was not replaced: {exc}", "error")
        return redirect(url_for("main.dashboard"))


@bp.app_errorhandler(403)
def forbidden(_error):
    return render_template("error.html", code=403, message="You do not have permission to access this page."), 403


@bp.app_errorhandler(404)
def not_found(_error):
    return render_template("error.html", code=404, message="The requested page or record was not found."), 404
