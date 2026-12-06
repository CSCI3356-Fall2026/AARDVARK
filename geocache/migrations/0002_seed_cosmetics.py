#Starter shop items. Prices assume roughly 10 points for a common catch, 25 rare, 100 legendary.
from django.db import migrations

ITEMS = [
    # kind, slug, name, description, price, glyph, css_class
    ("badge", "first-steps", "First Steps", "Caught your first codes.", 20, "👣", ""),
    ("badge", "eagle-eye", "Eagle Eye", "Sharp-sighted hunter.", 60, "🦅", ""),
    ("badge", "night-owl", "Night Owl", "Hunts after dark.", 80, "🦉", ""),
    ("badge", "heights", "Heights Explorer", "Knows every corner of the Heights.", 120, "🧭", ""),
    ("badge", "gold-rush", "Gold Rush", "Maroon and gold to the core.", 250, "🏆", ""),
    ("badge", "legend", "Legend", "Big spender. Bigger hunter.", 600, "👑", ""),

    ("frame", "frame-gold", "Gold Frame", "Classic BC gold.", 50, "", "frame-gold"),
    ("frame", "frame-maroon", "Maroon Frame", "Double maroon border.", 50, "", "frame-maroon"),
    ("frame", "frame-ivy", "Ivy Frame", "Green as the Quad in May.", 90, "", "frame-ivy"),
    ("frame", "frame-gasson", "Gasson Stone", "Thick stone-colored border.", 150, "", "frame-gasson"),
    ("frame", "frame-glow", "Golden Glow", "Animated glowing ring.", 400, "", "frame-glow"),

    ("banner", "banner-maroon", "Maroon Banner", "Solid maroon header.", 40, "", "banner-maroon"),
    ("banner", "banner-gold", "Gold Banner", "Bright gold header.", 40, "", "banner-gold"),
    ("banner", "banner-reservoir", "Reservoir", "Blue water gradient.", 100, "", "banner-reservoir"),
    ("banner", "banner-sunset", "Linden Lane Sunset", "Warm sunset gradient.", 160, "", "banner-sunset"),
    ("banner", "banner-superfan", "Superfan Stripes", "Maroon and gold stripes.", 300, "", "banner-superfan"),
]


def seed(apps, schema_editor):
    Cosmetic = apps.get_model("geocache", "Cosmetic")
    for order, (kind, slug, name, description, price, glyph, css_class) in enumerate(ITEMS):
        Cosmetic.objects.update_or_create(slug=slug, defaults={
            "kind": kind, "name": name, "description": description, "price": price,
            "glyph": glyph, "css_class": css_class, "sort_order": order,
        })


def unseed(apps, schema_editor):
    apps.get_model("geocache", "Cosmetic").objects.filter(slug__in=[item[1] for item in ITEMS]).delete()


class Migration(migrations.Migration):
    dependencies = [("geocache", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]