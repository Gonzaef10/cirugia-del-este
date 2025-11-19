from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),

    # password reset...
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='registration/password_reset_form.html'
        ),
        name='password_reset'
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='registration/password_reset_done.html'
        ),
        name='password_reset_done'
    ),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='registration/password_reset_confirm.html'
        ),
        name='password_reset_confirm'
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='registration/password_reset_complete.html'
        ),
        name='password_reset_complete'
    ),

    path("actualizaciones/", views.actualizaciones, name="actualizaciones"),

    path("usuarios/", views.lista_usuarios, name="lista_usuarios"),
    path("usuarios/crear/", views.crear_usuario, name="crear_usuario"),
    path("usuarios/eliminar/", views.eliminar_usuarios, name="eliminar_usuarios"),

    # 👉 importante: una sola ruta de editar, usando pk
    path("usuarios/editar/<int:pk>/", views.editar_usuario, name="editar_usuario"),

    path("usuarios/archivados/", views.usuarios_archivados, name="usuarios_archivados"),
    path("usuarios/<int:pk>/restaurar/", views.usuario_restaurar, name="usuario_restaurar"),
    path("usuarios/<int:pk>/archivar/", views.archivar_usuario, name="archivar_usuario"),
]
