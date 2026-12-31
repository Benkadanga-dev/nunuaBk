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
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "contact@nunuabk.com")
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
    cat_label = (item.get("category") or item.get("cat_name") or "Général").strip() or "Général"
    cat_id = (item.get("cat") or _slug_cat(cat_label)).strip()

    images = item.get("images")
    if not isinstance(images, list) or not images:
        img = item.get("image_url") or ""
        images = [img] if img else [url_for("static", filename="images/placeholder.jpg")]

    public_ids = item.get("public_ids")
    if not isinstance(public_ids, list):
        pid = item.get("public_id")
        public_ids = [pid] if pid else []

    item["id"] = str(item.get("id") or uuid.uuid4().hex[:8])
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


def get_cart() -> dict[str, int]:
    raw_cart = session.get("cart")
    if not isinstance(raw_cart, dict):
        return {}
    cleaned = {}
    for pid, qty in raw_cart.items():
        try:
            q = int(qty)
            if q > 0:
                cleaned[str(pid)] = q
        except (TypeError, ValueError):
            continue
    return cleaned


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
        "cart_count": sum(cart.values()),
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
    total = round(parse_price(str(item.get("price", 0))) * qty, 2)
    wa_text = (
        f"Bonjour {BOUTIQUE_NOM} ({CITY}), je souhaite commander :\n"
        f"- Produit : {item.get('name')}\n"
        f"- Quantité : {qty}\n"
        f"- Total : {CURRENCY}{total:.2f}"
    )
    return render_template(
        "product.html",
        product=item,
        qty=qty,
        total=total,
        whatsapp_url=build_whatsapp_url(wa_text),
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
    lines = []

    for pid, qty in cart.items():
        prod = by_id.get(pid)
        if not prod:
            continue
        line_total = round(parse_price(str(prod.get("price", 0))) * qty, 2)
        subtotal = round(subtotal + line_total, 2)
        total_qty += qty
        items.append({"product": prod, "qty": qty, "line_total": line_total})
        lines.append(f"- {prod.get('name')} x{qty} ({CURRENCY}{line_total:.2f})")

    wa_message = (
        f"Bonjour {BOUTIQUE_NOM} ({CITY}), je souhaite commander :\n"
        + "\n".join(lines)
        + f"\nTotal : {CURRENCY}{subtotal:.2f}"
    )
    return render_template(
        "cart.html",
        items=items,
        subtotal=subtotal,
        total_qty=total_qty,
        whatsapp_url=build_whatsapp_url(wa_message) if items else "",
    )


@app.route("/cart/add/<pid>", methods=["POST"])
def cart_add(pid: str):
    products = load_products()
    if not any(p["id"] == pid for p in products):
        return redirect(url_for("index"))

    qty = max(1, int(request.form.get("qty", 1) or 1))
    cart = get_cart()
    cart[pid] = cart.get(pid, 0) + qty
    session["cart"] = cart
    session.modified = True
    flash("Article ajouté au panier.", "success")

    next_url = (request.form.get("next") or request.referrer or "").strip()
    if next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(url_for("cart_view"))


@app.route("/cart/remove/<pid>", methods=["POST"])
def cart_remove(pid: str):
    cart = get_cart()
    cart.pop(pid, None)
    session["cart"] = cart
    session.modified = True
    return redirect(url_for("cart_view"))


@app.route("/cart/clear", methods=["POST"])
def cart_clear():
    session.pop("cart", None)
    session.modified = True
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

        cat_id = _slug_cat(category)
        image_url = uploaded_urls[0] if uploaded_urls else ""
        products.insert(
            0,
            {
                "id": uuid.uuid4().hex[:8],
                "name": name,
                "category": category,
                "cat": cat_id,
                "cat_name": category,
                "price": price,
                "old": 0.0,
                "discount": 0,
                "description": description,
                "image_url": image_url,
                "images": uploaded_urls,
                "public_id": uploaded_ids[0] if uploaded_ids else "",
                "public_ids": uploaded_ids,
            },
        )
        if not save_products(products):
            flash("Erreur lors de l'enregistrement du catalogue.", "error")
            return redirect(url_for("admin_dashboard"))

        flash(f"Produit ajouté ({len(uploaded_urls)} photo(s)).", "success")
        return redirect(url_for("admin_dashboard"))

    return render_template("admin.html", products=products)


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