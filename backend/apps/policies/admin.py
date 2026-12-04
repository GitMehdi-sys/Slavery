from django.contrib import admin
from .models import AttendanceRecord, ConductPolicy, Place, PlaceSchedule, PlaceZone

admin.site.register([Place, PlaceZone, PlaceSchedule, ConductPolicy, AttendanceRecord])
