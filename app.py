import json
import os
import re
import secrets
import shutil
import threading
import time
import unicodedata
from functools import wraps
from pathlib import Path
from urllib.parse import quote

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import cloudinary
    import cloudinary.api
    import cloudinary.uploader
except ImportError:
    cloudinary = None

BASE = Path(__file__).parent
DATA_DIR = BASE / "data"
DATA_DIR.mkdir(exist_ok=True)
PRODUCTS_FILE = DATA_DIR / "products.json"
ORDERS_FILE = DATA_DIR / "orders.json"
UPLOAD_DIR = BASE / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".heic"}
MAX_PHOTOS = 8

# ───────────── RÉGLAGES DU SITE ─────────────
SITE_NAME = os.environ.get("BOUTIQUE_NOM", "SKY_FASHION")
TAGLINE = os.environ.get("TAGLINE", "L'élégance du quotidien, livrée chez vous.")
CURRENCY = os.environ.get("CURRENCY", "$")
WHATSAPP = os.environ.get("WHATSAPP_NUMBER", "243982537479")  # sans +
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "faidalaurentia@gmail.com")
CITY = os.environ.get("CITY", "BUKAVU")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
DEBUG_MODE = os.environ.get("FLASK_DEBUG", "0").lower() in {"1", "true", "yes"}
# ────────────────────────────────────────────

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = not DEBUG_MODE
_lock = threading.Lock()

CLOUDINARY_ENABLED = bool(
    cloudinary
    and os.environ.get("CLOUDINARY_CLOUD_NAME")
    and os.environ.get("CLOUDINARY_API_KEY")
    and os.environ.get("CLOUDINARY_API_SECRET")
)
if CLOUDINARY_ENABLED:
    cloudinary.config(
        cloud_name=os.environ["CLOUDINARY_CLOUD_NAME"],
        api_key=os.environ["CLOUDINARY_API_KEY"],
        api_secret=os.environ["CLOUDINARY_API_SECRET"],
        secure=True,
    )

# ───────────── CATALOGUE (8 CATÉGORIES) ─────────────
CATEGORIES = [
    {"id": "robes", "name": "Robes", "icon": "👗"},
    {"id": "complets-pantalon", "name": "Complets pantalon", "icon": "🧥"},
    {"id": "jeans-tissus-dames", "name": "Pantalons jeans et tissus dames", "icon": "👖"},
    {"id": "habillement-enfant", "name": "Habillement enfant", "icon": "🧒"},
    {"id": "chemises-dames-hommes", "name": "Chemises dames et hommes", "icon": "👔"},
    {"id": "jeans-tissus-hommes", "name": "Pantalons jeans et tissus hommes", "icon": "🩳"},
    {"id": "sacs-a-main", "name": "Sacs à main", "icon": "👜"},
    {"id": "chaussures-hommes-dames", "name": "Chaussures hommes et dames", "icon": "👞"},
]
CAT_NAME = {c["id"]: c["name"] for c in CATEGORIES}
# ────────────────────────────────────────────────────


def _atomic_write_json(path: Path, payload):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


def load_products():
    if PRODUCTS_FILE.exists():
        return json.loads(PRODUCTS_FILE.read_text("utf-8"))
    return []


def save_products(items):
    _atomic_write_json(PRODUCTS_FILE, items)


def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "article"


def product_images(p):
    urls = p.get("image_urls")
    if isinstance(urls, list) and urls:
        return urls
    folder = UPLOAD_DIR / p["id"]
    files = sorted(f.name for f in folder.iterdir() if f.suffix.lower() in IMG_EXT) if folder.is_dir() else []
    if files:
        return [url_for("static", filename=f"uploads/{p['id']}/{n}") for n in files]
    return [url_for("placeholder")]


def enrich(p):
    q = dict(p)
    q["images"] = product_images(p)
    q["cat_name"] = CAT_NAME.get(p["cat"], "Divers")
    q["discount"] = round((1 - p["price"] / p["old"]) * 100) if p.get("old") and p["old"] > p["price"] else 0
    return q


def admin_required(f):
    @wraps(f)
    def wrap(*a, **k):
        if not session.get("admin"):
            if request.path.startswith("/api/"):
                return jsonify(ok=False, error="Connexion requise."), 401
            return redirect(url_for("login", next=request.path))
        return f(*a, **k)
    return wrap


@app.template_filter("money")
def money(v):
    s = f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"
    return s.replace(",", " ") + f" {CURRENCY}"


@app.context_processor
def inject_globals():
    return dict(
        currency=CURRENCY,
        site_name=SITE_NAME,
        tagline=TAGLINE,
        categories=CATEGORIES,
        whatsapp=WHATSAPP,
        contact_email=CONTACT_EMAIL,
        city=CITY,
        year=time.localtime().tm_year,
        is_admin=bool(session.get("admin")),
    )


# ── Pages ──
@app.route("/")
def index():
    selected_cat = request.args.get("cat", "").strip()
    items = sorted(load_products(), key=lambda p: p.get("created", 0), reverse=True)
    if selected_cat in CAT_NAME:
        items = [p for p in items if p.get("cat") == selected_cat]
    return render_template(
        "index.html",
        products=[enrich(p) for p in items],
        selected_cat=selected_cat,
    )


@app.route("/produit/<pid>")
def product(pid):
    items = load_products()
    p = next((x for x in items if x["id"] == pid), None) or abort(404)
    others = sorted((x for x in items if x["id"] != pid), key=lambda x: (x["cat"] != p["cat"], -x.get("created", 0)))
    return render_template("product.html", p=enrich(p), related=[enrich(x) for x in others[:4]])


@app.route("/placeholder.svg")
def placeholder():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 1000">'
        '<rect width="800" height="1000" fill="#14171f"/>'
        '<text x="400" y="520" font-size="160" text-anchor="middle">📷</text>'
        '<text x="400" y="640" font-family="Arial" font-size="30" fill="#888" text-anchor="middle">Aucune photo</text></svg>'
    )
    return Response(svg, mimetype="image/svg+xml")


# ── Espace vendeur ──
@app.route("/admin/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if not ADMIN_PASSWORD:
            error = "ADMIN_PASSWORD non configuré sur le serveur."
        elif secrets.compare_digest(request.form.get("password", ""), ADMIN_PASSWORD):
            session["admin"] = True
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("add"))
        else:
            error = "Mot de passe incorrect."
    return render_template("login.html", error=error)


@app.route("/admin/logout")
def logout():
    session.pop("admin", None)
    return redirect(url_for("index"))


@app.route("/ajouter")
@admin_required
def add():
    return render_template("add.html", max_photos=MAX_PHOTOS)


@app.route("/api/products", methods=["POST"])
@admin_required
def create_product():
    f = request.form
    name = f.get("name", "").strip()[:90]
    cat = f.get("cat", "").strip()
    desc = f.get("desc", "").strip()[:1200]
    try:
        price = float(f.get("price", "").replace(",", "."))
        old = float(f["old"].replace(",", ".")) if f.get("old", "").strip() else None
    except ValueError:
        return jsonify(ok=False, error="Prix invalide."), 400
    photos = [x for x in request.files.getlist("photos") if x and x.filename][:MAX_PHOTOS]
    if len(name) < 2:
        return jsonify(ok=False, error="Entrez le nom de l'article."), 400
    if cat not in CAT_NAME:
        return jsonify(ok=False, error="Choisissez une catégorie."), 400
    if not 0 < price < 10_000_000:
        return jsonify(ok=False, error="Prix invalide."), 400
    if not photos:
        return jsonify(ok=False, error="Ajoutez au moins une photo."), 400

    pid = f"{slugify(name)}-{secrets.token_hex(2)}"
    image_urls = []
    public_ids = []
    saved = 0

    if CLOUDINARY_ENABLED:
        folder_cloud = f"nunuabk/products/{pid}"
        for n, ph in enumerate(photos, 1):
            res = cloudinary.uploader.upload(
                ph,
                folder=folder_cloud,
                public_id=f"{n:02d}",
                overwrite=True,
                resource_type="image",
                quality="auto",
                fetch_format="auto",
                transformation=[{"width": 1400, "crop": "limit"}],
            )
            image_urls.append(res["secure_url"])
            public_ids.append(res["public_id"])
            saved += 1
    else:
        folder = UPLOAD_DIR / pid
        folder.mkdir(parents=True, exist_ok=True)
        for n, ph in enumerate(photos, 1):
            ext = Path(ph.filename).suffix.lower()
            if ext not in IMG_EXT:
                ext = ".jpg"
            dest = folder / f"{n:02d}{ext}"
            ph.save(dest)
            image_urls.append(url_for("static", filename=f"uploads/{pid}/{dest.name}"))
            saved += 1

    with _lock:
        items = load_products()
        items.append(
            dict(
                id=pid,
                name=name,
                cat=cat,
                price=price,
                old=old if old and old > price else None,
                desc=desc or "Article de qualité sélectionné par nos soins.",
                created=time.time(),
                image_urls=image_urls,
                cloudinary_ids=public_ids,
            )
        )
        save_products(items)
    return jsonify(ok=True, url=url_for("product", pid=pid), photos=saved)


@app.route("/api/products/<pid>/delete", methods=["POST"])
@admin_required
def delete_product(pid):
    if not re.fullmatch(r"[a-z0-9-]+", pid):
        return jsonify(ok=False, error="ID invalide."), 400
    with _lock:
        items = load_products()
        target = next((p for p in items if p["id"] == pid), None)
        remaining = [p for p in items if p["id"] != pid]
        save_products(remaining)

    if target and CLOUDINARY_ENABLED and target.get("cloudinary_ids"):
        cloudinary.api.delete_resources(target["cloudinary_ids"], invalidate=True)
    shutil.rmtree(UPLOAD_DIR / pid, ignore_errors=True)
    return jsonify(ok=True)


# ── Commandes ──
@app.route("/api/order", methods=["POST"])
def order():
    d = request.get_json(silent=True) or {}
    p = next((x for x in load_products() if x["id"] == str(d.get("product", ""))), None)
    name = str(d.get("name", "")).strip()[:80]
    phone = re.sub(r"[^\d+]", "", str(d.get("phone", "")))
    address = str(d.get("address", "")).strip()[:200]
    note = str(d.get("note", "")).strip()[:300]
    try:
        qty = int(d.get("qty", 1))
    except (TypeError, ValueError):
        qty = 0
    errors = {}
    if not p:
        errors["product"] = "Produit introuvable."
    if len(name) < 2:
        errors["name"] = "Entrez votre nom."
    if not 8 <= len(phone.replace("+", "")) <= 15:
        errors["phone"] = "Numéro de téléphone invalide."
    if len(address) < 3:
        errors["address"] = "Indiquez une adresse de livraison."
    if not 1 <= qty <= 20:
        errors["qty"] = "Quantité entre 1 et 20."
    if errors:
        return jsonify(ok=False, errors=errors), 400

    total = round(p["price"] * qty, 2)
    with _lock:
        orders = json.loads(ORDERS_FILE.read_text("utf-8")) if ORDERS_FILE.exists() else []
        ref = f"AUR-{len(orders) + 1001}"
        orders.append(
            dict(
                ref=ref,
                date=time.strftime("%Y-%m-%d %H:%M:%S"),
                product=p["id"],
                product_name=p["name"],
                qty=qty,
                total=total,
                name=name,
                phone=phone,
                address=address,
                note=note,
            )
        )
        _atomic_write_json(ORDERS_FILE, orders)

    wa = None
    if WHATSAPP:
        msg = (
            f"Bonjour, je souhaite commander ({ref}) :\n• {p['name']} × {qty}\n• Total : {total} {CURRENCY}\n"
            f"• Nom : {name}\n• Adresse : {address}"
        )
        wa = f"https://wa.me/{WHATSAPP}?text={quote(msg)}"
    return jsonify(ok=True, ref=ref, total=total, whatsapp=wa)


@app.errorhandler(404)
def not_found(_):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=DEBUG_MODE, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))