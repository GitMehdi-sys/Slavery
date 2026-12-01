from django.urls import path
from .admin_views import (
    AdminDashboardStatsView,
    AdminRulesView,
    AdminRuleDetailView,
    AdminKarmaOverrideView,
    AdminAlertSendView,
    AdminUnclaimedView,
    AdminUnclaimedDetailView,
    AdminApproveClaimView,
    AdminAuditLogView,
    AdminUserListView,
    AdminNodeView,
)

urlpatterns = [
    path('stats/', AdminDashboardStatsView.as_view(), name='admin-stats'),
    path('rules/', AdminRulesView.as_view(), name='admin-rules'),
    path('rules/<int:pk>/', AdminRuleDetailView.as_view(), name='admin-rule-detail'),
    path('karma/override/', AdminKarmaOverrideView.as_view(), name='admin-karma-override'),
    path('alerts/send/', AdminAlertSendView.as_view(), name='admin-alerts-send'),
    path('identities/unclaimed/', AdminUnclaimedView.as_view(), name='admin-unclaimed'),
    path('identities/<int:pk>/', AdminUnclaimedDetailView.as_view(), name='admin-unclaimed-delete'),
    path('identities/<int:pk>/approve-claim/', AdminApproveClaimView.as_view(), name='admin-approve-claim'),
    path('audit-logs/', AdminAuditLogView.as_view(), name='admin-audit-logs'),
    path('users/', AdminUserListView.as_view(), name='admin-users'),
    path('nodes/', AdminNodeView.as_view(), name='admin-nodes'),
]
