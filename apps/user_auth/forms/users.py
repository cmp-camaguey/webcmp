from django import forms
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.commercial.models import Customer, ServiceSubscription
from apps.core.validators import validate_account, validate_nit, validate_phones, validate_reeup
from apps.meteo.models import Station
from apps.meteo.station_roles import (
    ROLE_ORDER,
    ensure_station_groups,
    parse_group_name,
)
from apps.user_auth import scopes
from apps.user_auth.models import ModuleGrant, Profile, StationGrant
from apps.user_auth.roles import LEVELS, MODULES

NO_ACCESS = ''
NO_ACCESS_LABEL = 'Sin acceso'


def module_field_name(module: str) -> str:
    """Nombre del radio que elige el nivel de un módulo."""
    return f'module_{module}'


def _module_of_group_name(name: str) -> tuple[str, str] | None:
    """``(módulo, nivel)`` de un grupo de módulo, o ``None`` si no lo es."""
    for module in MODULES:
        prefix = f'{module} - '
        if not name.startswith(prefix):
            continue
        level = name[len(prefix) :]
        if level in LEVELS:
            return module, level
        return None
    return None


def _highest_group(entries, selected_pks):
    """El grupo de mayor nivel entre los seleccionados de un módulo."""
    chosen = None
    for group, level in entries:
        if str(group.pk) not in selected_pks:
            continue
        if chosen is None or LEVELS.index(level) > LEVELS.index(chosen[1]):
            chosen = (group, level)
    return chosen


class UserForm(UserCreationForm):
    """Alta de credenciales. Los permisos se asignan en el paso de edición."""

    class Meta:
        model = User
        fields = ['username']

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor


class UserUpdateForm(UserChangeForm):
    password = forms.CharField(widget=forms.PasswordInput(), required=False)
    newsletter = forms.BooleanField(
        required=False,
        label='Recibe novedades por correo',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    station = forms.ModelChoiceField(
        queryset=Station.objects.none(),
        required=False,
        label='Estación',
        empty_label='Sin estación',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    station_role = forms.ChoiceField(
        choices=(),
        required=False,
        label='Rol en la estación',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = User
        fields = [
            'username',
            'first_name',
            'last_name',
            'email',
            'is_staff',
            'is_active',
            'is_superuser',
        ]

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.out_of_scope_groups = Group.objects.none()
        self.other_groups = []
        self.preserved_station_groups = []
        self.multiple_stations = {}
        self.can_edit_station = False
        self.station_locked = False
        self.module_groups = set()
        self.module_sections = []

        assignable_names = scopes.assignable_module_group_names(actor) if actor else set()
        assignable = list(Group.objects.filter(name__in=assignable_names).order_by('name'))
        if self.instance.pk:
            selected_pks = {str(pk) for pk in self.instance.groups.values_list('pk', flat=True)}
        else:
            selected_pks = set()
        self._build_module_fields(assignable, selected_pks)
        self._configure_station_fields()

        if actor is None or not self.instance.pk:
            return

        module_names = scopes.module_group_names()
        self.out_of_scope_groups = self.instance.groups.filter(name__in=module_names).exclude(
            pk__in=[group.pk for group in assignable]
        )
        self.other_groups = [
            group
            for group in self.instance.groups.all()
            if group.name not in module_names and parse_group_name(group.name) is None
        ]
        self.preserved_station_groups = [
            group for group in self.instance.groups.all() if parse_group_name(group.name)
        ]

        if not scopes.can_manage_profile(actor, self.instance):
            # Sin control total del alcance no se toca el perfil ni is_active:
            # cambiar el email habilita la toma de cuenta por reset de contraseña.
            for name in ('username', 'first_name', 'last_name', 'email', 'is_active'):
                if name in self.fields:
                    self.fields[name].disabled = True

        if self.instance.pk:
            profile, _ = Profile.objects.get_or_create(user=self.instance)
            self.fields['newsletter'].initial = profile.newsletter

    def _build_module_fields(self, groups, selected_pks):
        """Declara un radio por módulo, con un solo nivel elegible.

        Los niveles son acumulativos: ``Editar`` incluye ``Ver`` y ``Gestionar``
        incluye ambos, así que marcar varios no suma permisos. El radio expresa
        el dominio real y evita combinaciones que el guardado después colapsa.
        Se arma desde la lista de grupos y no desde un campo enlazado para no
        disparar ``full_clean()`` durante ``__init__``.
        """
        by_module: dict[str, list] = {}
        for group in groups:
            parsed = _module_of_group_name(group.name)
            if parsed is None:
                continue
            module, level = parsed
            by_module.setdefault(module, []).append((group, level))

        for module in MODULES:
            entries = by_module.get(module)
            if not entries:
                continue
            entries.sort(key=lambda item: LEVELS.index(item[1]))

            field_name = module_field_name(module)
            choices = [(NO_ACCESS, NO_ACCESS_LABEL)]
            choices += [(str(group.pk), level) for group, level in entries]

            if self.is_bound:
                selected_value = self.data.get(self.add_prefix(field_name)) or NO_ACCESS
                if selected_value not in {value for value, _ in choices}:
                    selected_value = NO_ACCESS
            else:
                chosen = _highest_group(entries, selected_pks)
                selected_value = str(chosen[0].pk) if chosen else NO_ACCESS

            self.fields[field_name] = forms.ChoiceField(
                choices=choices,
                required=False,
                widget=forms.RadioSelect,
                label=module,
            )
            self.module_sections.append(
                {
                    'module': module,
                    'field_name': field_name,
                    'options': [
                        {
                            'value': value,
                            'label': label,
                            'selected': value == selected_value,
                        }
                        for value, label in choices
                    ],
                }
            )

    def _configure_station_fields(self):
        actor = self.actor
        current = scopes.station_grants(self.instance) if self.instance.pk else {}
        if len(current) > 1:
            self.multiple_stations = current

        is_admin = bool(actor and actor.is_superuser)
        allowed_numbers = scopes.delegable_station_numbers(actor) if actor else set()
        self.fields['station'].queryset = Station.objects.filter(
            number__in=allowed_numbers
        ).order_by('number')

        if not actor or not self.instance.pk:
            self.can_edit_station = False
        elif is_admin:
            self.can_edit_station = True
        elif len(current) > 1:
            # El dato está inconsistente: solo el superusuario lo resuelve.
            self.can_edit_station = False
        elif current:
            # Un jefe conserva al miembro en su estación y puede cambiarle el
            # rol, pero moverlo de estación es una decisión del superusuario.
            numbers_ok = set(current) <= allowed_numbers
            roles_ok = all(
                role in scopes.delegable_station_roles(actor, number)
                for number, roles in current.items()
                for role in roles
            )
            self.can_edit_station = numbers_ok and roles_ok
            self.station_locked = self.can_edit_station
        else:
            self.can_edit_station = scopes.can_assign_station(actor, self.instance)

        if not self.can_edit_station:
            self.fields['station'].disabled = True
            self.fields['station_role'].disabled = True
        elif self.station_locked:
            self.fields['station'].disabled = True

        if is_admin:
            roles = list(ROLE_ORDER)
        elif allowed_numbers:
            available = {
                role
                for number in allowed_numbers
                for role in scopes.delegable_station_roles(actor, number)
            }
            roles = [role for role in ROLE_ORDER if role in available]
        else:
            roles = []
        self.fields['station_role'].choices = [('', '—')] + [(role, role) for role in roles]

        if len(current) == 1:
            number, roles_in_station = next(iter(current.items()))
            station = Station.objects.filter(number=number).first()
            if station is not None and (station.number in allowed_numbers or is_admin):
                self.initial['station'] = station.pk
                rank = {role: index for index, role in enumerate(ROLE_ORDER)}
                current_role = max(roles_in_station, key=lambda role: rank.get(role, -1))
                if current_role in {role for role, _ in self.fields['station_role'].choices[1:]}:
                    self.initial['station_role'] = current_role

    def clean(self):
        cleaned = super().clean()
        if self.actor is not None and not scopes.can_manage_profile(self.actor, self.instance):
            # Los campos protegidos se deshabilitan en ``__init__`` y Django los
            # vuelve a leer desde el initial. Reafirmarlos acá cierra el paso a
            # cualquier ``full_clean()`` adelantado: el correo habilita el reset
            # de contraseña y no puede quedar en manos de un manager parcial.
            protected = {
                'username': self.instance.username,
                'first_name': self.instance.first_name,
                'last_name': self.instance.last_name,
                'email': self.instance.email,
                'is_active': self.instance.is_active,
            }
            for name, value in protected.items():
                if name in self.fields and name in cleaned:
                    cleaned[name] = value

        # Los radios se consolidan en grupos de Django: el resto del formulario
        # (grants, alcance ajeno, estación) trabaja sobre membresías y no sobre
        # el nombre del campo.
        self.module_groups = set()
        for section in self.module_sections:
            value = cleaned.get(section['field_name']) or NO_ACCESS
            if value != NO_ACCESS:
                self.module_groups.add(Group.objects.get(pk=value))

        if not self.can_edit_station:
            return cleaned

        station = cleaned.get('station')
        role = cleaned.get('station_role')

        if station and not role:
            self.add_error('station_role', 'Seleccione un rol para la estación.')
        if role and not station:
            self.add_error('station', 'Seleccione la estación del rol.')
        if station and role:
            if role not in scopes.delegable_station_roles(self.actor, station.number):
                self.add_error('station_role', 'No puede otorgar ese rol en esa estación.')
            if station.number not in scopes.delegable_station_numbers(self.actor):
                self.add_error('station', 'No puede asignar esa estación.')
        if self.multiple_stations and not station:
            self.add_error(
                'station',
                'El usuario pertenece a más de una estación; elija una sola para corregirlo.',
            )
        return cleaned

    def planned_station_groups(self):
        """Grupo de estación que quedará tras guardar."""
        if not self.instance.pk:
            return set()
        if not self.can_edit_station:
            return set(self.preserved_station_groups)

        station = self.cleaned_data.get('station')
        role = self.cleaned_data.get('station_role')
        if not station or not role:
            return set()
        return {ensure_station_groups(station)[role]}

    def planned_groups(self):
        """Membresías finales: módulos enviados + lo ajeno preservado + estación."""
        groups = set(self.module_groups)
        groups.update(self.out_of_scope_groups)
        groups.update(self.other_groups)
        groups.update(self.planned_station_groups())
        return groups

    def _sync_module_grants(self, user, now):
        """Alinea los ``ModuleGrant`` de los módulos que el actor administra.

        Los grants y los grupos describen el mismo acceso: si el formulario
        cambiara solo la membresía, un grant migrado seguiría entregando
        permisos que el actor acaba de quitar. Los módulos fuera del alcance del
        actor no se tocan.
        """
        if self.actor is None:
            return

        controlled = (
            set(MODULES) if self.actor.is_superuser else scopes.delegable_modules(self.actor)
        )
        selected: dict[str, str] = {}
        for group in self.planned_groups():
            parsed = _module_of_group_name(group.name)
            if parsed is None:
                continue
            module, level = parsed
            if module not in controlled:
                continue
            current = selected.get(module)
            if current is None or LEVELS.index(level) > LEVELS.index(current):
                selected[module] = level

        for module in controlled:
            active = ModuleGrant.objects.filter(
                grantee=user, module=module, revoked_at__isnull=True
            )
            level = selected.get(module)
            if level is None:
                active.update(revoked_at=now)
                continue

            grant = active.first()
            if grant is None:
                ModuleGrant.objects.create(
                    grantee=user, module=module, level=level, granted_by=self.actor
                )
                continue

            changed = False
            if grant.level != level:
                grant.level = level
                changed = True
            if grant.granted_by_id != self.actor.pk:
                grant.granted_by = self.actor
                changed = True
            if changed:
                grant.save(update_fields=['level', 'granted_by'])
            active.exclude(pk=grant.pk).update(revoked_at=now)

    def _sync_station_grant(self, user, now):
        """Deja un único ``StationGrant`` activo, o ninguno si no hay estación."""
        if not self.can_edit_station:
            return

        station = self.cleaned_data.get('station')
        role = self.cleaned_data.get('station_role')
        active = StationGrant.objects.filter(grantee=user, revoked_at__isnull=True)

        if not station or not role:
            active.update(revoked_at=now)
            return

        grant = active.first()
        if grant is not None and grant.station_id == station.pk and grant.role == role:
            if grant.granted_by_id != self.actor.pk:
                grant.granted_by = self.actor
                grant.save(update_fields=['granted_by'])
            active.exclude(pk=grant.pk).update(revoked_at=now)
            return

        active.update(revoked_at=now)
        StationGrant.objects.create(grantee=user, station=station, role=role, granted_by=self.actor)

    def save(self, commit=True):
        user = super().save(commit=False)
        newsletter = self.cleaned_data.get('newsletter', False)
        if commit:
            user.save()
            # `set()` reemplaza todas las membresías. `planned_groups` reinyecta
            # los grupos fuera del alcance del actor y los que no son de rol
            # (``Clientes``), para no borrar trabajo ajeno.
            user.groups.set(self.planned_groups())

            now = timezone.now()
            self._sync_module_grants(user, now)
            self._sync_station_grant(user, now)

            profile, _ = Profile.objects.get_or_create(user=user)
            profile.newsletter = newsletter
            profile.save()
        return user


class CustomerSignUpForm(UserCreationForm):
    first_name = forms.CharField(
        max_length=30,
        required=True,
        label='Nombre',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Juan'}),
    )
    last_name = forms.CharField(
        max_length=30,
        required=True,
        label='Apellido',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Pérez'}),
    )
    phone = forms.CharField(
        max_length=100,
        required=True,
        label='Teléfonos',
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': '51234567, 32270000'}
        ),
    )
    email = forms.EmailField(
        required=True,
        label='Correo electrónico',
        widget=forms.EmailInput(
            attrs={'class': 'form-control', 'placeholder': 'ejemplo@empresa.com'}
        ),
    )
    client_type = forms.ChoiceField(
        choices=Customer.ClientType.choices,
        initial=Customer.ClientType.JURIDICA,
        required=True,
        label='Tipo de Cliente',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    company_name = forms.CharField(
        max_length=100,
        required=False,
        label='Nombre de la Empresa o Razón Social',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Mi Empresa S.A.'}),
    )
    reeup = forms.CharField(
        max_length=12,
        required=False,
        label='REEUP',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '211.0.6749'}),
    )
    nit = forms.CharField(
        max_length=11,
        required=False,
        label='NIT',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '12345678901'}),
    )
    account = forms.CharField(
        max_length=16,
        required=True,
        label='Cuenta Bancaria',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '1234567890123456'}),
    )
    agency_bank = forms.CharField(
        max_length=100,
        required=True,
        label='Agencia Bancaria',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'BPA, BFI, etc.'}),
    )
    address = forms.CharField(
        required=True,
        label='Dirección',
        widget=forms.Textarea(
            attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Av. Principal 123'}
        ),
    )
    accept_terms = forms.BooleanField(
        required=True,
        label='Acepto los Términos y Condiciones',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    newsletter = forms.BooleanField(
        required=False,
        label='Deseo recibir novedades por correo electrónico',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2', 'first_name', 'last_name']
        widgets = {
            'username': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'usuario_empresa'}
            ),
            'password1': forms.PasswordInput(
                attrs={'class': 'form-control', 'placeholder': '********'}
            ),
            'password2': forms.PasswordInput(
                attrs={'class': 'form-control', 'placeholder': '********'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['accept_terms'].required = True
        self.fields['account'].required = True
        self.fields['address'].required = True
        self.fields['client_type'].widget.attrs.update({'class': 'form-check-input'})

        client_type = self.initial.get('client_type') or Customer.ClientType.JURIDICA
        if self.data.get('client_type'):
            client_type = self.data['client_type']
        if client_type == Customer.ClientType.JURIDICA:
            self.fields['company_name'].required = True
            self.fields['reeup'].required = True
            self.fields['nit'].required = True

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exists():
            raise ValidationError('Este correo electrónico ya está registrado.')
        return email

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if User.objects.filter(username=username).exists():
            raise ValidationError('Este nombre de usuario ya existe.')
        return username

    def clean_phone(self):
        return validate_phones(self.cleaned_data.get('phone'))

    def clean_reeup(self):
        reeup = self.cleaned_data.get('reeup')
        client_type = self.cleaned_data.get('client_type')
        if client_type == Customer.ClientType.JURIDICA:
            if not reeup:
                raise ValidationError('El REEUP es obligatorio para personas jurídicas.')
            validate_reeup(reeup)
            if Customer.objects.filter(reeup=reeup).exists():
                raise ValidationError('Este código REEUP ya está registrado.')
        return reeup

    def clean_nit(self):
        nit = self.cleaned_data.get('nit')
        client_type = self.cleaned_data.get('client_type')
        if client_type == Customer.ClientType.JURIDICA:
            if not nit:
                raise ValidationError('El NIT es obligatorio para personas jurídicas.')
            validate_nit(nit)
            if Customer.objects.filter(nit=nit).exists():
                raise ValidationError('Este NIT ya está registrado.')
        return nit

    def clean_account(self):
        account = self.cleaned_data.get('account')
        validate_account(account)
        return account

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.is_active = True

        if commit:
            user.save()

            profile, _ = Profile.objects.get_or_create(user=user)
            profile.newsletter = self.cleaned_data.get('newsletter', False)
            profile.save()

            clientes_group, created = Group.objects.get_or_create(name='Clientes')
            if created:
                subscription_content_type = ContentType.objects.get_for_model(ServiceSubscription)
                view_perm = Permission.objects.get(
                    content_type=subscription_content_type, codename='view_subscription'
                )
                clientes_group.permissions.add(view_perm)
            user.groups.add(clientes_group)

            Customer.objects.create(
                user=user,
                client_type=self.cleaned_data['client_type'],
                company_name=self.cleaned_data.get('company_name') or None,
                reeup=self.cleaned_data.get('reeup') or None,
                nit=self.cleaned_data.get('nit') or None,
                account=self.cleaned_data['account'],
                agency_bank=self.cleaned_data.get('agency_bank') or '',
                address=self.cleaned_data['address'],
                phone=self.cleaned_data['phone'],
                accept_terms=self.cleaned_data['accept_terms'],
            )

        return user
