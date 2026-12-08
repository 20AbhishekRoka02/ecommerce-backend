from django.db import migrations, models
import django.db.models.deletion


def migrate_specifications_to_rows(apps, schema_editor):
    Product = apps.get_model("shop", "Product")
    ProductSpecification = apps.get_model("shop", "ProductSpecification")

    for product in Product.objects.all().iterator():
        specifications = product.specifications
        if not isinstance(specifications, dict):
            raise ValueError(
                f"Product {product.pk} has specifications that are not a JSON object."
            )

        ProductSpecification.objects.bulk_create(
            [
                ProductSpecification(
                    product_id=product.pk,
                    name=str(name),
                    value=str(value),
                    sort_order=index,
                )
                for index, (name, value) in enumerate(specifications.items())
            ]
        )


def restore_specifications_json(apps, schema_editor):
    Product = apps.get_model("shop", "Product")
    ProductSpecification = apps.get_model("shop", "ProductSpecification")

    for product in Product.objects.all().iterator():
        product.specifications = {
            specification.name: specification.value
            for specification in ProductSpecification.objects.filter(
                product_id=product.pk
            ).order_by("sort_order", "id")
        }
        product.save(update_fields=["specifications"])


class Migration(migrations.Migration):

    dependencies = [
        ("shop", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductSpecification",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "name",
                    models.CharField(
                        help_text="e.g., Input Voltage, Output, Warranty",
                        max_length=120,
                    ),
                ),
                (
                    "value",
                    models.CharField(
                        help_text="e.g., 180-264V AC, 24V DC / 10A",
                        max_length=255,
                    ),
                ),
                ("sort_order", models.PositiveIntegerField(default=0)),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="product_specifications",
                        to="shop.product",
                    ),
                ),
            ],
            options={
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.AlterField(
            model_name="product",
            name="specifications",
            field=models.JSONField(null=True),
        ),
        migrations.RunPython(
            migrate_specifications_to_rows,
            restore_specifications_json,
        ),
        migrations.RemoveField(
            model_name="product",
            name="specifications",
        ),
        migrations.AlterField(
            model_name="productspecification",
            name="product",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="specifications",
                to="shop.product",
            ),
        ),
    ]
