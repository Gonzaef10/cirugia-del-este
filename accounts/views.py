from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required, permission_required, user_passes_test
from django.db.models import Min, Q
from django.contrib import messages
from django.views.decorators.http import require_GET, require_POST
from .forms import CrearUsuarioForm, EditarUsuarioForm
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from core.models import Product, Category, ProductType 
from functools import wraps
#from .models import Profile
import json

usuarios = User.objects.all()

def gerente_required(view_func):
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        user = request.user
        # si no está logueado, esto lo maneja login_required
        if not hasattr(user, "profile") or user.profile.rol != "gerente":
            raise PermissionDenied
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def login_view(request):
    # Si ya está logueado, lo mando al home
    if request.user.is_authenticated:
        return redirect('home')

    if request.method == 'POST':
        username_or_email = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()

        # 1) intentar con username directo
        user = authenticate(request, username=username_or_email, password=password)

        # 2) si no, intentar buscar por email y autenticar con su username
        if user is None:
            from django.contrib.auth import get_user_model
            User = get_user_model()
            try:
                u = User.objects.get(email__iexact=username_or_email)
                user = authenticate(request, username=u.username, password=password)
            except User.DoesNotExist:
                user = None

        if user is not None:
            login(request, user)
            return redirect('home')
        else:
            messages.error(request, 'Usuario o contraseña incorrectos.')

    return render(request, 'accounts/login.html')  # GET o error

@login_required
def home(request):
    return render(request, 'accounts/home.html')

def logout_view(request):
    logout(request)
    return redirect('login')



@login_required
def actualizaciones(request):
    # Todas las categorías
    categorias = Category.objects.all().order_by("name")

    # Cada tipo de producto anotado con UNA categoría donde se usa
    # (a través de los productos que ya existen)
    tipos = (
        ProductType.objects
        .annotate(cat_id=Min("products__category_id"))  # usa relación Product.product_type
        .order_by("name")
    )

    productos_qs = Product.objects.filter(active=True).values(
        "id", "code", "name", "category_id", "product_type_id", "stock_min"
    )
    productos_json = json.dumps(list(productos_qs), ensure_ascii=False)

    productos = (
        Product.objects
        .filter(active=True)
        .select_related("category", "product_type")
        .order_by("code")
    )

    if request.method == "POST":
        accion = request.POST.get("accion")
        codigo = (request.POST.get("codigo") or "").strip()
        nombre = (request.POST.get("nombre") or "").strip()
        categoria_id = request.POST.get("categoria") or None
        tipo_id = request.POST.get("tipo") or None
        stock_min_str = request.POST.get("stock_min") or "0"

        try:
            stock_min = int(stock_min_str)
        except ValueError:
            stock_min = 0

        # ----------------- AGREGAR -----------------
        if accion == "agregar":
            if not (nombre and categoria_id and tipo_id):
                messages.error(
                    request,
                    "Completá nombre, categoría y tipo de producto."
                )
            else:
                categoria = Category.objects.get(pk=categoria_id)
                tipo = ProductType.objects.get(pk=tipo_id)

                # No seteamos código → lo genera solo el modelo
                producto = Product(
                    name=nombre,
                    category=categoria,
                    product_type=tipo,
                    stock_min=stock_min,
                    stock_current=0,
                )
                producto.save()
                messages.success(
                    request,
                    f"Producto creado: {producto.code} - {producto.name}"
                )

        # ----------------- EDITAR -----------------
        elif accion == "editar":
            if not codigo:
                messages.error(
                    request,
                    "Ingresá el código del producto a editar."
                )
            else:
                try:
                    producto = Product.objects.get(code=codigo)
                except Product.DoesNotExist:
                    messages.error(
                        request,
                        "No se encontró un producto con ese código."
                    )
                else:
                    if nombre:
                        producto.name = nombre
                    if categoria_id:
                        producto.category_id = categoria_id
                    if tipo_id:
                        producto.product_type_id = tipo_id
                    producto.stock_min = stock_min
                    producto.save()
                    messages.success(
                        request,
                        f"Producto actualizado: {producto.code} - {producto.name}"
                    )

               # ----------------- ARCHIVAR -----------------
        elif accion == "archivar":
            if not codigo:
                messages.error(
                    request,
                    "Ingresá el código del producto a archivar."
                )
            else:
                try:
                    producto = Product.objects.get(code=codigo)
                except Product.DoesNotExist:
                    messages.error(
                        request,
                        "No se encontró un producto con ese código."
                    )
                else:
                    if not producto.active:
                        messages.info(
                            request,
                            f"El producto {producto.code} - {producto.name} ya estaba archivado."
                        )
                    else:
                        producto.active = False
                        producto.save()
                        messages.success(
                            request,
                            f"Producto archivado: {producto.code} - {producto.name}"
                        )


        else:
            messages.error(request, "Seleccioná una acción antes de guardar.")

        return redirect("actualizaciones")

    ctx = {
        "categorias": categorias,
        "tipos": tipos,
        "productos_json": productos_json,
    }
    return render(request, "accounts/actualizaciones.html", ctx)



    # GET: solo mostrar formulario con combos llenos
    return render(request, "accounts/actualizaciones.html", {
        "categorias": categorias,
        "tipos": tipos,
    })

def es_admin(user):
    return user.is_authenticated and hasattr(user, "profile") and user.profile.rol == "admin"

@login_required
@gerente_required
@permission_required('auth.add_user', raise_exception=True)  # opcional, pero recomendable
def crear_usuario(request):
    if request.method == "POST":
        form = CrearUsuarioForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Usuario creado correctamente.")
            return redirect("lista_usuarios")
    else:
        form = CrearUsuarioForm()

    return render(request, "accounts/crear_usuario.html", {"form": form})

@login_required
@gerente_required
def lista_usuarios(request):
    usuarios = (
        User.objects
        .select_related("profile")
        # no mostrar al gerente
        .exclude(profile__rol="gerente")
        # si querés de paso ocultar los archivados:
        # .filter(is_active=True)
        # ordenar por rol y luego por nombre de usuario
        .order_by("profile__rol", "username")
    )

    return render(request, "accounts/lista_usuarios.html", {"usuarios": usuarios})



def _solo_gerente_o_admin(request):
    """Pequeño helper para limitar acceso."""
    perfil = getattr(request.user, "profile", None)
    rol = getattr(perfil, "rol", None)
    if rol not in ("gerente", "admin") and not request.user.is_superuser:
        raise PermissionDenied

@login_required
def usuarios_archivados(request):
    # si querés limitar solo a gerente, descomenta esto:
    # if getattr(getattr(request.user, "profile", None), "rol", None) != "gerente":
    #     raise PermissionDenied

    usuarios = User.objects.filter(is_active=False).order_by("username")
    return render(request, "accounts/usuarios_archivados.html", {
        "usuarios": usuarios,
    })


@login_required
def archivar_usuario(request, pk):
    # if getattr(getattr(request.user, "profile", None), "rol", None) != "gerente":
    #     raise PermissionDenied

    usuario = get_object_or_404(User, pk=pk)

    # por seguridad, que no se archive a sí mismo
    if usuario == request.user:
        messages.error(request, "No podés archivarte a vos mismo.")
        return redirect("lista_usuarios")

    usuario.is_active = False
    usuario.save()
    messages.success(request, f"El usuario «{usuario.username}» fue archivado.")
    return redirect("lista_usuarios")


@login_required
def usuario_restaurar(request, user_id):
    # if getattr(getattr(request.user, "profile", None), "rol", None) != "gerente":
    #     raise PermissionDenied

    usuario = get_object_or_404(User, pk=user_id)
    usuario.is_active = True
    usuario.save()
    messages.success(request, f"El usuario «{usuario.username}» fue restaurado.")
    return redirect("usuarios_archivados")



@login_required
@gerente_required
def eliminar_usuarios(request):
    if request.method == "POST":
        ids = request.POST.getlist("usuarios_seleccionados")

        # No permitir archivarse a sí mismo
        qs = User.objects.filter(id__in=ids).exclude(id=request.user.id)

        cantidad = qs.count()
        qs.update(is_active=False)  # los “archivamos” desactivándolos

        if cantidad > 0:
            messages.success(request, f"{cantidad} usuario(s) archivados correctamente.")
        else:
            messages.info(request, "No se seleccionó ningún usuario válido.")

    return redirect("lista_usuarios")

@login_required
@gerente_required
def editar_usuario(request, pk):
    user = get_object_or_404(User, pk=pk)
    messages.info(request, f"Pantalla de editar usuario ({user.username}) todavía no está implementada.")
    return redirect("lista_usuarios")


@login_required
def crear_usuario_placeholder(request):
    messages.info(request, "Pantalla de crear usuario todavía no está implementada.")
    return redirect("lista_usuarios")

def editar_usuario(request, user_id):
    usuario = get_object_or_404(User, id=user_id)

    if request.method == "POST":
        form = EditarUsuarioForm(request.POST, instance=usuario)
        if form.is_valid():
            form.save()
            return redirect("lista_usuarios")
    else:
        form = EditarUsuarioForm(instance=usuario)

    return render(request, "accounts/editar_usuario.html", {"form": form, "usuario": usuario})

def gerente_required(view_func):
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        user = request.user
        if not hasattr(user, "profile") or user.profile.rol != "gerente":
            raise PermissionDenied
        return view_func(request, *args, **kwargs)
    return _wrapped_view