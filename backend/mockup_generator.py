"""Générateur de maquette PNG personnalisée (800x450) avec Pillow."""

import io
import re
import unicodedata
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from backend.config import COMPANY_NAME, COMPANY_WEBSITE


def slugify_domain(name: str) -> str:
    """Transforme un nom d'entreprise en sous-domaine propre."""
    text = unicodedata.normalize("NFKD", name or "entreprise").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:28].strip("-") or "votre-entreprise")


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = (
        [
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def generate_mockup_png(prospect: dict[str, Any]) -> tuple[bytes, str]:
    """Génère une image PNG 800x450 (< 150 Ko) d'aperçu desktop + mobile."""
    nom = (prospect.get("nom") or "Votre Entreprise")[:38]
    ville = (prospect.get("ville") or "Votre Secteur")[:28]
    secteur = (prospect.get("secteur") or "Artisan & Service Local")[:40]
    slug = slugify_domain(nom)
    domain_url = f"www.{slug}.fr"

    w, h = 800, 450
    img = Image.new("RGB", (w, h), "#0b1120")
    draw = ImageDraw.Draw(img)

    f_title = _load_font(26, bold=True)
    f_sub = _load_font(15, bold=False)
    f_btn = _load_font(13, bold=True)
    f_small = _load_font(11, bold=False)
    f_badge = _load_font(12, bold=True)

    # --- Fenêtre Desktop (gauche) ---
    draw.rounded_rectangle([24, 20, 610, 395], radius=12, fill="#111827", outline="#334155", width=2)
    # Barre navigateur
    draw.rounded_rectangle([24, 20, 610, 52], radius=12, fill="#1e293b")
    draw.rectangle([24, 40, 610, 52], fill="#1e293b")
    for idx, col in enumerate(("#ef4444", "#f59e0b", "#10b981")):
        draw.ellipse([38 + idx * 16, 31, 47 + idx * 16, 40], fill=col)
    draw.rounded_rectangle([100, 27, 500, 45], radius=6, fill="#0f172a")
    draw.text((112, 30), f"https://{domain_url}", fill="#38bdf8", font=f_small)

    # Hero Section Desktop
    draw.rectangle([26, 54, 608, 250], fill="#0f172a")
    draw.text((48, 72), secteur.upper(), fill="#10b981", font=f_small)
    draw.text((48, 94), nom, fill="#f8fafc", font=f_title)
    draw.text((48, 130), f"Votre expert de confiance à {ville} et alentours", fill="#cbd5e1", font=f_sub)

    # Bouton CTA
    draw.rounded_rectangle([48, 168, 250, 204], radius=8, fill="#10b981")
    draw.text((66, 179), "Demander un devis gratuit", fill="#052e16", font=f_btn)

    # 3 Badges en bas du desktop
    badges = [
        "✓ Visible sur Google & Maps",
        "✓ Recommandé par ChatGPT & Gemini (GEO)",
        "✓ 100 % propriétaire sans abonnement",
    ]
    y_badge = 272
    for b in badges:
        draw.rounded_rectangle([48, y_badge, 585, y_badge + 28], radius=6, fill="#1e293b", outline="#10b981", width=1)
        draw.text((62, y_badge + 7), b, fill="#a7f3d0", font=f_badge)
        y_badge += 36

    # --- Aperçu Smartphone (droite) ---
    draw.rounded_rectangle([632, 46, 776, 368], radius=18, fill="#0f172a", outline="#475569", width=3)
    draw.rounded_rectangle([684, 54, 724, 59], radius=2, fill="#334155")
    draw.text((646, 76), "MOBILE", fill="#10b981", font=f_small)
    draw.text((646, 96), nom[:14], fill="#f8fafc", font=f_btn)
    draw.text((646, 118), ville[:18], fill="#94a3b8", font=f_small)
    draw.rounded_rectangle([646, 146, 762, 174], radius=6, fill="#10b981")
    draw.text((664, 154), "Appeler / Devis", fill="#052e16", font=f_small)
    draw.rounded_rectangle([646, 192, 762, 240], radius=6, fill="#1e293b")
    draw.text((654, 202), "SEO + GEO", fill="#38bdf8", font=f_small)
    draw.text((654, 218), "Google & IA", fill="#cbd5e1", font=f_small)

    # --- Bandeau pied de maquette ---
    draw.rectangle([0, 410, w, h], fill="#020617")
    draw.text(
        (24, 423),
        f"Maquette indicative réalisée par {COMPANY_NAME} — {COMPANY_WEBSITE}",
        fill="#94a3b8",
        font=f_small,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), f"apercu-site-{slug}.png"
