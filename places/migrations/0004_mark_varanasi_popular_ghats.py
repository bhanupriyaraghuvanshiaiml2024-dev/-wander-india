from django.db import migrations

def mark_popular(apps, schema_editor):
    Place = apps.get_model("places", "Place")
    names = ["Namo Ghat", "Panchganga Ghat", "Manikarnika Ghat", "Dr. Rajendra Prasad Ghat", "Darbhanga Ghat", "Scindia Ghat", "Ahilyabai Ghat", "Kedar Ghat", "Dasaswamedh Ghat", "Dashashvamedh Ghat"]
    Place.objects.filter(destination__slug="varanasi", category="ghat", name__in=names).update(is_hidden_gem=False)

def reverse_mark(apps, schema_editor):
    pass

class Migration(migrations.Migration):
    dependencies = [("places", "0003_place_classification_locked")]
    operations = [migrations.RunPython(mark_popular, reverse_mark)]
