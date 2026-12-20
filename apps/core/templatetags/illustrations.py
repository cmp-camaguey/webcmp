import re
from functools import cache
from pathlib import Path

from django import template
from django.conf import settings
from django.template import TemplateSyntaxError
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

# Free Tabler Illustrations vendored as inline SVG so their colors follow the
# site theme (--tblr-primary / --tblr-illustrations-skin). Only these names
# exist in the repository; anything else is a template error.
_ALLOWED = frozenset({'not-found', '500', 'boy-with-key', 'boy-girl'})
_DIR = Path(settings.BASE_DIR) / 'static' / 'dist' / 'img' / 'illustrations'


@cache
def _load_svg(name: str) -> str:
    return (_DIR / f'{name}.svg').read_text(encoding='utf-8')


@register.simple_tag
def illustration(name: str, **kwargs) -> str:
    """Render a Tabler illustration inline as SVG.

    Accepts ``css_class`` or its HTML-friendly alias ``class``, plus an
    optional integer ``height`` in pixels.
    """
    if name not in _ALLOWED:
        raise TemplateSyntaxError(f'Unknown illustration: {name}')
    css_class = kwargs.pop('css_class', '') or kwargs.pop('class', '')
    height = kwargs.pop('height', None)
    if kwargs:
        raise TemplateSyntaxError(f'Unknown illustration options: {sorted(kwargs)}')
    svg = _load_svg(name)

    classes = 'tabler-illustration'
    if css_class:
        classes = f'{classes} {escape(css_class)}'

    attrs = f'class="{classes}" aria-hidden="true" focusable="false"'
    if height is not None:
        height_px = int(height)
        attrs += f' style="height:{height_px}px;width:auto"'

    rendered = re.sub(r'<svg\s', f'<svg {attrs} ', svg, count=1)
    # attrs escapes css_class and height is an int; svg comes from a vendored file.
    return mark_safe(rendered)  # nosec B703, B308
