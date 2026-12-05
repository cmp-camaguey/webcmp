from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, DELETION
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Value
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView, View

from apps.commercial.models import Customer
from apps.core.utils import log_action
from apps.user_auth import scopes
from apps.user_auth.forms.users import CustomerSignUpForm, UserForm, UserUpdateForm
from apps.user_auth.models import Profile

CLIENTES_GROUP_NAME = 'Clientes'


class DelegatedUserAdminMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Base del admin de usuarios: sesión y alcance, nunca ``auth.*`` directo.

    Cada vista define su ``test_func``; el alcance vive en ``scopes``, que es la
    única interfaz que interpreta grupos y grants. Así un manager delegado sin
    permisos ``auth`` puede entrar y uno con ``auth.view_user`` pero sin alcance
    no puede editar.
    """


class UserListView(DelegatedUserAdminMixin, ListView):
    model = User
    template_name = 'pages/user_auth/users/list.html'

    def test_func(self):
        return scopes.is_user_viewer(self.request.user)

    def get_queryset(self):
        actor = self.request.user
        queryset = User.objects.select_related('profile').prefetch_related('groups')

        # `out_of_scope` decide en la plantilla si se ofrece el borrado: un
        # manager parcial no puede borrar a quien tiene grupos fuera de su
        # alcance, y preguntarlo por fila costaría dos consultas por usuario.
        if scopes.can_view_all_users(actor):
            return queryset.annotate(out_of_scope=Value(0))

        names = scopes.assignable_group_names(actor)
        scope_names = scopes.scope_group_names()
        # El filtro va por subconsulta: mezclar `filter(groups__...)` con un
        # `Count('groups', filter=...)` en el mismo queryset reutiliza el JOIN y
        # el conteo puede salir siempre 0. Solo cuentan los grupos de alcance:
        # un grupo como `Clientes` se conserva pero no bloquea el borrado.
        scoped = User.objects.filter(groups__name__in=names).values('pk')
        # El alta deja al usuario sin alcance: el creador lo sigue viendo para
        # completar el paso de edición. En cuanto recibe un grupo de alcance,
        # manda la regla normal de alcance compartido.
        created = (
            User.objects.filter(profile__created_by=actor)
            .exclude(groups__name__in=scope_names)
            .values('pk')
        )
        out_of_scope_names = scope_names - names
        return queryset.filter(Q(pk__in=scoped) | Q(pk__in=created)).annotate(
            out_of_scope=Count(
                'groups', filter=Q(groups__name__in=out_of_scope_names), distinct=True
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        actor = self.request.user
        objects = list(self.object_list)
        # La plantilla decide por fila: un manager puede ver a alguien y no
        # poder editarlo (staff, superusuario, fuera de alcance) o no poder
        # borrarlo (alcance parcial). Evita ofrecer botones que terminan en 403.
        for obj in objects:
            obj.can_edit = scopes.can_manage_grants(actor, obj)
            obj.can_delete = scopes.can_delete_user(actor, obj)

        context['title'] = 'Listado de Usuarios'
        context['parent'] = 'user_auth'
        context['segment'] = 'users'
        context['btn'] = 'Añadir Usuario'
        if scopes.can_create_users(actor):
            context['url_create'] = reverse_lazy('user_auth:user_create')
        context['url_list'] = reverse_lazy('user_auth:users_list')
        context['is_superuser'] = actor.is_superuser
        context['objects'] = objects
        return context


class UserCreateView(DelegatedUserAdminMixin, CreateView):
    model = User
    form_class = UserForm
    template_name = 'pages/user_auth/users/create.html'
    success_url = reverse_lazy('user_auth:users_list')
    url_redirect = success_url

    def test_func(self):
        return scopes.can_create_users(self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['actor'] = self.request.user
        return kwargs

    def form_valid(self, form):
        with transaction.atomic():
            user = form.save(commit=False)
            user.is_active = True
            user.save()
            form.save_m2m()
            # El Profile lo crea la señal post_save del modelo User
            # (apps/user_auth/models.py); aquí solo se lee.
            profile = user.profile
            # El alta es solo credenciales: el creador conserva la tutoría del
            # usuario hasta que reciba alcance en el paso de edición.
            profile.created_by = self.request.user
            profile.save(update_fields=['created_by'])

            log_action(
                user=self.request.user,
                obj=user,
                action_flag=ADDITION,
                message=f'Se creó un nuevo usuario {user.username}.',
                request=self.request,
            )

        messages.success(self.request, 'El usuario ha sido creado con éxito.', extra_tags='success')
        return redirect('user_auth:user_update', uuid=profile.uuid)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Añadir Usuarios'
        context['parent'] = 'user_auth'
        context['segment'] = 'users'
        context['url_list'] = self.success_url
        return context


class UserUpdateView(DelegatedUserAdminMixin, UpdateView):
    model = User
    form_class = UserUpdateForm
    template_name = 'pages/user_auth/users/update.html'
    success_url = reverse_lazy('user_auth:users_list')
    url_redirect = success_url

    def get_object(self):
        uuid = self.kwargs.get('uuid')
        profile = get_object_or_404(Profile, uuid=uuid)
        return profile.user

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['instance'] = self.get_object()
        kwargs['actor'] = self.request.user
        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if not self.request.user.is_superuser:
            # is_staff/is_superuser solo los gestiona un superusuario: sin esta
            # guarda, un no-superusuario con auth.change_user podía auto-escalarse
            # enviando is_superuser=on en su propio formulario.
            form.fields.pop('is_staff', None)
            form.fields.pop('is_superuser', None)
        return form

    def form_valid(self, form):
        user = self.get_object()
        old_group_names = {g.name for g in user.groups.all()}
        # `planned_groups` es la foto final: módulos enviados, grupos ajenos
        # preservados y el grupo de estación elegido. Comparar contra los
        # enviados por el formulario reportaría como retirados grupos que en
        # realidad se conservan.
        planned_groups = list(form.planned_groups())
        planned_names = {group.name for group in planned_groups}

        if (
            CLIENTES_GROUP_NAME in old_group_names
            and CLIENTES_GROUP_NAME not in planned_names
            and hasattr(user, 'commercial_customer')
        ):
            form.add_error(
                'groups',
                (
                    f'No puede quitar el grupo "{CLIENTES_GROUP_NAME}" a un usuario que tiene '
                    'perfil de cliente. Desactive el cliente desde el listado de clientes '
                    'si es necesario.'
                ),
            )
            return self.form_invalid(form)

        response = super().form_valid(form)
        user = self.object

        for name in sorted(planned_names - old_group_names):
            log_action(
                user=self.request.user,
                obj=user,
                action_flag=CHANGE,
                message=f'Se otorgó el grupo {name} a {user.username}.',
                request=self.request,
            )
        for name in sorted(old_group_names - planned_names):
            log_action(
                user=self.request.user,
                obj=user,
                action_flag=CHANGE,
                message=f'Se retiró el grupo {name} de {user.username}.',
                request=self.request,
            )

        if (
            CLIENTES_GROUP_NAME not in old_group_names
            and CLIENTES_GROUP_NAME in planned_names
            and not hasattr(user, 'commercial_customer')
        ):
            log_action(
                user=self.request.user,
                obj=user,
                action_flag=CHANGE,
                message=(
                    f'Se asignó el grupo {CLIENTES_GROUP_NAME} a {user.username}. '
                    'Redirigiendo a completar datos.'
                ),
                request=self.request,
            )
            messages.info(
                self.request, 'Complete los datos del cliente para este usuario.', extra_tags='info'
            )
            return redirect('commercial:cliente_create_for_user', user_uuid=user.profile.uuid)

        log_action(
            user=self.request.user,
            obj=self.object,
            action_flag=CHANGE,
            message=f'Se editó el perfil de {self.object.username}.',
            request=self.request,
        )

        messages.success(
            self.request, 'El usuario ha sido actualizado con éxito.', extra_tags='success'
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Actualizar Usuario'
        context['parent'] = 'user_auth'
        context['segment'] = 'users'
        context['url_list'] = self.success_url
        target = self.get_object()
        context['can_manage_profile'] = scopes.can_manage_profile(self.request.user, target)
        context['object_is_station_member'] = bool(scopes.station_grants(target))
        return context

    def test_func(self):
        return scopes.can_manage_grants(self.request.user, self.get_object())


class UserDeleteView(DelegatedUserAdminMixin, View):
    def test_func(self):
        target = get_object_or_404(User, profile__uuid=self.kwargs.get('uuid'))
        return scopes.can_delete_user(self.request.user, target)

    def post(self, request, uuid):
        profile = get_object_or_404(Profile, uuid=uuid)
        user = profile.user
        if user.is_superuser and User.objects.filter(is_superuser=True).count() == 1:
            messages.error(
                request,
                f'No se puede eliminar el usuario {user.username} si es el único superusuario.',
            )
            return redirect('user_auth:users_list')
        log_action(
            user=self.request.user,
            obj=user,
            action_flag=DELETION,
            message=f'Se eliminó al usuario {user.username}.',
            request=self.request,
        )
        user.delete()
        messages.success(request, f'Usuario {user.username} se ha eliminado correctamente.')
        return redirect('user_auth:users_list')


class CustomerRegisterView(CreateView):
    form_class = CustomerSignUpForm
    template_name = 'pages/user_auth/login/register.html'
    success_url = reverse_lazy('home:services_commercial_public')

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            messages.info(request, 'Ya tienes una sesión activa.')
            return redirect('home:services_commercial_public')
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            messages.error(
                self.request,
                'No se pudo completar el registro: los datos aportados ya están en uso. '
                'Revise usuario, correo, REEUP o NIT e intente de nuevo.',
            )
            return self.form_invalid(form)

        # backend explícito: con LDAP configurado (multiple backends) Django 5.2
        # exige conocer el backend o lanza ValueError → 500 en el registro público.
        login(
            self.request,
            user,
            backend='django.contrib.auth.backends.ModelBackend',
        )

        customer = None
        try:
            customer = Customer.objects.get(user=user)
            log_action(
                user=user,
                obj=customer,
                action_flag=ADDITION,
                message=f'Cliente registrado desde formulario público: {customer}.',
                request=self.request,
            )
        except Customer.DoesNotExist:
            pass

        welcome_msg = f'¡Registro exitoso{", " + str(customer) if customer else ""}! '
        messages.success(
            self.request,
            welcome_msg + 'Ahora puedes acceder a tus servicios comerciales.',
            extra_tags='success',
        )
        return redirect(self.success_url)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Registro Clientes'
        context['parent'] = ''
        context['segment'] = 'registro'
        context['is_registration'] = True
        return context
