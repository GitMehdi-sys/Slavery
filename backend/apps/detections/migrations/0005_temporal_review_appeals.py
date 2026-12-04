import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def populate_event_ids(apps, schema_editor):
    DetectionLog = apps.get_model('detections', 'DetectionLog')
    for row in DetectionLog.objects.filter(event_id__isnull=True).iterator():
        row.event_id = uuid.uuid4()
        row.save(update_fields=['event_id'])


class Migration(migrations.Migration):
    dependencies = [
        ('detections', '0004_detectionlog_resolved_user_alter_detectionlog_action_and_more'),
        ('policies', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AlterField(model_name='detectionlog', name='action', field=models.CharField(choices=[('standing', 'Standing'), ('walking', 'Walking'), ('running', 'Running'), ('fighting', 'Fighting'), ('sitting', 'Sitting'), ('littering', 'Littering'), ('cleaning', 'Cleaning'), ('removing_item', 'Removing Item (Review Only)'), ('helping', 'Helping'), ('holding_door', 'Holding Door'), ('unknown', 'Unknown')], db_index=True, default='unknown', max_length=64)),
        migrations.AddField(model_name='detectionlog', name='event_id', field=models.UUIDField(blank=True, null=True)),
        migrations.RunPython(populate_event_ids, migrations.RunPython.noop),
        migrations.AlterField(model_name='detectionlog', name='event_id', field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
        migrations.AddField(model_name='detectionlog', name='event_start', field=models.DateTimeField(blank=True, db_index=True, null=True)),
        migrations.AddField(model_name='detectionlog', name='event_end', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='detectionlog', name='object_tracks', field=models.JSONField(blank=True, default=list, help_text='Tracked people and relevant objects across the event')),
        migrations.AddField(model_name='detectionlog', name='temporal_model', field=models.CharField(blank=True, max_length=128)),
        migrations.AddField(model_name='detectionlog', name='evidence_clip_key', field=models.CharField(blank=True, max_length=512)),
        migrations.AddField(model_name='detectionlog', name='zone', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='detections', to='policies.placezone')),
        migrations.AddField(model_name='detectionlog', name='policy', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='detections', to='policies.conductpolicy')),
        migrations.AddField(model_name='detectionlog', name='policy_evaluation', field=models.JSONField(blank=True, default=dict)),
        migrations.AddField(model_name='detectionlog', name='review_status', field=models.CharField(choices=[('pending', 'Pending review'), ('approved', 'Approved'), ('rejected', 'Rejected')], db_index=True, default='pending', max_length=16)),
        migrations.AddField(model_name='detectionlog', name='reviewed_by', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='reviewed_detections', to=settings.AUTH_USER_MODEL)),
        migrations.AddField(model_name='detectionlog', name='reviewed_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='detectionlog', name='review_reason', field=models.TextField(blank=True)),
        migrations.AddIndex(model_name='detectionlog', index=models.Index(fields=['review_status', 'timestamp'], name='det_review_ts_idx')),
        migrations.CreateModel(name='DetectionAppeal', fields=[('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')), ('reason', models.TextField()), ('status', models.CharField(choices=[('pending', 'Pending'), ('upheld', 'Upheld'), ('reversed', 'Reversed')], db_index=True, default='pending', max_length=16)), ('resolution', models.TextField(blank=True)), ('created_at', models.DateTimeField(auto_now_add=True)), ('resolved_at', models.DateTimeField(blank=True, null=True)), ('appellant', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='detection_appeals', to=settings.AUTH_USER_MODEL)), ('detection', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='appeals', to='detections.detectionlog')), ('reviewed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='resolved_detection_appeals', to=settings.AUTH_USER_MODEL))]),
        migrations.CreateModel(name='DetectionAuditEvent', fields=[('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')), ('event_type', models.CharField(max_length=32)), ('details', models.JSONField(blank=True, default=dict)), ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)), ('actor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)), ('detection', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='audit_events', to='detections.detectionlog'))], options={'ordering': ['created_at', 'id']}),
    ]
