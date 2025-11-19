from django.conf import settings
from django.db import models
from django.utils import timezone
import unicodedata
from django.contrib.auth import get_user_model

User = get_user_model()

class Category(models.Model):
    name = models.CharField("Nombre", max_length=80, unique=True)

    class Meta:
        verbose_name = "Categoría"
        verbose_name_plural = "Categorías"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ProductType(models.Model):
    name = models.CharField("Nombre", max_length=80)

    class Meta:
        verbose_name = "Tipo de producto"
        verbose_name_plural = "Tipos de producto"
        ordering = ["name"]

    def __str__(self):
        return self.name


def normalize_text(text: str) -> str:
    """
    Quita acentos y normaliza el texto para usar en el código.
    Ej: 'Hidrócefalia' -> 'Hidrofecalia' (sin acento, en mayúsculas).
    """
    if not text:
        return ""
    # Pasamos a mayúsculas y quitamos acentos
    text = text.upper()
    return "".join(
        c for c in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(c)
    )


class Product(models.Model):
    code = models.CharField("Código", max_length=15, unique=True, blank=True)
    name = models.CharField("Nombre", max_length=200)

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name="Categoría",
    )
    product_type = models.ForeignKey(
        ProductType,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name="Tipo de producto",
    )

    stock_min = models.PositiveIntegerField("Stock mínimo", default=0)
    stock_current = models.PositiveIntegerField("Stock actual", default=0)

    active = models.BooleanField("Activo", default=True)
    created_at = models.DateTimeField("Creado", default=timezone.now, editable=False)
    updated_at = models.DateTimeField("Actualizado", default=timezone.now)

    class Meta:
        verbose_name = "Producto"
        verbose_name_plural = "Productos"
        ordering = ["category__name", "product_type__name", "name"]

    def __str__(self):
        return f"{self.code} - {self.name}"

    def status(self):
        if self.stock_current <= self.stock_min:
            return "Crítico"
        low_thr = max(1, round(self.stock_min * 0.2))  # margen del 20%
        if (self.stock_current - self.stock_min) <= low_thr:
            return "Bajo stock"
        return "Disponible"

    # ===================== CÓDIGO AUTOMÁTICO ===================== #

    def save(self, *args, **kwargs):
        # Si no hay código, lo generamos automáticamente
        if not self.code:
            self.code = self.generate_code()
        super().save(*args, **kwargs)

    def generate_code(self) -> str:
        """
        Genera un código del estilo:
        H-CAT-001

        H  = primera letra de la categoría (sin acento, en mayúscula)
        CAT = primeras 3 letras del tipo de producto (sin acento, en mayúscula)
        001 = correlativo dentro de esa combinación categoría + tipo
        """
        # 1) Inicial de categoría
        cat_norm = normalize_text(self.category.name)
        cat_letter = cat_norm[0] if cat_norm else "X"

        # 2) Primeras 3 letras del tipo de producto
        tipo_norm = normalize_text(self.product_type.name)
        tipo_code = (tipo_norm[:3] or "XXX")

        prefix = f"{cat_letter}-{tipo_code}"  # ej: H-CAT

        # 3) Buscar códigos existentes que empiecen con ese prefijo
        existentes = (
            Product.objects.filter(code__startswith=prefix)
            .values_list("code", flat=True)
        )

        if not existentes:
            next_number = 1
        else:
            numeros = []
            for c in existentes:
                try:
                    # esperamos formato H-CAT-001
                    partes = c.split("-")
                    if len(partes) == 3:
                        numeros.append(int(partes[2]))
                except ValueError:
                    continue
            next_number = max(numeros) + 1 if numeros else 1

        return f"{prefix}-{next_number:03d}"

class Venta(models.Model):
    producto = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        verbose_name="Producto",
    )
    cantidad = models.PositiveIntegerField("Cantidad")
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        verbose_name="Usuario",
    )
    fecha = models.DateTimeField("Fecha", default=timezone.now)
    descripcion = models.TextField("Descripción", blank=True, null=True)

    class Meta:
        verbose_name = "Venta"
        verbose_name_plural = "Ventas"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.producto} x{self.cantidad} - {self.fecha:%d/%m/%Y %H:%M}"


class Compra(models.Model):
    producto = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="compras",
        verbose_name="Producto",
    )
    cantidad = models.PositiveIntegerField("Cantidad")
    fecha = models.DateTimeField("Fecha", default=timezone.now)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        verbose_name="Usuario",
    )
    descripcion = models.TextField("Descripción", blank=True, null=True)  # 👈 NUEVO

    class Meta:
        verbose_name = "Compra"
        verbose_name_plural = "Compras"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.producto} +{self.cantidad} - {self.fecha:%d/%m/%Y %H:%M}"

class MovimientoStock(models.Model):
    TIPO_CHOICES = (
        ("entrada", "Entrada"),
        ("salida", "Salida"),
    )

    ORIGEN_CHOICES = (
        ("venta", "Venta"),
        ("ajuste", "Ajuste de stock"),
        ("compra", "Compra"),
        ("otros", "Otros"),
    )

    producto = models.ForeignKey("Product", on_delete=models.CASCADE, related_name="movimientos")
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    origen = models.CharField(max_length=20, choices=ORIGEN_CHOICES, default="otros")
    cantidad = models.IntegerField()  # SIEMPRE en positivo, tipo indica si entra o sale
    fecha = models.DateTimeField(auto_now_add=True)
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    observacion = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.producto.name} ({self.cantidad})"
    

def registrar_movimiento_stock(producto, tipo, cantidad, usuario=None, origen="otros", observacion=""):
    from .models import MovimientoStock  # si lo ponés en otro archivo

    MovimientoStock.objects.create(
        producto=producto,
        tipo=tipo,
        cantidad=cantidad,
        usuario=usuario,
        origen=origen,
        observacion=observacion,
    )
