"""Contexto del dashboard de sistema (044)."""

from __future__ import annotations

import json
import logging

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.contrib.sessions.models import Session
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.commercial.scope import is_client
from apps.core.models import SiteConfiguration, TaskExecutionLog
from apps.core.utils import local_day_window
from apps.dashboard.services import backup as backup_service

logger = logging.getLogger(__name__)

STALE_TASK_MINUTES = 5


def has_system_dashboard_access(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if is_client(user) and not user.is_superuser:
        return False
    return bool(user.is_superuser or user.has_perm('core.view_activitylog'))


def _safe_backup_status():
    try:
        status = backup_service.backup_status(settings.DB_BACKUP_STATUS_FILE)
    except Exception:
        logger.exception('No se pudo leer el estado de respaldo')
        return None
    return status


def _safe_backup_manifest():
    try:
        return backup_service.backup_manifest(settings.DB_BACKUP_MANIFEST_FILE)
    except Exception:
        logger.exception('No se pudo leer el manifiesto de respaldos')
        return {}


def get_system_dashboard_context(user=None):
    now = timezone.now()
    config = SiteConfiguration.objects.first()
    maintenance_mode = bool(config and config.maintenance_mode)

    stale_threshold = now - timezone.timedelta(minutes=STALE_TASK_MINUTES)
    task_qs = TaskExecutionLog.objects.all()
    task_stats = {
        'error': task_qs.filter(status=TaskExecutionLog.STATUS_ERROR).count(),
        'stale': task_qs.filter(
            status=TaskExecutionLog.STATUS_ENQUEUED, enqueued_at__lt=stale_threshold
        ).count(),
        'executing': task_qs.filter(status=TaskExecutionLog.STATUS_EXECUTING).count(),
        'enqueued': task_qs.filter(status=TaskExecutionLog.STATUS_ENQUEUED).count(),
        'recent': list(task_qs.order_by('-enqueued_at')[:5]),
    }
    task_stats['attention'] = task_stats['error'] + task_stats['stale']

    backup_status = _safe_backup_status()
    backup_manifest = _safe_backup_manifest() or {}
    last_backup = None
    backups = backup_manifest.get('backups') or []
    if backups:
        last_backup = dict(backups[0])
        created = last_backup.get('created_at')
        if isinstance(created, str):
            try:
                from django.utils.dateparse import parse_datetime

                dt = parse_datetime(created)
                if dt:
                    last_backup['created_at_display'] = timezone.localtime(dt).strftime(
                        '%d/%m/%Y %H:%M'
                    )
            except Exception:
                pass
        size = last_backup.get('size')
        if isinstance(size, int):
            last_backup['size_display'] = (
                f'{size / (1024 * 1024):.1f} MB' if size >= 1024 * 1024 else f'{size / 1024:.0f} KB'
            )
    backup_info = {
        'status': backup_status,
        'last_backup': last_backup,
        'count': len(backups),
        'busy': bool(backup_service.is_busy(backup_status)) if backup_status else False,
        'last_state': (backup_status or {}).get('state'),
    }

    inicio_hoy, fin_hoy = local_day_window(timezone.localdate())
    user_stats = {
        'total_users': User.objects.count(),
        'active_today': User.objects.filter(
            last_login__gte=inicio_hoy, last_login__lt=fin_hoy
        ).count(),
        'staff_users': User.objects.filter(is_staff=True).count(),
        'active_sessions': Session.objects.filter(expire_date__gt=now).count(),
        'groups': Group.objects.count(),
    }

    attention_items = []
    if maintenance_mode:
        attention_items.append('Mantenimiento activo')
    if task_stats['error']:
        attention_items.append(f'{task_stats["error"]} tarea(s) con error')
    if task_stats['stale']:
        attention_items.append(f'{task_stats["stale"]} tarea(s) estancada(s)')
    if backup_info['last_state'] in {'failed', 'error'}:
        attention_items.append('Último respaldo con error')

    task_chart = {
        'labels': ['Errores', 'Estancadas', 'Ejecutando', 'En cola'],
        'values': [
            task_stats['error'],
            task_stats['stale'],
            task_stats['executing'],
            task_stats['enqueued'],
        ],
    }
    trend_start = now - timezone.timedelta(days=6)
    trend_prev_start = now - timezone.timedelta(days=13)
    trend_rows = (
        task_qs.filter(enqueued_at__date__gte=trend_start.date())
        .annotate(day=TruncDate('enqueued_at'))
        .values('day')
        .annotate(total=Count('id'))
    )
    trend_map = {row['day']: row['total'] for row in trend_rows}
    trend_labels = []
    trend_values = []
    for i in range(6, -1, -1):
        day = (now - timezone.timedelta(days=i)).date()
        trend_labels.append(day.strftime('%d/%m'))
        trend_values.append(trend_map.get(day, 0))
    current_7 = sum(trend_values)
    previous_7 = task_qs.filter(
        enqueued_at__date__gte=trend_prev_start.date(), enqueued_at__date__lt=trend_start.date()
    ).count()
    if previous_7:
        task_trend_delta = round(((current_7 - previous_7) / previous_7) * 100)
    else:
        task_trend_delta = 100 if current_7 else 0

    inactive_users = max(user_stats['total_users'] - user_stats['active_today'], 0)
    user_chart = {
        'labels': ['Activos hoy', 'Staff', 'Sesiones activas', 'Sin actividad hoy'],
        'values': [
            user_stats['active_today'],
            user_stats['staff_users'],
            user_stats['active_sessions'],
            inactive_users,
        ],
    }
    return {
        'maintenance_mode': maintenance_mode,
        'task_stats': task_stats,
        'backup_info': backup_info,
        'user_stats': user_stats,
        'attention_items': attention_items,
        'task_chart_labels': json.dumps(task_chart['labels']),
        'task_chart_values': json.dumps(task_chart['values']),
        'user_chart_labels': json.dumps(user_chart['labels']),
        'user_chart_values': json.dumps(user_chart['values']),
        'task_trend_labels': json.dumps(trend_labels),
        'task_trend_values': json.dumps(trend_values),
        'task_trend_total': current_7,
        'task_trend_delta': task_trend_delta,
    }
