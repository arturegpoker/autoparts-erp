"""
XLSX price list loader. Reads a file using the supplier's column mapping,
normalizes articles and brands, resolves brands via synonym index,
and upserts SupplierPrice rows.
"""
from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils.timezone import now
from openpyxl import load_workbook

from apps.masterdata.models import Brand, Product, ProductGroup, SupplierPrice
from apps.masterdata.normalizers import (
    normalize_article, normalize_brand, interpret_quantity,
)

logger = logging.getLogger(__name__)


def _build_brand_index() -> dict[str, Brand]:
    """All normalized names + synonyms → Brand."""
    index = {}
    for brand in Brand.objects.all():
        index[brand.name_normalized.upper()] = brand
        for syn in brand.synonyms or []:
            index[normalize_brand(syn)] = brand
    return index


def _col_letter_to_index(letter: str) -> int:
    """A → 0, B → 1, AA → 26. Accepts 1-based numeric strings too."""
    letter = str(letter).strip().upper()
    if letter.isdigit():
        return int(letter) - 1
    result = 0
    for ch in letter:
        result = result * 26 + (ord(ch) - ord('A') + 1)
    return result - 1


def load_price_list(upload) -> dict:
    """
    Process a PriceListUpload. Returns stats dict.
    Updates the upload row in place.
    """
    upload.status = 'processing'
    upload.save(update_fields=['status'])

    profile = getattr(upload.supplier, 'price_list_profile', None)
    if profile is None:
        upload.status = 'failed'
        upload.error_sample = [{'error': 'Supplier has no price list profile'}]
        upload.save()
        return {'status': 'failed'}

    mapping = profile.mapping or {}
    required = ['article', 'brand', 'price', 'quantity']
    missing = [k for k in required if k not in mapping]
    if missing:
        upload.status = 'failed'
        upload.error_sample = [{'error': f'Mapping missing keys: {missing}'}]
        upload.save()
        return {'status': 'failed'}

    col_idx = {k: _col_letter_to_index(v) for k, v in mapping.items()}
    header_row = profile.header_row or 1

    wb = load_workbook(upload.file.path, read_only=True, data_only=True)
    ws = wb[profile.sheet_name] if profile.sheet_name else wb.active

    brand_index = _build_brand_index()
    default_group, _ = ProductGroup.objects.get_or_create(name='Без группы', parent=None)

    rows_total = 0
    rows_ok = 0
    rows_errors = 0
    error_sample: list[dict] = []

    # We want one big transaction, but if file is huge, switch to chunked
    with transaction.atomic():
        for raw_row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            rows_total += 1
            try:
                article_raw = raw_row[col_idx['article']]
                brand_raw = raw_row[col_idx['brand']]
                price_raw = raw_row[col_idx['price']]
                qty_raw = raw_row[col_idx['quantity']]

                if article_raw is None or brand_raw is None:
                    raise ValueError('article or brand is empty')

                clean_art = normalize_article(article_raw)
                if not clean_art:
                    raise ValueError('article normalized to empty')

                brand = brand_index.get(normalize_brand(brand_raw))
                if brand is None:
                    # Auto-create brand (can be curated later by admin)
                    brand = Brand.objects.create(
                        name_normalized=normalize_brand(brand_raw),
                        display_name=str(brand_raw).strip(),
                    )
                    brand_index[brand.name_normalized] = brand

                try:
                    price = Decimal(str(price_raw).replace(',', '.'))
                except (InvalidOperation, TypeError):
                    raise ValueError(f'invalid price: {price_raw!r}')
                if price <= 0:
                    raise ValueError('price must be > 0')

                quantity, on_request = interpret_quantity(qty_raw)

                product, _ = Product.objects.get_or_create(
                    clean_article=clean_art, brand=brand,
                    defaults={
                        'original_article': str(article_raw).strip(),
                        'product_group': default_group,
                        'name_short': f'{brand.display_name} {article_raw}',
                    },
                )

                SupplierPrice.objects.update_or_create(
                    supplier=upload.supplier, product=product,
                    defaults={
                        'price': price,
                        'quantity': quantity,
                        'is_on_request': on_request,
                    },
                )
                rows_ok += 1
            except Exception as e:
                rows_errors += 1
                if len(error_sample) < 20:
                    error_sample.append({'row': rows_total, 'error': str(e)})

    upload.rows_total = rows_total
    upload.rows_ok = rows_ok
    upload.rows_errors = rows_errors
    upload.error_sample = error_sample
    upload.status = 'done'
    upload.processed_at = now()
    upload.save()

    # Trigger pre-calculation asynchronously
    from apps.pricing.tasks import recalculate_prices_for_supplier
    recalculate_prices_for_supplier.delay(upload.supplier_id)

    return {
        'status': 'done',
        'rows_total': rows_total,
        'rows_ok': rows_ok,
        'rows_errors': rows_errors,
    }
