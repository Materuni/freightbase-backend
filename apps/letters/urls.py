from rest_framework.routers import DefaultRouter
from apps.letters.views import OrganizationViewSet, AddressViewSet, LetterCategoryViewSet, LetterViewSet

app_name = "letters"
router = DefaultRouter()
router.register("letter-organizations", OrganizationViewSet, basename="letter_organization")
router.register("letter-addresses", AddressViewSet, basename="letter_address")
router.register("letter-categories", LetterCategoryViewSet, basename="letter_category")
router.register("letters", LetterViewSet, basename="letter")
urlpatterns = router.urls
