from celery import shared_task


@shared_task
def process_price_list_upload(upload_id):
    from .models import PriceListUpload
    from .loader import load_price_list

    upload = PriceListUpload.objects.get(pk=upload_id)
    return load_price_list(upload)
