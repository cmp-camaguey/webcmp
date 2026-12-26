import re
from datetime import UTC, datetime

from django import template
from django.utils import timezone
from django.utils.html import escape, mark_safe
from django.utils.safestring import SafeData
from django.utils.timesince import timesince
from django.utils.translation import gettext as _

register = template.Library()

_ES_MX_TRANS = str.maketrans(',.', '.,')

# `parent` sigue siendo la clave interna que usan los menús para marcar la
# sección activa. La cabecera muestra esta etiqueta legible en su lugar.
_PRETITLE_LABELS = {
    'user_auth': 'Autenticación',
    'configuracion': 'Configuración',
    'comercial': 'Comercial',
    'legal': 'Legal',
    'meteorologia': 'Meteorología',
    'publicaciones': 'Publicaciones',
    'facturacion': 'Facturación',
    'servicios': 'Servicios',
    'aviso': 'Avisos',
    'avisos': 'Avisos',
    'tiempo': 'Tiempo',
    'comentario': 'Comentarios',
    'modelos': 'Modelos',
    'pago': 'Pago',
    'imagenes': 'Imágenes',
    'imágenes': 'Imágenes',
    'institucion': 'Institución',
    'dashboard': 'Dashboard',
    'Dashboard': 'Dashboard',
    'Panel': 'Dashboard',
    'Sistema': 'Sistema',
    'Inicio': 'Inicio',
    'ayuda': 'Ayuda',
}


@register.filter
def pretitle(value):
    """Etiqueta legible para el `page-pretitle` sin tocar la clave del menú."""
    if not value:
        return value
    return _PRETITLE_LABELS.get(value, value)


@register.filter(name='format_cup')
def format_cup(value):
    """Formatea un precio en CUP: `$1.234,56` (miles con `.`, decimal con `,`)."""
    if not value:
        return '$0,00'
    return f'${format(value, ",.2f").translate(_ES_MX_TRANS)}'


@register.filter
def get_dict_value(dictionary, key):
    return dictionary.get(key, '--')


@register.filter
def action_description(action_flag):
    descriptions = {
        1: 'Adición',
        2: 'Cambio',
        3: 'Eliminación',
        4: 'Inicio de Sesión',
        5: 'Cierre de Sesión',
        6: 'Modo de Mantenimiento (activado/desactivado)',
    }
    return descriptions.get(action_flag, 'Acción Desconocida')


@register.filter
def get_icon_for_action(action_flag):
    icons = {
        1: 'ti-circle-plus text-green',
        2: 'ti-edit text-orange',
        3: 'ti-trash text-red',
        4: 'ti-login-2 text-green',
        5: 'ti-logout text-red',
        6: 'ti-settings',
    }
    classes = icons.get(action_flag, 'ti-info-circle text-secondary')
    return mark_safe(f'<i class="icon ti {classes}" aria-hidden="true"></i>')  # nosec B703


@register.filter
def time_since(value):
    if not value:
        return ''
    return _('hace %(timesince)s') % {
        'timesince': re.sub(r',\s*', ', ', timesince(value)),
    }


_ISO_DATETIME = re.compile(
    r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?'
)


@register.filter
def local_datetime_in_text(value):
    """Reescribe las fechas ISO incrustadas en un texto a la hora local.

    `ActivityLog.object_repr` guarda el `str(obj)` del momento, así que las
    filas anteriores al arreglo de los `__str__` conservan
    `2026-11-07 22:41:39.815152+00:00`. El registro es un histórico y no se
    reescribe lo guardado: se presenta legible al leerlo.
    """
    if not value:
        return ''

    def _reemplazo(match):
        texto = match.group(0).replace('Z', '+00:00')
        try:
            momento = datetime.fromisoformat(texto)
        except ValueError:
            return match.group(0)
        if timezone.is_naive(momento):
            momento = momento.replace(tzinfo=UTC)
        return timezone.localtime(momento).strftime('%d/%m/%Y %H:%M')

    return _ISO_DATETIME.sub(_reemplazo, str(value))


@register.filter(name='remove_images_and_special_chars')
def remove_images_and_special_chars(value):
    if not value:
        return ''
    value = re.sub(r'<img[^>]*>', '', value)
    value = re.sub(r'&nbsp;', ' ', value)
    return value


@register.filter(name='payment_method_icon')
def payment_method_icon(method):
    """Map payment method value to Tabler icon class."""
    mapping = {
        'qr': 'ti-qrcode',
        'transfer': 'ti-building-bank',
        'presencial': 'ti-building-store',
    }
    return mapping.get(method, 'ti-credit-card')


@register.filter
def get_item(dictionary, key):
    if dictionary is None:
        return None
    if isinstance(dictionary, dict):
        return dictionary.get(key)
    try:
        return dictionary[key]
    except Exception:
        return None


ALLOWED_TAGS = {
    'b': [],
    'strong': [],
    'i': [],
    'em': [],
    'p': [],
    'br': [],
    'ul': [],
    'ol': [],
    'li': [],
    'a': ['href'],
}

# El filtro escapa TODO primero; estas formas buscan las tags permitidas ya
# escapadas (escape() convierte `<` en `&lt;`, `>` en `&gt;` y `"` en `&quot;`)
# y las restaura como HTML real. El resto permanece escapado.
TAG_RE = re.compile(r'&lt;(/?)([a-zA-Z][a-zA-Z0-9]*)((?:\s+[a-zA-Z-]+=&quot;[^&]*&quot;)*)\s*&gt;')
ATTR_RE = re.compile(r'\s+([a-zA-Z-]+)=&quot;([^&]*)&quot;')


@register.filter
def sanitize_html(value):
    if not value:
        return value
    if isinstance(value, SafeData):
        value = str(value)
    escaped = escape(value)

    def replace_tag(m):
        closing, tag_name, attrs_str = m.group(1), m.group(2).lower(), m.group(3) or ''
        if tag_name not in ALLOWED_TAGS:
            return m.group(0)
        if closing:
            return f'</{tag_name}>'
        safe_attrs = ''
        for attr_match in ATTR_RE.finditer(attrs_str):
            attr_name, attr_val = attr_match.group(1).lower(), attr_match.group(2)
            if attr_name in ALLOWED_TAGS[tag_name]:
                safe_attrs += f' {attr_name}="{attr_val}"'
        return f'<{tag_name}{safe_attrs}>'

    result = TAG_RE.sub(replace_tag, escaped)
    return mark_safe(result)  # nosec B703


_HTML_TAG_RE = re.compile(r'<[a-zA-Z][^>]*>')


@register.filter
def richtext(value):
    """Render dashboard-edited rich content as sanitized HTML."""
    if not value:
        return ''
    from django.utils.html import escape, linebreaks

    from apps.core.sanitize import sanitize_html as sanitize_rich_html

    text = str(value)
    if not _HTML_TAG_RE.search(text):
        link_re = re.compile(r'\[([^\]]+)\]\(([^)]+)\)')

        def render_inline(raw):
            parts = []
            last = 0
            for m in link_re.finditer(raw):
                parts.append(escape(raw[last : m.start()]))
                label = escape(m.group(1))
                href = escape(m.group(2).strip(), quote=True)
                parts.append(f'<a href="{href}">{label}</a>')
                last = m.end()
            parts.append(escape(raw[last:]))
            return ''.join(parts)

        lines = [line.strip() for line in text.replace('\r\n', '\n').split('\n') if line.strip()]
        label_lines = []
        for line in lines:
            if ':' in line:
                label, rest = line.split(':', 1)
                label = label.strip()
                rest = rest.strip()
                if label and rest and len(label) <= 60 and not link_re.search(label):
                    label_lines.append(
                        f'<p><strong>{escape(label)}:</strong> {render_inline(rest)}</p>'
                    )
                    continue
            label_lines.append(f'<p>{render_inline(line)}</p>')
        text = ''.join(label_lines) if label_lines else linebreaks(text)
    return mark_safe(sanitize_rich_html(text))  # nosec B703
