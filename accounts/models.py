from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

class Profile(models.Model):
    ROL_CHOICES = (
        ("gerente", "Gerente"),
        ("admin", "Administrador"),
        ("vendedor", "Ventas"),
    )

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    rol = models.CharField(max_length=20, choices=ROL_CHOICES, default="ventas")
    telefono = models.CharField(max_length=30, blank=True)
    dni = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"Perfil de {self.user.username}"
