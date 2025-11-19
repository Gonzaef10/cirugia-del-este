from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Profile

# Roles que se pueden elegir desde los formularios
ROL_CHOICES_FORM = (
    ("admin", "Administrador"),
    ("ventas", "Ventas"),
)


class CrearUsuarioForm(UserCreationForm):
    dni = forms.CharField(
        max_length=20,
        required=False,
        label="DNI",
        widget=forms.TextInput(attrs={"placeholder": "Documento"})
    )
    telefono = forms.CharField(
        max_length=30,
        required=False,
        label="Teléfono",
        widget=forms.TextInput(attrs={"placeholder": "+54 9 ..."})
    )
    rol = forms.ChoiceField(
    choices=ROL_CHOICES_FORM,
    label="Rol",
)


    username = forms.CharField(
        label="Nombre de usuario",
        widget=forms.TextInput(attrs={"placeholder": "Ej. juan_perez"})
    )
    email = forms.EmailField(
        label="Correo electrónico",
        widget=forms.EmailInput(attrs={"placeholder": "ejemplo@correo.com"})
    )
    first_name = forms.CharField(
        label="Nombre",
        widget=forms.TextInput(attrs={"placeholder": "Nombre"})
    )
    last_name = forms.CharField(
        label="Apellido",
        widget=forms.TextInput(attrs={"placeholder": "Apellido"})
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = [
            "username",
            "email",
            "password1",
            "password2",
            "first_name",
            "last_name",
        ]

    def save(self, commit=True):
        user = super().save(commit=commit)
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.dni = self.cleaned_data.get("dni", "")
        profile.telefono = self.cleaned_data.get("telefono", "")
        profile.rol = self.cleaned_data.get("rol", profile.rol)
        if commit:
            profile.save()
        return user


class EditarUsuarioForm(forms.ModelForm):
    dni = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Documento"}),
        label="DNI"
    )
    telefono = forms.CharField(
        max_length=30,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "+54 9 ..."}),
        label="Teléfono"
    )
    rol = forms.ChoiceField(
    choices=ROL_CHOICES_FORM,
    label="Rol"
)


    class Meta:
        model = User
        fields = ["username", "email", "first_name", "last_name"]

    def __init__(self, *args, **kwargs):
        user = kwargs.get("instance")
        super().__init__(*args, **kwargs)
        if user:
            self.fields["dni"].initial = user.profile.dni
            self.fields["telefono"].initial = user.profile.telefono
            self.fields["rol"].initial = user.profile.rol

    def save(self, commit=True):
        user = super().save(commit=commit)
        profile = user.profile
        profile.dni = self.cleaned_data["dni"]
        profile.telefono = self.cleaned_data["telefono"]
        profile.rol = self.cleaned_data["rol"]
        if commit:
            profile.save()
        return user
