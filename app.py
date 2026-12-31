from datetime import datetime
from functools import wraps
import json
import os
from pathlib import Path
from urllib.parse import quote
import uuid

import cloudinary
import cloudinary.uploader
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
PRODUCTS_FILE = DATA_DIR / "products.json"
LOCAL_UPLOADS_DIR = BASE_DIR / "static" / "uploads"

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif"}

STOCK_LABELS = {
    "in_stock": "En stock",
    "reserved": "Réservé",
    "sold_out": "Vendu",
}

CATEGORY_ICONS = {
    "robes": "👗",
    "pantalons": "👖",
    "ensembles": "🧥",
    "chaussures": "👟",
    "sacs": "👜",
    "accessoires": "⌚",
    "hommes": "🧥",
    "femmes": "✨",
    "enfants": "🧸",
    "général": "✦",
}

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
BOUTIQUE_NOM = os.environ.get("BOUTIQUE_NOM", "SKY_FASHION")
TAGLINE = os.environ.get("TAGLINE", "L'élégance du quotidien, livrée chez vous.")
WHATSAPP_NUMBER = os.environ.get("WHATSAPP_NUMBER", "243982537479")
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "faidalaurentia@gmail.com")
CURRENCY = os.environ.get("CURRENCY", "$")
CITY = os.environ.get("CITY", "BUKAVU")


@app.template_filter("money")
def money_filter(value):
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0.0
    formatted = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    if formatted.endswith(",00"):
        formatted = formatted[:-3]
    return f"{formatted} {CURRENCY}".strip()


CLOUD_NAME = (os.environ.get("CLOUDINARY_CLOUD_NAME") or "").strip()
API_KEY = (os.environ.get("CLOUDINARY_API_KEY") or "").strip()
API_SECRET = (os.environ.get("CLOUDINARY_API_SECRET") or "").strip()
CLOUDINARY_ENABLED = all([CLOUD_NAME, API_KEY, API_SECRET])

if CLOUDINARY_ENABLED:
    cloudinary.config(
        cloud_name=CLOUD_NAME,
        api_key=API_KEY,
        api_secret=API_SECRET,
        secure=True,
    )


def parse_price(raw_value: str) -> float:
    cleaned = (raw_value or "0").strip().replace(",", ".")
    try:
        val = float(cleaned)
        return val if val >= 0 else 0.0
    except ValueError:
        return 0.0


def _slug_cat(label: str) -> str:
    cleaned = "".join(
        ch.lower() if ch.isalnum() else "-" for ch in (label or "general").strip()
    )
    return cleaned.strip("-") or "general"


def normalize_product(raw: dict) -> dict:
    item = dict(raw or {})
    pid = str(item.get("id") or uuid.uuid4().hex[:8])
    cat_label = (item.get("category") or item.get("cat_name") or "Général").strip() or "Général"
    cat_id = (item.get("cat") or _slug_cat(cat_label)).strip()

    images = item.get("images")
    if not isinstance(images, list) or not images:
        img = item.get("image_url") or ""
        images = [img] if img else [url_for("static", filename="images/placeholder.jpg")]

    public_ids = item.get("public_ids")
    if not isinstance(public_ids, list):
        single_pid = item.get("public_id")
        public_ids = [single_pid] if single_pid else []

    status = str(item.get("status") or "in_stock").strip()
    if status not in STOCK_LABELS:
        status = "in_stock"

    sku = str(item.get("sku") or f"SKY-{pid[:6].upper()}")

    item["id"] = pid
    item["sku"] = sku
    item["category"] = cat_label
    item["cat"] = cat_id
    item["cat_name"] = cat_label
    item["image_url"] = images[0]
    item["images"] = images
    item["public_ids"] = public_ids
    item["price"] = parse_price(str(item.get("price", 0)))
    item["old"] = parse_price(str(item.get("old", 0))) if item.get("old") else 0.0
    item["discount"] = int(item.get("discount") or 0)
    item["description"] = str(item.get("description") or "")
    item["status"] = status
    item["status_label"] = STOCK_LABELS[status]
    return item


def load_products() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not PRODUCTS_FILE.exists():
        try:
            PRODUCTS_FILE.write_text("[]", encoding="utf-8")
        except OSError:
            pass
        return []
    try:
        data = json.loads(PRODUCTS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [normalize_product(p) for p in data]
    except (json.JSONDecodeError, OSError):
        return []


def save_products(products: list[dict]) -> bool:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(products, ensure_ascii=False, indent=2)
    tmp_file = PRODUCTS_FILE.with_suffix(".json.tmp")
    try:
        tmp_file.write_text(payload, encoding="utf-8")
        os.replace(tmp_file, PRODUCTS_FILE)
        return True
    except OSError as exc:
        app.logger.exception("Échec sauvegarde products.json : %s", exc)
        try:
            PRODUCTS_FILE.write_text(payload, encoding="utf-8")
            return True
        except OSError:
            return False


def build_categories(products: list[dict]) -> list[dict]:
    seen = {}
    for p in products:
        cid = p["cat"]
        if cid not in seen:
            label = p["category"]
            seen[cid] = {
                "id": cid,
                "name": label,
                "icon": CATEGORY_ICONS.get(label.lower(), "✦"),
            }
    return sorted(seen.values(), key=lambda c: c["name"].lower())


def get_cart() -> list[dict]:
    raw_cart = session.get("cart")
    if isinstance(raw_cart, dict):
        migrated = []
        for pid, qty in raw_cart.items():
            try:
                q = int(qty)
                if q > 0:
                    migrated.append({"pid": str(pid), "variant": "Modèle #1", "qty": q, "img_url": ""})
            except (TypeError, ValueError):
                continue
        session["cart"] = migrated
        session.modified = True
        raw_cart = migrated

    if not isinstance(raw_cart, list):
        return []

    cleaned = []
    for entry in raw_cart:
        if not isinstance(entry, dict):
            continue
        pid = str(entry.get("pid") or "").strip()
        variant = str(entry.get("variant") or "Modèle #1").strip()
        img_url = str(entry.get("img_url") or "").strip()
        try:
            qty = int(entry.get("qty", 1))
        except (TypeError, ValueError):
            qty = 1
        if pid and qty > 0:
            cleaned.append({"pid": pid, "variant": variant, "qty": qty, "img_url": img_url})
    return cleaned


def get_orders() -> list[dict]:
    raw = session.get("orders")
    return raw if isinstance(raw, list) else []


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return view_func(*args, **kwargs)

    return wrapped


def build_whatsapp_url(message: str) -> str:
    phone = "".join(ch for ch in WHATSAPP_NUMBER if ch.isdigit())
    return f"https://wa.me/{phone}?text={quote(message)}"


@app.context_processor
def inject_shop_config():
    clean_phone = "".join(ch for ch in WHATSAPP_NUMBER if ch.isdigit())
    products = load_products()
    cart = get_cart()
    return {
        "site_name": BOUTIQUE_NOM,
        "tagline": TAGLINE,
        "boutique_nom": BOUTIQUE_NOM,
        "whatsapp_number": WHATSAPP_NUMBER,
        "whatsapp": clean_phone,
        "contact_email": CONTACT_EMAIL,
        "currency": CURRENCY,
        "city": CITY,
        "year": datetime.now().year,
        "is_admin": bool(session.get("is_admin")),
        "cloudinary_enabled": CLOUDINARY_ENABLED,
        "categories": build_categories(products),
        "cart_count": sum(row["qty"] for row in cart),
        "stock_labels": STOCK_LABELS,
    }


@app.route("/")
def index():
    products = load_products()
    category = (request.args.get("category") or request.args.get("cat") or "").strip()
    search = request.args.get("q", "").strip().lower()

    filtered = products
    if category and category.lower() not in {"tous", "all"}:
        cat_slug = _slug_cat(category)
        filtered = [
            p
            for p in filtered
            if p.get("cat") == cat_slug or p.get("category", "").lower() == category.lower()
        ]
    if search:
        filtered = [
            p
            for p in filtered
            if search in p.get("name", "").lower()
            or search in p.get("sku", "").lower()
            or search in p.get("description", "").lower()
            or search in p.get("category", "").lower()
        ]

    return render_template(
        "index.html",
        products=filtered,
        categories=build_categories(products),
        active_category=category,
        search_query=request.args.get("q", "").strip(),
    )


@app.route("/product/<pid>")
def product(pid: str):
    products = load_products()
    item = next((p for p in products if p.get("id") == pid), None)
    if not item:
        return render_template("404.html"), 404

    qty = max(1, int(request.args.get("qty", 1) or 1))
    variant = (request.args.get("variant") or "Modèle #1").strip()
    imgs = item.get("images") or [item.get("image_url", "")]
    chosen_img = imgs[0] if imgs else ""
    total = round(parse_price(str(item.get("price", 0))) * qty, 2)
    stamp = datetime.now().strftime("%d/%m %H:%M")

    wa_lines = [
        f"Bonjour {BOUTIQUE_NOM} ({CITY}) — Commande simple ({stamp})",
        f"• Réf : {item.get('sku')} | {item.get('category')} ({item.get('status_label')})",
        f"• Article : {item.get('name')}",
        f"• Motif / Couleur : {variant}",
        f"• Quantité : {qty}",
        f"• Total : {total:.2f} {CURRENCY}",
    ]
    if chosen_img.startswith("http"):
        wa_lines.append(f"• Photo : {chosen_img}")

    return render_template(
        "product.html",
        product=item,
        qty=qty,
        total=total,
        variant=variant,
        whatsapp_url=build_whatsapp_url("\n".join(wa_lines)),
    )


@app.route("/product_detail/<product_id>")
def product_detail(product_id: str):
    return redirect(url_for("product", pid=product_id))


@app.route("/cart")
def cart_view():
    products = load_products()
    by_id = {p["id"]: p for p in products}
    cart = get_cart()

    items = []
    subtotal = 0.0
    total_qty = 0
    stamp = datetime.now().strftime("%d/%m %H:%M")
    order_lines = [f"Bonjour {BOUTIQUE_NOM} ({CITY}) — Commande panier ({stamp}) :"]

    for idx, entry in enumerate(cart, start=1):
        prod = by_id.get(entry["pid"])
        if not prod:
            continue
        qty = entry["qty"]
        variant = entry["variant"] or "Modèle #1"
        img_url = entry["img_url"] or prod.get("image_url", "")
        line_total = round(parse_price(str(prod.get("price", 0))) * qty, 2)
        subtotal = round(subtotal + line_total, 2)
        total_qty += qty

        items.append({
            "index": idx,
            "product": prod,
            "variant": variant,
            "img_url": img_url,
            "qty": qty,
            "line_total": line_total,
        })

        order_lines.append(
            f"{idx}. [{prod.get('sku')}] {prod.get('name')} ({prod.get('category')} • {prod.get('status_label')}) — {variant} x{qty} = {line_total:.2f} {CURRENCY}"
        )
        if img_url.startswith("http"):
            order_lines.append(f"   Photo : {img_url}")

    order_lines.append(f"TOTAL FINAL À PAYER : {subtotal:.2f} {CURRENCY}")
    summary_text = "\n".join(order_lines)

    return render_template(
        "cart.html",
        items=items,
        subtotal=subtotal,
        total_qty=total_qty,
        summary_text=summary_text,
        whatsapp_url=build_whatsapp_url(summary_text) if items else "",
        orders=get_orders(),
        latest_receipt=None,
        redirect_whatsapp_url="",
    )


@app.route("/cart/add/<pid>", methods=["POST"])
def cart_add(pid: str):
    products = load_products()
    prod = next((p for p in products if p["id"] == pid), None)
    if not prod:
        return redirect(url_for("index"))

    if prod.get("status") == "sold_out":
        flash("Cet article est marqué Vendu.", "error")
        return redirect(url_for("product", pid=pid))

    qty = max(1, min(50, int(request.form.get("qty", 1) or 1)))
    variant = (request.form.get("variant") or "Modèle #1").strip()
    imgs = prod.get("images") or [prod.get("image_url", "")]
    img_idx = max(0, min(len(imgs) - 1, int(request.form.get("img_idx", 0) or 0)))
    img_url = (request.form.get("img_url") or imgs[img_idx] or "").strip()

    cart = get_cart()
    merged = False
    for row in cart:
        if row["pid"] == pid and row["variant"] == variant:
            row["qty"] = min(50, row["qty"] + qty)
            if img_url:
                row["img_url"] = img_url
            merged = True
            break
    if not merged:
        cart.append({"pid": pid, "variant": variant, "qty": qty, "img_url": img_url})

    session["cart"] = cart
    session.modified = True
    flash(f"Ajouté au panier : {prod['name']} ({variant}).", "success")

    next_url = (request.form.get("next") or request.referrer or "").strip()
    if next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(url_for("cart_view"))


@app.route("/cart/remove/<int:index>", methods=["POST"])
def cart_remove(index: int):
    cart = get_cart()
    if 0 <= index < len(cart):
        cart.pop(index)
        session["cart"] = cart
        session.modified = True
    return redirect(url_for("cart_view"))


@app.route("/cart/clear", methods=["POST"])
def cart_clear():
    session.pop("cart", None)
    session.modified = True
    return redirect(url_for("cart_view"))


@app.route("/cart/checkout", methods=["POST"])
def cart_checkout():
    products = load_products()
    by_id = {p["id"]: p for p in products}
    cart = get_cart()
    if not cart:
        return redirect(url_for("cart_view"))

    customer_size = (request.form.get("size") or "Standard").strip()
    delivery_fee = parse_price(request.form.get("delivery_fee", "0"))
    stamp = datetime.now().strftime("%d/%m/%Y %H:%M")
    receipt_id = f"CMD-{uuid.uuid4().hex[:6].upper()}"

    lines = []
    subtotal = 0.0
    total_qty = 0
    order_lines = [
        f"Bonjour {BOUTIQUE_NOM} ({CITY}) — Commande panier / Reçu {receipt_id} ({stamp})",
        f"Taille indiquée : {customer_size}",
    ]

    for idx, entry in enumerate(cart, start=1):
        prod = by_id.get(entry["pid"])
        if not prod:
            continue
        qty = entry["qty"]
        variant = entry["variant"] or "Modèle #1"
        img_url = entry["img_url"] or prod.get("image_url", "")
        line_total = round(parse_price(str(prod.get("price", 0))) * qty, 2)
        subtotal = round(subtotal + line_total, 2)
        total_qty += qty

        lines.append({
            "pid": prod["id"],
            "sku": prod["sku"],
            "name": prod["name"],
            "category": prod["category"],
            "variant": variant,
            "qty": qty,
            "unit_price": prod["price"],
            "line_total": line_total,
            "img_url": img_url,
        })

        order_lines.append(
            f"{idx}. [{prod['sku']}] {prod['name']} ({variant}) x{qty} = {line_total:.2f} {CURRENCY}"
        )
        if img_url.startswith("http"):
            order_lines.append(f"   Photo : {img_url}")

    grand_total = round(subtotal + delivery_fee, 2)
    order_lines.append(f"Sous-total : {subtotal:.2f} {CURRENCY}")
    if delivery_fee > 0:
        order_lines.append(f"Livraison : {delivery_fee:.2f} {CURRENCY}")
    order_lines.append(f"TOTAL FINAL À PAYER : {grand_total:.2f} {CURRENCY}")
    summary_text = "\n".join(order_lines)
    wa_url = build_whatsapp_url(summary_text)

    receipt = {
        "id": receipt_id,
        "date": stamp,
        "size": customer_size,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": grand_total,
        "total_qty": total_qty,
        "items": lines,
        "summary_text": summary_text,
        "whatsapp_url": wa_url,
        "status": "En attente confirmation vendeur",
    }

    orders = get_orders()
    orders.insert(0, receipt)
    session["orders"] = orders[:20]
    session.pop("cart", None)
    session.modified = True

    return render_template(
        "cart.html",
        items=[],
        subtotal=0.0,
        total_qty=0,
        summary_text="",
        whatsapp_url="",
        orders=session["orders"],
        latest_receipt=receipt,
        redirect_whatsapp_url=wa_url,
    )


@app.route("/orders/reorder/<receipt_id>", methods=["POST"])
def reorder_receipt(receipt_id: str):
    products = load_products()
    valid_ids = {p["id"]: p for p in products if p.get("status") != "sold_out"}
    orders = get_orders()
    receipt = next((o for o in orders if o.get("id") == receipt_id), None)
    if not receipt:
        return redirect(url_for("cart_view"))

    cart = get_cart()
    added = 0
    for item in receipt.get("items", []):
        pid = item.get("pid")
        if pid not in valid_ids:
            continue
        cart.append({
            "pid": pid,
            "variant": item.get("variant") or "Modèle #1",
            "qty": int(item.get("qty") or 1),
            "img_url": item.get("img_url") or valid_ids[pid].get("image_url", ""),
        })
        added += 1

    session["cart"] = cart
    session.modified = True
    flash(f"{added} article(s) remis dans le panier.", "success" if added else "error")
    return redirect(url_for("cart_view"))


@app.route("/api/products")
def api_products():
    return jsonify(load_products())


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        if ADMIN_PASSWORD and password == ADMIN_PASSWORD:
            session.clear()
            session["is_admin"] = True
            session.permanent = True
            return redirect(url_for("admin_dashboard"))
        error = "Mot de passe administrateur invalide."

    return render_template("admin_login.html", error=error)


@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.route("/add", methods=["GET", "POST"])
@admin_required
def add():
    return redirect(url_for("admin_dashboard"))


def _upload_single_image(image_file) -> tuple[str, str]:
    safe_name = secure_filename(image_file.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        ext = ".jpg"

    try:
        image_file.stream.seek(0)
    except (AttributeError, OSError):
        pass

    if CLOUDINARY_ENABLED:
        upload_result = cloudinary.uploader.upload(
            image_file.stream,
            folder="nunuabk/products",
            transformation=[
                {
                    "width": 1000,
                    "height": 1250,
                    "crop": "pad",
                    "background": "auto",
                },
                {"quality": "auto:eco"},
            ],
            resource_type="image",
        )
        return upload_result.get("secure_url", ""), upload_result.get("public_id", "")

    LOCAL_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{ext}"
    dest = LOCAL_UPLOADS_DIR / filename
    image_file.save(dest)
    return url_for("static", filename=f"uploads/{filename}"), ""


@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin_dashboard():
    products = load_products()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "Général").strip() or "Général"
        price = parse_price(request.form.get("price", "0"))
        description = request.form.get("description", "").strip()
        sku_input = request.form.get("sku", "").strip().upper()
        status = request.form.get("status", "in_stock").strip()
        if status not in STOCK_LABELS:
            status = "in_stock"

        raw_files = request.files.getlist("images")
        single_file = request.files.get("image")
        files = [f for f in raw_files if f and f.filename]
        if not files and single_file and single_file.filename:
            files = [single_file]
        files = files[:8]

        if not name:
            flash("Le nom du produit est obligatoire.", "error")
            return redirect(url_for("admin_dashboard"))

        uploaded_urls = []
        uploaded_ids = []

        for img in files:
            try:
                url, pid = _upload_single_image(img)
                if url:
                    uploaded_urls.append(url)
                if pid:
                    uploaded_ids.append(pid)
            except Exception as exc:
                app.logger.exception("Échec upload image : %s", exc)
                flash(
                    "Impossible d'envoyer l'une des images sur Cloudinary. Vérifie le format ou réessaie.",
                    "error",
                )
                return redirect(url_for("admin_dashboard"))

        pid = uuid.uuid4().hex[:8]
        sku = sku_input or f"SKY-{pid[:6].upper()}"
        cat_id = _slug_cat(category)
        image_url = uploaded_urls[0] if uploaded_urls else ""

        products.insert(
            0,
            {
                "id": pid,
                "sku": sku,
                "name": name,
                "category": category,
                "cat": cat_id,
                "cat_name": category,
                "price": price,
                "old": 0.0,
                "discount": 0,
                "description": description,
                "status": status,
                "image_url": image_url,
                "images": uploaded_urls,
                "public_id": uploaded_ids[0] if uploaded_ids else "",
                "public_ids": uploaded_ids,
            },
        )
        if not save_products(products):
            flash("Erreur lors de l'enregistrement du catalogue.", "error")
            return redirect(url_for("admin_dashboard"))

        flash(f"Produit ajouté ({sku} • {len(uploaded_urls)} photo(s)).", "success")
        return redirect(url_for("admin_dashboard"))

    return render_template("admin.html", products=products)


@app.route("/admin/price/<product_id>", methods=["POST"])
@admin_required
def admin_update_price(product_id: str):
    new_price = parse_price(request.form.get("price", "0"))
    products = load_products()
    for p in products:
        if p.get("id") == product_id:
            old_price = parse_price(str(p.get("price", 0)))
            if new_price < old_price and old_price > 0:
                p["old"] = old_price
                p["discount"] = round(((old_price - new_price) / old_price) * 100)
            elif new_price >= old_price:
                p["old"] = 0.0
                p["discount"] = 0
            p["price"] = new_price
            save_products(products)
            flash(f"Prix mis à jour pour {p['name']} : {new_price:.2f} {CURRENCY}.", "success")
            break
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/status/<product_id>", methods=["POST"])
@admin_required
def admin_toggle_status(product_id: str):
    order = ["in_stock", "reserved", "sold_out"]
    products = load_products()
    for p in products:
        if p.get("id") == product_id:
            cur = p.get("status", "in_stock")
            nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "in_stock"
            p["status"] = nxt
            save_products(products)
            flash(f"Statut mis à jour : {STOCK_LABELS[nxt]}.", "success")
            break
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/duplicate/<product_id>", methods=["POST"])
@admin_required
def admin_duplicate_product(product_id: str):
    products = load_products()
    source = next((p for p in products if p.get("id") == product_id), None)
    if source:
        new_id = uuid.uuid4().hex[:8]
        clone = dict(source)
        clone["id"] = new_id
        clone["sku"] = f"SKY-{new_id[:6].upper()}"
        clone["name"] = f"{source['name']} (Variante)"
        clone["status"] = "in_stock"
        clone["public_ids"] = []
        clone["public_id"] = ""
        products.insert(0, clone)
        save_products(products)
        flash(f"Produit dupliqué ({clone['sku']}).", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/delete/<product_id>", methods=["POST"])
@admin_required
def admin_delete_product(product_id: str):
    products = load_products()
    remaining = []
    deleted_item = None

    for item in products:
        if item.get("id") == product_id:
            deleted_item = item
        else:
            remaining.append(item)

    if deleted_item:
        public_ids = list(deleted_item.get("public_ids") or [])
        single_pid = deleted_item.get("public_id")
        if single_pid and single_pid not in public_ids:
            public_ids.append(single_pid)

        if CLOUDINARY_ENABLED and public_ids:
            for pid in public_ids:
                try:
                    cloudinary.uploader.destroy(pid, invalidate=True)
                except Exception as exc:
                    app.logger.exception("Échec suppression Cloudinary : %s", exc)
        else:
            for url in deleted_item.get("images") or [deleted_item.get("image_url", "")]:
                if "/static/uploads/" in url:
                    local_path = LOCAL_UPLOADS_DIR / Path(url).name
                    if local_path.exists():
                        local_path.unlink(missing_ok=True)
        save_products(remaining)
        flash("Produit supprimé.", "success")

    return redirect(url_for("admin_dashboard"))


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    debug_enabled = os.environ.get("FLASK_DEBUG", "0") == "1"
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=debug_enabled)