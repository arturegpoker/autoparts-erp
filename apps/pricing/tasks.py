from celery import shared_task


@shared_task
def recalculate_prices_for_product(product_id):
    from apps.masterdata.models import Product
    from .engine import PricingEngine

    product = Product.objects.get(pk=product_id)
    return PricingEngine().precalculate_for_product(product)


@shared_task
def recalculate_prices_for_supplier(supplier_id):
    """Triggered after a price list upload for a supplier."""
    from apps.masterdata.models import SupplierPrice
    from .engine import PricingEngine

    engine = PricingEngine()
    total = 0
    product_ids = (SupplierPrice.objects
                   .filter(supplier_id=supplier_id)
                   .values_list('product_id', flat=True)
                   .distinct())
    for pid in product_ids:
        from apps.masterdata.models import Product
        product = Product.objects.get(pk=pid)
        total += engine.precalculate_for_product(product)
    return total
