from rest_framework import routers
from shop.views import (
    CategoryViewSet,
    CompanyConfigViewSet,
    ProductViewSet,
)

router = routers.SimpleRouter()
router.register(r'product', ProductViewSet)
router.register(r'category', CategoryViewSet)
router.register(r'companyconfig', CompanyConfigViewSet)
urlpatterns = router.urls
