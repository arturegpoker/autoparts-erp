from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.masterdata.models import Supplier
from .models import PriceListUpload
from .tasks import process_price_list_upload


class PriceListUploadView(APIView):
    """
    POST /api/v1/price-intelligence/upload/
    Form-data: supplier_id, file
    """
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        supplier_id = request.data.get('supplier_id')
        file = request.FILES.get('file')
        if not supplier_id or not file:
            return Response({'error': 'supplier_id and file are required'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            supplier = Supplier.objects.get(pk=supplier_id)
        except Supplier.DoesNotExist:
            return Response({'error': 'supplier not found'},
                            status=status.HTTP_404_NOT_FOUND)

        upload = PriceListUpload.objects.create(supplier=supplier, file=file)
        # Dispatch async; in DEBUG you can call synchronously for quick feedback
        process_price_list_upload.delay(upload.id)

        return Response({
            'upload_id': upload.id,
            'status': upload.status,
            'message': 'File queued for processing',
        }, status=status.HTTP_202_ACCEPTED)
