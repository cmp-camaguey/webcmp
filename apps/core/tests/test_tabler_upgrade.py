"""Tabler 1.8.4 vendor contracts (tabler-core-vendor + tema auto).

Contracts the vendored assets must satisfy:
- AUTO-THEME-DEFAULT: layouts no longer hardcode ``data-bs-theme="light"``.
  The vendored upstream ``tabler-theme.min.js`` defaults to ``theme: "auto"``,
  resolves light/dark with ``prefers-color-scheme`` and follows OS changes
  through ``matchMedia``. The server-side model theme (base/font/primary/
  radius) is still injected before first paint and re-applied on load.
- CACHE-BUSTING: the core Tabler assets are cache-busted with ``?v=184``.
- NO-CDN-NO-BUILD: no cdn.jsdelivr.net / unpkg.com reference in templates or
  in the vendored Tabler assets.
- UMD-EXPOSURE-CONTRACT: maps.js builds its toast through the
  ``(window.tabler && window.tabler.bootstrap) || window.bootstrap`` fallback
  and uses Tabler webfont icons (``ti ti-*``), never FontAwesome (``fas fa-*``).
"""

from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.core.models import SiteConfiguration

BASE_DIR = Path(settings.BASE_DIR)

# ?v=184 cache busting on the vendored Tabler assets referenced by head.html
# and scripts.html.
VENDORED_CACHE_BUSTED_LINKS = [
    'dist/css/tabler.min.css?v=184',
    'dist/css/tabler-marketing.min.css?v=184',
    'dist/css/tabler-themes.min.css?v=184',
    'dist/css/tabler-icons.min.css?v=184',
    'dist/css/tabler-socials.min.css?v=184',
    'dist/js/tabler-theme.min.js?v=184',
    'dist/js/tabler.min.js?v=184',
]

# La misma lista, pero para aserciones sobre el TEXTO DEL ARCHIVO. No se puede
# buscar `path?v=184` como substring contiguo: el `{% static %}` ya no lleva el
# `''`: eso era lo roto, porque `{% static '' %}` devuelve solo el prefijo de
# STATIC_URL y no pasa por el manifest de WhiteNoise, con lo que en produccion
# los assets se piden por su nombre sin hash y no existen: asi que entre la
# ruta y la query queda el cierre del tag.
#
# Lo que el contrato exige de verdad es que el cache-buster siga UNIDO a la
# ruta correcta, no que la ruta y la query sean adyacentes. Por eso se busca el
# cierre del tag en medio: si alguien saca el `?v=184` o lo mueve a otro link,
# esto falla.
VENDORED_CACHE_BUSTED_LINKS_IN_SOURCE = [
    "dist/css/tabler.min.css' %}?v=184",
    "dist/css/tabler-marketing.min.css' %}?v=184",
    "dist/css/tabler-themes.min.css' %}?v=184",
    "dist/css/tabler-icons.min.css' %}?v=184",
    "dist/css/tabler-socials.min.css' %}?v=184",
    "dist/js/tabler-theme.min.js' %}?v=184",
    "dist/js/tabler.min.js' %}?v=184",
]

TABLER_ASSETS = [
    'static/dist/css/tabler.min.css',
    'static/dist/css/tabler-marketing.min.css',
    'static/dist/css/tabler-themes.min.css',
    'static/dist/css/tabler-socials.min.css',
    'static/dist/js/tabler.min.js',
    'static/dist/js/tabler-theme.min.js',
]


def _html_tag(page):
    """Return only the opening <html ...> tag of a rendered page."""
    return '<html' + page.split('<html', 1)[1].split('>', 1)[0] + '>'


class Tabler184UpgradeRenderTests(TestCase):
    """Rendered HTML leaves theme to auto and carries cache-busted links."""

    @classmethod
    def setUpTestData(cls):
        SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})
        cls.user = User.objects.create_superuser(
            'tabler_admin',
            'tabler_admin@example.com',
            'password',
            first_name='Tabler',
            last_name='Admin',
        )

    def test_home_page_renders_auto_theme_default(self):
        response = self.client.get(reverse('home:index'))
        self.assertEqual(response.status_code, 200)
        html_tag = _html_tag(response.content.decode())
        self.assertIn('<html lang="es"', html_tag)
        self.assertNotIn('data-bs-theme', html_tag)

    def test_dashboard_renders_auto_theme_default(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard:index'), follow=True)
        self.assertEqual(response.status_code, 200)
        html_tag = _html_tag(response.content.decode())
        self.assertIn('<html lang="es"', html_tag)
        self.assertIn('data-bs-navbar-position="vertical"', html_tag)
        self.assertNotIn('data-bs-theme', html_tag)

    def test_home_page_cache_busts_all_swapped_assets(self):
        response = self.client.get(reverse('home:index'))
        self.assertEqual(response.status_code, 200)
        for link in VENDORED_CACHE_BUSTED_LINKS:
            self.assertContains(response, link, msg_prefix=link)

    def test_home_page_injects_model_theme_config_server_side(self):
        # THEME-BASE-APPLIED: the pre-paint inline model block carries the
        # SiteConfiguration values rendered server-side (theme_base/font/radius/
        # primary), so data-bs-theme-base/--tblr-primary come from the model on
        # load, not from a documented default. Prove it with non-default values.
        site = SiteConfiguration.objects.first()
        site.theme_base = 'zinc'
        site.theme_font = 'serif'
        site.primary_color = 'red'
        site.save(update_fields=['theme_base', 'theme_font', 'primary_color'])
        response = self.client.get(reverse('home:index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '"theme-base": "zinc"')
        self.assertContains(response, '"theme-font": "serif"')
        self.assertContains(response, '"theme-primary": "red"')


class Tabler184UpgradeFileContractTests(TestCase):
    """Source-level contracts: pre-paint script, layouts, maps.js, CDN absence."""

    @staticmethod
    def _read(rel_path):
        return (BASE_DIR / rel_path).read_text(encoding='utf-8')

    def test_vendored_assets_are_184(self):
        for rel in TABLER_ASSETS:
            content = self._read(rel)
            self.assertIn('1.8.4', content[:600], msg=rel)

    def test_theme_loader_is_upstream_auto_with_matchmedia(self):
        loader = self._read('static/dist/js/tabler-theme.min.js')
        self.assertIn('Tabler v1.8.4', loader)
        self.assertIn('theme:"auto"', loader)
        self.assertIn('(prefers-color-scheme: dark)', loader)
        self.assertIn('matchMedia', loader)
        self.assertIn('addEventListener("change"', loader)
        # The old local patch forced light and removed the auto contract.
        self.assertNotIn('default is light', loader)

    def test_head_html_prepaint_applies_model_without_forcing_theme(self):
        head = self._read('templates/includes/base/head.html')
        self.assertIn('"theme-base": "{{ site_branding.theme_base }}"', head)
        self.assertIn('"theme-font": "{{ site_branding.theme_font }}"', head)
        self.assertIn('"theme-radius": "{{ site_branding.theme_radius }}"', head)
        self.assertIn('"theme-primary": "{{ site_branding.primary_color }}"', head)
        # The light/dark mode is owned by upstream tabler-theme.min.js (auto).
        self.assertNotIn('localStorage.getItem("tabler-theme")', head)
        self.assertNotIn('setAttribute("data-bs-theme", theme)', head)

    def test_head_html_loads_theme_loader_before_first_paint(self):
        head = self._read('templates/includes/base/head.html')
        self.assertIn(VENDORED_CACHE_BUSTED_LINKS_IN_SOURCE[5], head)
        self.assertLess(
            head.index('dist/js/tabler-theme.min.js'),
            head.index('"theme-base":'),
        )

    def test_head_html_cache_busts_five_swapped_css(self):
        head = self._read('templates/includes/base/head.html')
        for link in VENDORED_CACHE_BUSTED_LINKS_IN_SOURCE[:5]:
            self.assertIn(link, head, msg=link)

    def test_scripts_html_cache_busts_swapped_js(self):
        scripts = self._read('templates/includes/base/scripts.html')
        self.assertIn(VENDORED_CACHE_BUSTED_LINKS_IN_SOURCE[6], scripts)

    def test_theme_switcher_include_offers_light_dark_and_auto(self):
        include = self._read('templates/includes/theme_switcher.html')
        self.assertIn('data-theme-toggle', include)
        self.assertIn('?theme=light', include)
        self.assertNotIn(' title=', include)
        self.assertIn('data-bs-original-title=', include)
        for icon in ('ti ti-sun ', 'ti ti-moon ', 'ti ti-sun-moon '):
            self.assertIn(icon, include)

    def test_theme_switcher_is_included_by_all_navbars(self):
        for rel in (
            'templates/includes/dashboard/navbar.html',
            'templates/includes/dashboard/sidebar.html',
            'templates/includes/landing/navbar.html',
            'templates/includes/home/navbar.html',
        ):
            self.assertIn('includes/theme_switcher.html', self._read(rel), msg=rel)

    def test_theme_switcher_script_uses_upstream_storage_contract(self):
        scripts = self._read('templates/includes/base/scripts.html')
        self.assertIn("dist/js/theme-switcher.js' %}?v=3", scripts)
        switcher = self._read('static/dist/js/theme-switcher.js')
        self.assertIn("'tabler-theme'", switcher)
        self.assertIn('(prefers-color-scheme: dark)', switcher)
        self.assertIn("'auto'", switcher)
        self.assertIn("setAttribute('data-bs-theme'", switcher)
        self.assertIn("setAttribute('data-bs-original-title'", switcher)
        self.assertNotIn("setAttribute('title'", switcher)
        self.assertIn("['light', 'dark', 'auto']", switcher)

    def test_theme_switcher_hides_tooltip_on_click(self):
        # El tooltip se ancla al foco: si no se oculta en el clic, el enlace
        # conserva el foco y el tooltip queda abierto tras cambiar de tema.
        switcher = self._read('static/dist/js/theme-switcher.js')
        self.assertIn('Tooltip.getInstance(toggle)', switcher)
        self.assertIn('tooltip.hide()', switcher)
        self.assertIn('tooltip.disable()', switcher)
        self.assertIn('tooltip.enable()', switcher)
        self.assertIn('hideTooltip(toggle)', switcher)

    def test_layouts_leave_theme_to_auto_default(self):
        for layout in ('templates/layouts/base.html', 'templates/layouts/base-auth.html'):
            content = self._read(layout)
            self.assertIn('lang="es"', content)
            self.assertNotIn('data-bs-theme="light"', content)

    def test_dashboard_layout_declares_vertical_navbar_position(self):
        # Tabler 1.8.4 hides .navbar-vertical when .page contains a horizontal
        # navbar and <html> lacks data-bs-navbar-position="vertical". The CMP
        # dashboard keeps BOTH navbars, so the vertical position is the default
        # declared by base.html; the public home layout blanks the block.
        base = self._read('templates/layouts/base.html')
        self.assertIn('data-bs-navbar-position="vertical"', base)
        self.assertIn(
            '{% block html_attrs %}{% endblock %}', self._read('templates/layouts/home.html')
        )

    def test_layouts_header_comment_bumped_to_184(self):
        for layout in ('templates/layouts/base.html', 'templates/layouts/base-auth.html'):
            self.assertIn('@version 1.8.4', self._read(layout))

    def test_button_light_variants_follow_primary_color(self):
        # Los botones de accion sin icono derivan del color primario elegido en
        # SiteConfiguration: ninguno conserva un color -lt fijo con matiz propio
        # (azure, green, orange, yellow, red, blue). Las acciones principales
        # usan bg-primary-lt (Tabler 1.8.4 lo calcula desde --tblr-primary) y
        # Cancelar usa bg-secondary-lt, el mismo estilo suave en tono neutro.
        # Los iconos de accion de fila (btn-icon) conservan su color semantico
        # suave: naranja editar, rojo eliminar, azul ver/descargar, verde
        # aprobar. Badges, avatares, tarjetas y alertas conservan sus colores
        # semanticos.
        import re

        tag_re = re.compile(r'<[a-zA-Z][^>]*?>', re.S)
        class_re = re.compile(r'class\s*=\s*(["\'])(.*?)\1', re.S)
        light_re = re.compile(r'\bbg-([a-z]+)-lt\b')
        allowed_light = {'bg-primary-lt', 'bg-secondary-lt'}

        scanned_tags = 0
        for root in (BASE_DIR / 'templates', BASE_DIR / 'apps'):
            for path in root.rglob('*.html'):
                content = path.read_text(encoding='utf-8', errors='ignore')
                for match in tag_re.finditer(content):
                    tag = match.group(0)
                    class_match = class_re.search(tag)
                    if not class_match:
                        continue
                    tokens = class_match.group(2).split()
                    if 'btn' not in tokens:
                        continue
                    scanned_tags += 1
                    if 'btn-icon' in tokens:
                        continue
                    bad = [
                        token
                        for token in tokens
                        if light_re.fullmatch(token) and token not in allowed_light
                    ]
                    if bad:
                        self.fail(f'{path}: botón con color fijo {bad}: {tag[:160]}')
        self.assertGreater(scanned_tags, 50)

        # Botones generados por JS (p. ej. filas de respaldos): las clases
        # pasadas a makeIconButton tampoco llevan colores -lt fijos.
        js_files = [
            path
            for path in (BASE_DIR / 'static' / 'dist' / 'js').glob('*.js')
            if not path.name.endswith('.min.js')
        ]
        btn_string_re = re.compile(r"['\"]([^'\"\n]*\bbtn(?:-[a-z]+)?\b[^'\"\n]*)['\"]")
        for path in js_files:
            content = path.read_text(encoding='utf-8', errors='ignore')
            for string_match in btn_string_re.finditer(content):
                tokens = string_match.group(1).split()
                bad = [
                    token
                    for token in tokens
                    if light_re.fullmatch(token) and token not in allowed_light
                ]
                if bad:
                    self.fail(f'{path}: botón JS con color fijo {bad}')

    def test_buttons_follow_semantic_taxonomy(self):
        # El estilo transparente `bg-primary-lt` es solo para acciones
        # principales. Cancelar/Volver/Cerrar/Limpiar no lo usan, y las
        # acciones destructivas usan danger (o warning para desactivar).
        import re

        element_re = re.compile(r'<(a|button)\b([^>]*)>(.*?)</\1>', re.S | re.I)
        class_re = re.compile(r'class\s*=\s*(["\'])(.*?)\1', re.S)
        text_re = re.compile(r'<[^>]+>')
        neutral_re = re.compile(r'\b(cancelar|volver|cerrar|limpiar)\b', re.I)
        destructive_re = re.compile(r'\b(eliminar|anular|borrar|desactivar)\b', re.I)
        danger_tone = (
            'btn-danger',
            'btn-warning',
            'btn-outline-danger',
            'btn-ghost-danger',
            'bg-red-lt',
        )

        scanned = 0
        for root in (BASE_DIR / 'templates', BASE_DIR / 'apps'):
            for path in root.rglob('*.html'):
                if 'emails' in path.parts:
                    continue
                content = path.read_text(encoding='utf-8', errors='ignore')
                for match in element_re.finditer(content):
                    attrs, inner = match.group(2), match.group(3)
                    class_match = class_re.search(attrs)
                    if not class_match:
                        continue
                    tokens = class_match.group(2).split()
                    if 'btn' not in tokens:
                        continue
                    scanned += 1
                    text = ' '.join(text_re.sub(' ', inner).split())
                    lower = text.lower()
                    location = f'{path}: {text[:60]}'
                    if neutral_re.search(text) and not destructive_re.search(text):
                        self.assertNotIn(
                            'bg-primary-lt', tokens, msg=f'accion neutra primaria: {location}'
                        )
                    if destructive_re.search(text) and 'mantenimiento' not in lower:
                        self.assertNotIn(
                            'bg-primary-lt', tokens, msg=f'accion destructiva primaria: {location}'
                        )
                        self.assertTrue(
                            any(tone in attrs for tone in danger_tone),
                            msg=f'accion destructiva sin tono danger/warning: {location}',
                        )
                    if any(icon in inner for icon in ('ti-trash', 'ti-trash-x', 'ti-ban')):
                        self.assertNotIn(
                            'bg-primary-lt', tokens, msg=f'icono destructivo primario: {location}'
                        )
                        self.assertTrue(
                            any(tone in attrs for tone in danger_tone),
                            msg=f'icono destructivo sin tono danger/warning: {location}',
                        )
        self.assertGreater(scanned, 100)

    def test_cancel_buttons_use_soft_secondary_tone(self):
        # Cancelar es una accion neutra del mismo grupo que el boton
        # principal: comparte su estilo suave (`bg-secondary-lt`) para leerse
        # como par, con un tono distinto que lo distingue. En los pies de modal
        # conserva el enlace alineado a la izquierda.
        import re

        element_re = re.compile(r'<(a|button)\b([^>]*)>(.*?)</\1>', re.S | re.I)
        class_re = re.compile(r'class\s*=\s*(["\'])(.*?)\1', re.S)
        text_re = re.compile(r'<[^>]+>')

        scanned = 0
        for root in (BASE_DIR / 'templates', BASE_DIR / 'apps'):
            for path in root.rglob('*.html'):
                if 'emails' in path.parts:
                    continue
                content = path.read_text(encoding='utf-8', errors='ignore')
                for match in element_re.finditer(content):
                    attrs, inner = match.group(2), match.group(3)
                    class_match = class_re.search(attrs)
                    if not class_match:
                        continue
                    tokens = class_match.group(2).split()
                    if 'btn' not in tokens:
                        continue
                    text = ' '.join(text_re.sub(' ', inner).split())
                    if text.lower() != 'cancelar':
                        continue
                    scanned += 1
                    location = f'{path}: {match.group(0)[:120]}'
                    if 'btn-link' in tokens:
                        self.assertIn(
                            'me-auto', tokens, msg=f'Cancelar de modal sin me-auto: {location}'
                        )
                        continue
                    self.assertIn(
                        'bg-secondary-lt', tokens, msg=f'Cancelar sin tono suave: {location}'
                    )
                    self.assertNotIn('bg-primary-lt', tokens, msg=f'Cancelar primario: {location}')
                    self.assertNotIn(
                        'btn-outline-secondary', tokens, msg=f'Cancelar con contorno: {location}'
                    )
        self.assertGreater(scanned, 10)

    def test_tooltip_elements_do_not_carry_native_title(self):
        # El `title` nativo se suma al tooltip de Bootstrap y el navegador
        # muestra dos burbujas. El texto del tooltip vive solo en
        # `data-bs-original-title` (o `aria-label` cuando lo inicia un script).
        import re

        tag_re = re.compile(r'<[a-zA-Z][^>]*?>', re.S)
        tooltip_re = re.compile(r'data-(?:bs|tblr)-toggle=["\']tooltip["\']')
        title_re = re.compile(r'(?<![\w-])title\s*=')
        scanned = 0
        for root in (BASE_DIR / 'templates', BASE_DIR / 'apps'):
            for path in root.rglob('*.html'):
                scanned += 1
                content = path.read_text(encoding='utf-8', errors='ignore')
                for match in tag_re.finditer(content):
                    tag = match.group(0)
                    if tooltip_re.search(tag) and title_re.search(tag):
                        self.fail(f'{path}: tooltip con title nativo: {tag[:160]}')
        self.assertGreater(scanned, 50)

    def test_tabler_illustrations_are_inline_and_recolorable(self):
        # Las ilustraciones gratuitas de Tabler se inlinean para que hereden
        # --tblr-primary y respondan a data-bs-theme. El SVG no depende de
        # prefers-color-scheme: el tema lo decide la página.
        from django.template import Context, Template

        for name in ('not-found', '500', 'boy-with-key', 'boy-girl'):
            path = BASE_DIR / 'static' / 'dist' / 'img' / 'illustrations' / f'{name}.svg'
            content = path.read_text(encoding='utf-8')
            self.assertIn('var(--tblr-primary', content, msg=name)
            self.assertNotIn('prefers-color-scheme', content, msg=name)

        html = Template(
            '{% load illustrations %}{% illustration "boy-girl" class="img-fluid w-50" %}'
        ).render(Context())
        self.assertIn('<svg class="tabler-illustration img-fluid w-50"', html)
        self.assertIn('aria-hidden="true"', html)
        self.assertIn('var(--tblr-primary', html)

        for rel in (
            'templates/layouts/404.html',
            'templates/layouts/500.html',
            'apps/user_auth/templates/pages/user_auth/password/reset_confirm.html',
            'apps/commercial/templates/pages/commercial/subscription/confirm_delete.html',
        ):
            self.assertIn('illustration', self._read(rel), msg=rel)

    def test_maps_js_uses_tabler_bootstrap_fallback(self):
        maps = self._read('static/dist/js/maps.js')
        self.assertIn('(window.tabler && window.tabler.bootstrap) || window.bootstrap', maps)
        self.assertIn('new Bootstrap.Toast(', maps)
        self.assertNotIn('new bootstrap.Toast(', maps)

    def test_maps_js_toast_uses_tabler_webfont_icons(self):
        maps = self._read('static/dist/js/maps.js')
        for icon in ('ti ti-circle-check', 'ti ti-alert-triangle', 'ti ti-info-circle'):
            self.assertIn(icon, maps, msg=icon)
        self.assertNotRegex(maps, r'fas\s+fa-')

    def test_no_cdn_references_in_templates(self):
        scanned = 0
        for path in (BASE_DIR / 'templates').rglob('*'):
            if not path.is_file() or path.suffix not in {'.html', '.js', '.css', '.txt', '.svg'}:
                continue
            scanned += 1
            content = path.read_text(encoding='utf-8', errors='ignore')
            self.assertNotIn('cdn.jsdelivr.net', content, msg=str(path))
            self.assertNotIn('unpkg.com', content, msg=str(path))
        # Prove the loop really walked the tree (ghost-loop guard).
        self.assertGreater(scanned, 50)

    def test_no_cdn_references_in_vendored_tabler_assets(self):
        for rel in TABLER_ASSETS:
            content = self._read(rel)
            self.assertNotIn('cdn.jsdelivr.net', content, msg=rel)
            self.assertNotIn('unpkg.com', content, msg=rel)

    def test_webfont_icons_scaled_via_icon_size_variable_not_font_size(self):
        # Tabler .icon uses display:inline-block with a fixed
        # width/height box driven by --tblr-icon-size (default 1.25rem). An
        # inline `font-size` on the glyph grows it beyond that box, so the
        # icon overflows its card/footer/empty-state container (dashboard KPI
        # cards, comercial cards, footer social icons, pdf avatar placeholder,
        # toast/station icons built in project JS).
        # Scale the icon the canonical way: --tblr-icon-size: <size>.
        import re

        scanned = 0
        roots = (
            (BASE_DIR / 'templates', {'.html'}),
            (BASE_DIR / 'apps', {'.html'}),
            (BASE_DIR / 'static' / 'dist' / 'js', {'.js'}),
        )
        for root, suffixes in roots:
            for path in root.rglob('*'):
                if not path.is_file() or path.suffix not in suffixes:
                    continue
                if path.name.endswith('.min.js'):
                    continue
                scanned += 1
                content = path.read_text(encoding='utf-8', errors='ignore')
                if re.search(r'class="icon ti.{0,120}?font-size:', content, re.DOTALL):
                    self.fail(f'{path}: webfont icon scaled with inline font-size')
        self.assertGreater(scanned, 20)
