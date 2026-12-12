document.addEventListener("DOMContentLoaded", () => {
  const translations = {
    "BM Shop Manager": "بی ایم شاپ مینیجر",
    "Shop operations": "دکان کا انتظام",
    "WORKSPACE": "کام کی جگہ",
    "Dashboard": "ڈیش بورڈ",
    "Point of sale": "فروخت",
    "Products": "مصنوعات",
    "Stock movements": "اسٹاک کی نقل و حرکت",
    "Purchases": "خریداری",
    "Expenses": "اخراجات",
    "Customers & credit": "گاہک اور ادھار",
    "Reports": "رپورٹس",
    "ADMINISTRATION": "انتظامیہ",
    "Team accounts": "ٹیم اکاؤنٹس",
    "Change history": "تبدیلیوں کی تاریخ",
    "Backup & restore": "بیک اپ اور بحالی",
    "Account": "اکاؤنٹ",
    "Log out": "لاگ آؤٹ",
    "WORKSPACE": "کام کی جگہ",
    "OVERVIEW ·": "جائزہ ·",
    "Today's sales": "آج کی فروخت",
    "Today's purchases": "آج کی خریداری",
    "Estimated profit today": "آج کا متوقع منافع",
    "Cash received today": "آج وصول شدہ نقد",
    "Inventory items": "اسٹاک کی اشیا",
    "Stock value": "اسٹاک کی مالیت",
    "Low stock": "کم اسٹاک",
    "Out of stock": "اسٹاک ختم",
    "Stock alerts": "اسٹاک الرٹس",
    "Manage stock →": "اسٹاک کا انتظام →",
    "Expiry watch": "میعاد ختم ہونے کا انتباہ",
    "Products expiring within the next 30 days": "اگلے ۳۰ دن میں میعاد ختم ہونے والی مصنوعات",
    "Product": "مصنوعات",
    "Category": "قسم",
    "Product name": "مصنوعات کا نام",
    "Purchase price (PKR)": "خرید قیمت (روپے)",
    "Selling price (PKR)": "فروخت قیمت (روپے)",
    "Opening quantity": "ابتدائی مقدار",
    "Minimum stock alert": "کم از کم اسٹاک الرٹ",
    "Expiry date (optional)": "میعاد ختم ہونے کی تاریخ (اختیاری)",
    "Add product": "مصنوعات شامل کریں",
    "Save product": "محفوظ کریں",
    "Save changes": "تبدیلیاں محفوظ کریں",
    "Quantity": "مقدار",
    "Unit": "اکائی",
    "Supplier": "سپلائر",
    "Payment method": "ادائیگی کا طریقہ",
    "Customer": "گاہک",
    "Amount received (PKR)": "وصول شدہ رقم (روپے)",
    "Discount (PKR)": "رعایت (روپے)",
    "Save sale": "فروخت محفوظ کریں",
    "Print receipt after saving": "محفوظ کرنے کے بعد رسید پرنٹ کریں",
    "＋ Add another item": "＋ ایک اور چیز شامل کریں",
    "＋ Add product": "＋ مصنوعات شامل کریں",
    "Add customer": "گاہک شامل کریں",
    "Save expense": "اخراجات محفوظ کریں",
    "Save purchase & receive stock": "خریداری محفوظ کریں اور اسٹاک وصول کریں",
    "Receive stock": "اسٹاک وصول کریں",
    "Record stock out": "اسٹاک اخراج درج کریں",
    "Create account": "اکاؤنٹ بنائیں",
    "Create secure admin account": "محفوظ ایڈمن اکاؤنٹ بنائیں",
    "Sign in": "لاگ ان",
    "Username": "صارف نام",
    "Password": "پاس ورڈ",
    "Current password": "موجودہ پاس ورڈ",
    "New password": "نیا پاس ورڈ",
    "Confirm password": "پاس ورڈ کی تصدیق",
    "Role": "کردار",
    "Status": "حیثیت",
    "Active": "فعال",
    "Inactive": "غیر فعال",
    "Edit": "ترمیم",
    "Correct": "درست کریں",
    "Void": "منسوخ کریں",
    "Save correction": "درستگی محفوظ کریں",
    "Search": "تلاش",
    "Search name, code, category": "نام، کوڈ یا قسم تلاش کریں",
    "Description": "تفصیل",
    "Date": "تاریخ",
    "Amount (PKR)": "رقم (روپے)",
    "Phone": "فون",
    "Today": "آج",
    "This week": "اس ہفتے",
    "This month": "اس مہینے",
    "This year": "اس سال",
    "Estimated profit": "متوقع منافع",
    "Export sales PDF": "فروخت PDF برآمد کریں",
    "Export sales CSV": "فروخت CSV برآمد کریں",
    "Download backup": "بیک اپ ڈاؤن لوڈ کریں",
    "Restore": "بحال کریں",
    "Log in": "لاگ ان",
    "Good": "اچھا",
    "Low": "کم",
    "Out": "ختم",
    "piece": "عدد",
    "bottle": "بوتل",
    "packet": "پیکٹ",
    "kg": "کلوگرام",
    "gram": "گرام",
    "litre": "لیٹر",
    "carton": "کارٹن",
    "dozen": "درجن"
  };
  const languageButton = document.getElementById("language-toggle");
  const languageKey = "bm-shop-language";
  const applyLanguage = (language) => {
    const urdu = language === "ur";
    document.documentElement.lang = urdu ? "ur-PK" : "en";
    document.documentElement.dir = urdu ? "rtl" : "ltr";
    document.body.classList.toggle("urdu", urdu);
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (!node.__englishText) node.__englishText = node.nodeValue;
      const english = node.__englishText.trim();
      const translation = translations[english];
      if (urdu && translation) node.nodeValue = node.__englishText.replace(english, translation);
      else if (!urdu) node.nodeValue = node.__englishText;
    }
    if (languageButton) languageButton.textContent = urdu ? "English" : "اردو";
    document.querySelectorAll("input[placeholder],button[title]").forEach((element) => {
      if (!element.dataset.englishText) element.dataset.englishText = element.placeholder || element.title;
      const original = element.dataset.englishText;
      if (urdu && translations[original]) {
        if (element.placeholder) element.placeholder = translations[original];
        if (element.title) element.title = translations[original];
      } else {
        if (element.placeholder) element.placeholder = original;
        if (element.title) element.title = original;
      }
    });
  };
  if (languageButton) {
    applyLanguage(localStorage.getItem(languageKey) || "en");
    languageButton.addEventListener("click", () => {
      const next = document.documentElement.lang === "ur-PK" ? "en" : "ur";
      localStorage.setItem(languageKey, next);
      applyLanguage(next);
    });
  }

  const list = document.getElementById("line-list");
  const template = document.getElementById("line-template");
  const addButton = document.getElementById("add-line");

  const updateSummary = () => {
    if (!list) return;
    let count = 0;
    let subtotal = 0;
    list.querySelectorAll(".line-row").forEach((row) => {
      const selected = row.querySelector(".line-product")?.selectedOptions[0];
      const qty = Number(row.querySelector('[name="quantity"]')?.value || 0);
      const price = Number(row.querySelector('[name="unit_price"]')?.value || 0);
      if (row.querySelector(".line-product")?.value) count += 1;
      subtotal += qty * price;
      if (selected && !row.querySelector('[name="unit_price"]').value) {
        row.querySelector('[name="unit_price"]').value = selected.dataset.price || "";
      }
    });
    const countLabel = document.getElementById("line-count");
    const subtotalLabel = document.getElementById("subtotal-preview");
    if (countLabel) countLabel.textContent = String(count);
    if (subtotalLabel) subtotalLabel.textContent = `PKR ${subtotal.toFixed(2)}`;
    const discount = Number(document.querySelector('[name="discount"]')?.value || 0);
    const discountLabel = document.getElementById("discount-preview");
    const totalLabel = document.getElementById("total-preview");
    if (discountLabel) discountLabel.textContent = `PKR ${discount.toFixed(2)}`;
    if (totalLabel) totalLabel.textContent = `PKR ${Math.max(0, subtotal - discount).toFixed(2)}`;
  };

  if (list && template && addButton) {
    addButton.addEventListener("click", () => {
      list.append(template.content.cloneNode(true));
      applyLanguage(document.documentElement.lang === "ur-PK" ? "ur" : "en");
      updateSummary();
      list.querySelector(".line-row:last-child .line-product")?.focus();
    });
    list.addEventListener("click", (event) => {
      const remove = event.target.closest(".remove-line");
      if (!remove) return;
      const rows = list.querySelectorAll(".line-row");
      if (rows.length > 1) remove.closest(".line-row").remove();
      else {
        const row = rows[0];
        row.querySelector(".line-product").value = "";
        row.querySelector('[name="quantity"]').value = "";
        row.querySelector('[name="unit_price"]').value = "";
      }
      updateSummary();
    });
    list.addEventListener("input", updateSummary);
    document.getElementById("transaction-form")?.addEventListener("input", updateSummary);
    list.addEventListener("change", (event) => {
      if (event.target.matches(".line-product")) {
        const priceInput = event.target.closest(".line-row").querySelector('[name="unit_price"]');
        priceInput.value = event.target.selectedOptions[0]?.dataset.price || "";
      }
      updateSummary();
    });
    updateSummary();
  }
});
