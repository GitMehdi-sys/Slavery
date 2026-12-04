from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import AttendanceCheckInView, ConductPolicyViewSet, PlaceScheduleViewSet, PlaceViewSet, PlaceZoneViewSet

router = DefaultRouter()
router.register('places', PlaceViewSet)
router.register('zones', PlaceZoneViewSet)
router.register('schedules', PlaceScheduleViewSet)
router.register('conduct', ConductPolicyViewSet)
urlpatterns = [path('attendance/check-in/', AttendanceCheckInView.as_view(), name='attendance-check-in'), path('', include(router.urls))]
