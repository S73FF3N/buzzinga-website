"""Category wishes are removed. Open wishes are refunded; past bookings stay in the ledger."""


from django.db import migrations


def refund_open_wishes(apps, schema_editor):
    """Open wishes were paid already: give the Geistesblitze back before the table goes."""
    CategoryWish = apps.get_model("quizliga", "CategoryWish")
    SparkTransaction = apps.get_model("quizliga", "SparkTransaction")
    for wish in CategoryWish.objects.filter(status="open").select_related("category"):
        SparkTransaction.objects.create(
            user_id=wish.user_id, amount=wish.amount, kind="wish",
            reason=f"Themenwunsch „{wish.category.name_de}“ erstattet (Funktion entfernt)")


class Migration(migrations.Migration):

    dependencies = [
        ("quizliga", "0005_stakes"),
    ]

    operations = [
        migrations.RunPython(refund_open_wishes, migrations.RunPython.noop),
        migrations.DeleteModel(
            name="CategoryWish",
        ),
    ]
