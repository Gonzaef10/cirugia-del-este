from collections import defaultdict

import io
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User 
from django.core.paginator import Paginator
from django.db.models import Sum, Q, F, Count, Max
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.contrib import messages
from django.views.decorators.http import require_GET
from datetime import datetime
from django.core.exceptions import PermissionDenied

from .models import Product, Category, ProductType, Venta, Compra, MovimientoStock


class NumberedCanvas(canvas.Canvas):
    """Canvas que calcula 'Página X de Y' al final."""
    def __init__(self, *args, **kwargs):
        canvas.Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()
        
    def save(self):
        """Agrega el conteo total de páginas antes de guardar."""
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(total_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def draw_page_number(self, total_pages):
        """Dibuja 'Pag. X de Y' en el pie de página."""
        page = self._pageNumber
        text = f"Pag. {page} de {total_pages}"
        self.setFont("Helvetica", 8)
        self.drawRightString(
            self._pagesize[0] - 20 * mm,     # margen derecho
            10 * mm,                         # abajo
            text
        )

def _row_status(p: Product):
    if p.stock_current <= p.stock_min:
        return "Crítico", "badge bg-danger-subtle text-danger-emphasis"
    elif p.stock_current <= int(p.stock_min * 1.2):
        return "Bajo stock", "badge bg-warning-subtle text-warning-emphasis"
    return "Disponible", "badge bg-success-subtle text-success-emphasis"

@login_required
def inventario(request):
    # 🔹 ¿Estoy viendo archivados?
    ver_archivados = request.GET.get("archivados") == "1"

    # Filtros independientes
    cat_id  = request.GET.get("cat", "").strip()      # categoría
    estado  = request.GET.get("estado", "").strip()   # disponible / bajo / critico
    tipo_id = request.GET.get("tipo", "").strip()     # tipo de producto
    q_raw   = request.GET.get("q", "").strip()        # búsqueda libre opcional

    productos = Product.objects.select_related("category", "product_type").all()

    # 🔹 Filtrar por activos / archivados
    if ver_archivados:
        productos = productos.filter(active=False)
    else:
        productos = productos.filter(active=True)

    # --- aplicar filtros de categoría y tipo ---
    if cat_id:
        productos = productos.filter(category_id=cat_id)

    if tipo_id:
        productos = productos.filter(product_type_id=tipo_id)

    # --- aplicar filtro de estado ---
    if estado == "critico":
        # Crítico: stock <= mínimo
        productos = productos.filter(stock_current__lte=F("stock_min"))

    elif estado == "bajo":
        # Solo bajo: entre mínimo y 120% del mínimo
        productos = productos.filter(
            stock_current__gt=F("stock_min"),
            stock_current__lte=F("stock_min") * 1.2,
        )

    elif estado == "riesgo":
        # Bajo + crítico: todo lo que está en riesgo (<= 120% del mínimo)
        productos = productos.filter(stock_current__lte=F("stock_min") * 1.2)

    elif estado == "disponible":
        # Disponible: mayor a 120% del mínimo
        productos = productos.filter(stock_current__gt=F("stock_min") * 1.2)


    # --- búsqueda libre (si algún día querés agregar input de texto) ---
    if q_raw:
        productos = productos.filter(
            Q(code__icontains=q_raw) | Q(name__icontains=q_raw)
        )

    # --- ordenar y paginar ---
    productos = productos.order_by("category__name", "product_type__name", "name")

    page_number = request.GET.get("page", 1)
    paginator = Paginator(productos, 50)   # 50 por página
    page_obj = paginator.get_page(page_number)
    productos_pagina = page_obj.object_list

    # --- agrupar por categoría (sólo lo de esta página) ---
     # --- agrupar por categoría (sólo lo de esta página) ---
    buckets = defaultdict(list)
    for p in productos_pagina:
        status_text, badge_class = _row_status(p)
        buckets[p.category_id].append({
            "obj": p,
            "status": status_text,
            "status_class": badge_class,
        })

    cats_presentes = Category.objects.filter(id__in=buckets.keys()).order_by("name")

    # 👉 armamos groups con total de stock actual por categoría
    # 👉 armamos groups con total de stock actual por categoría
    groups = []
    for c in cats_presentes:
        rows = buckets[c.id]

        # 🔹 Marcar cuándo mostrar el tipo (solo cuando cambia)
        last_tipo = None
        for r in rows:
            tipo_actual = r["obj"].product_type.name
            if tipo_actual != last_tipo:
                r["tipo_mostrar"] = tipo_actual   # se muestra
                last_tipo = tipo_actual
            else:
                r["tipo_mostrar"] = ""             # celda vacía

        total_stock = sum((row["obj"].stock_current or 0) for row in rows)
        groups.append({
            "category": c,
            "rows": rows,
            "total_stock": total_stock,
        })



    # --- datos para armar los filtros ---
    categorias = Category.objects.all().order_by("name")

    if cat_id:
        # tipos sólo de la categoría elegida
        tipos_filtrados = (
            ProductType.objects
            .filter(products__category_id=cat_id)
            .distinct()
            .order_by("name")
        )
    else:
        tipos_filtrados = ProductType.objects.none()  # no mostramos tipos si no hay categoría

    context = {
        "groups": groups,
        "categorias": categorias,
        "tipos_filtrados": tipos_filtrados,
        "sel_cat_id": cat_id,
        "sel_estado": estado,
        "sel_tipo_id": tipo_id,
        "page_obj": page_obj,
        "ver_archivados": ver_archivados,   # 👈 muy importante
    }
    return render(request, "inventario.html", context)

@login_required
def inventario_export(request):
    # mismos filtros que el inventario
    cat_id  = (request.GET.get("cat") or "").strip()
    estado  = (request.GET.get("estado") or "").strip()
    tipo_id = (request.GET.get("tipo") or "").strip()
    ver_archivados = (request.GET.get("archivados") == "1")

    # base: activos o archivados
    productos = Product.objects.select_related("category", "product_type")
    if ver_archivados:
        productos = productos.filter(active=False)
    else:
        productos = productos.filter(active=True)

    # filtros
    if cat_id:
        productos = productos.filter(category_id=cat_id)

    if tipo_id:
        productos = productos.filter(product_type_id=tipo_id)

    if estado == "critico":
        productos = productos.filter(stock_current__lte=F("stock_min"))
    elif estado == "bajo":
        productos = productos.filter(
            stock_current__gt=F("stock_min"),
            stock_current__lte=(F("stock_min") * 1.2),
        )
    elif estado == "disponible":
        productos = productos.filter(stock_current__gt=(F("stock_min") * 1.2))

    productos = productos.order_by("category__name", "product_type__name", "name")

    # ---------- generar PDF ----------
    response = HttpResponse(content_type="application/pdf")

    timestamp = datetime.now().strftime("%d%m%Y_%H%M")
    base = "inventario_archivados" if ver_archivados else "inventario_activos"
    filename = f"{base}_{timestamp}.pdf"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    # usamos el Canvas numerado
    p = NumberedCanvas(response, pagesize=landscape(A4))
    width, height = landscape(A4)

    # ---------------- COORDENADAS DE COLUMNAS ----------------

    X_TIPO = 20 * mm      # Tipo
    X_COD  = 70 * mm      # Código
    X_NOM  = 110 * mm     # Nombre
    X_MIN  = 210 * mm     # Mínimo
    X_ACT  = 235 * mm     # Actual
    X_EST  = 260 * mm     # Estado

    # Altura de filas y margen inferior
    line_height   = 7 * mm
    margin_bottom = 20 * mm

    # ---------------- FUNCIONES AUXILIARES -------------------
    def dibujar_encabezado(y_pos):
        """Encabezado de la tabla + línea debajo."""
        p.setFont("Helvetica-Bold", 9)
        p.drawString(X_TIPO, y_pos, "Tipo")
        p.drawString(X_COD,  y_pos, "Código")
        p.drawString(X_NOM,  y_pos, "Nombre")
        p.drawString(X_MIN,  y_pos, "Mínimo")
        p.drawString(X_ACT,  y_pos, "Actual")
        p.drawString(X_EST,  y_pos, "Estado")

        # Línea fina debajo del encabezado de columnas
        p.setLineWidth(0.3)
        p.line(15 * mm, y_pos - 2 * mm, width - 15 * mm, y_pos - 2 * mm)

    def encabezado_pdf():
        """Dibuja encabezado limpio y devuelve la coordenada inicial Y."""
        titulo = "Inventario - Productos archivados" if ver_archivados else "Inventario - Productos activos"

        # --------- LÍNEA 1: Nombre de la empresa ---------
        p.setFont("Helvetica-Bold", 18)
        p.drawString(20 * mm, height - 20 * mm, "Cirugía del Este S.S.")

        # --------- LÍNEA DERECHA: Fecha y usuario ---------
        fecha_text = datetime.now().strftime("Generado el %d/%m/%Y %H:%M")
        usuario = request.user.get_username()

        p.setFont("Helvetica", 9)
        p.drawRightString(width - 20 * mm, height - 20 * mm, fecha_text)
        p.drawRightString(width - 20 * mm, height - 26 * mm, f"Usuario: {usuario}")

        # --------- LÍNEA 2: Título del reporte ---------
        p.setFont("Helvetica-Bold", 14)
        p.drawString(20 * mm, height - 32 * mm, titulo)

        # --------- LÍNEA 3: Filtro aplicado ---------
        p.setFont("Helvetica", 10)
        if not cat_id and not tipo_id and not estado:
            filtro_text = "Filtro: Todos los productos"
        else:
            partes = []
            if cat_id:
                partes.append("Categoría")
            if tipo_id:
                partes.append("Tipo")
            if estado:
                partes.append(f"Estado: {estado}")
            filtro_text = "Filtro: " + " / ".join(partes)

        p.drawString(20 * mm, height - 42 * mm, filtro_text)

        # --------- LÍNEA DIVISORIA ---------
        p.setStrokeColorRGB(0.1, 0.1, 0.1)
        p.setLineWidth(1.2)
        p.line(15 * mm, height - 47 * mm, width - 15 * mm, height - 47 * mm)
        p.setStrokeColorRGB(0, 0, 0)  # volver a negro

        # devolvemos la Y donde empieza la tabla
        return height - 60 * mm

    # ---------------- CONFIGURACIÓN --------------------------
    # Y inicial: la devuelve el encabezado
    y = encabezado_pdf()
    p.setFont("Helvetica", 8)

    # para evitar repeticiones de tipo
    last_tipo_name = None

    # para acumular por categoría
    categoria_actual = None
    total_categoria = 0

    # para el resumen final
    total = productos.count()
    criticos = productos.filter(stock_current__lte=F("stock_min")).count()
    bajos = productos.filter(
        stock_current__gt=F("stock_min"),
        stock_current__lte=(F("stock_min") * 1.2)
    ).count()
    disponibles = productos.filter(stock_current__gt=(F("stock_min") * 1.2)).count()

    # ---------------- DIBUJAR FILAS POR CATEGORÍA --------------------------
    for prod in productos:
        # Al cambiar de categoría → imprimir total anterior + nueva cabecera
        if categoria_actual != prod.category.name:

            # imprimir total de la categoría anterior (si no es la primera)
            if categoria_actual is not None:
                p.setFont("Helvetica-Bold", 10)
                X_RIGHT = width - 20 * mm  # margen derecho
                p.drawRightString(
                    X_RIGHT,
                    y - 2 * mm,
                    f"Total stock actual: {total_categoria} unidades"
                )
                y -= 10 * mm

            # salto de página si no entra
            if y < margin_bottom + 30:
                p.showPage()
                width, height = landscape(A4)
                y = encabezado_pdf()
                p.setFont("Helvetica", 8)

            # Reinicio acumulador
            total_categoria = 0
            categoria_actual = prod.category.name

            # ------------------- Título de categoría -------------------
            p.setFont("Helvetica-Bold", 11)
            p.drawString(15 * mm, y, f"Categoría: {categoria_actual}")
            y -= line_height

            # encabezado de tabla
            dibujar_encabezado(y)
            y -= line_height
            p.setFont("Helvetica", 8)

        # salto de página entre filas
        if y < margin_bottom:
            p.showPage()
            width, height = landscape(A4)
            y = encabezado_pdf()
            p.setFont("Helvetica", 8)

        # Acumular stock actual de la categoría
        total_categoria += prod.stock_current

        # Lógica para no repetir tipo de producto
        tipo_name = prod.product_type.name
        texto_tipo = ""
        if tipo_name != last_tipo_name:
            texto_tipo = tipo_name
            last_tipo_name = tipo_name

        # Imprimir fila
        status_text, _ = _row_status(prod)

        p.drawString(X_TIPO, y, texto_tipo[:25])
        p.drawString(X_COD,  y, prod.code)
        p.drawString(X_NOM,  y, prod.name[:40])
        p.drawRightString(X_MIN + 10 * mm, y, str(prod.stock_min))
        p.drawRightString(X_ACT + 10 * mm, y, str(prod.stock_current))

        # --- color según estado ---
        if status_text == "Crítico":
            p.setFillColor(colors.red)
        elif status_text == "Bajo stock":
            p.setFillColor(colors.orange)
        else:  # Disponible u otros
            p.setFillColor(colors.green)

        p.drawString(X_EST, y, status_text)

        # volver a negro para las demás columnas / siguiente fila
        p.setFillColor(colors.black)

        y -= line_height


    # ---------------- IMPRIMIR TOTAL DE LA ÚLTIMA CATEGORÍA -------------------
    if categoria_actual is not None:
        p.setFont("Helvetica-Bold", 10)
        X_RIGHT = width - 20 * mm

        p.drawRightString(
            X_RIGHT,
            y - 2 * mm,
            f"Total categoría: {total_categoria} unidades"
        )

        y -= 10 * mm


    # ---------------- RESUMEN FINAL --------------------------
    p.showPage()
    p.setFont("Helvetica-Bold", 14)
    p.drawString(20 * mm, height - 20 * mm, "Resumen del inventario")

    p.setFont("Helvetica", 10)
    X_RIGHT = width - 30 * mm
    p.drawRightString(X_RIGHT, height - 35 * mm, f"Total listados: {total}")
    p.drawRightString(X_RIGHT, height - 45 * mm, f"Críticos: {criticos}")
    p.drawRightString(X_RIGHT, height - 55 * mm, f"Bajo stock: {bajos}")
    p.drawRightString(X_RIGHT, height - 65 * mm, f"Disponibles: {disponibles}")

    # cerrar el PDF
    p.save()
    return response

@login_required
def producto_restaurar(request, pk):
    if request.method != "POST":
        return redirect("inventario")

    producto = get_object_or_404(Product, pk=pk)

    # Lo marcamos como activo otra vez
    producto.active = True
    producto.save()

    messages.success(
        request,
        f"Se restauró el producto {producto.code} - {producto.name}."
    )

    # Volvemos al inventario, en la vista de archivados
    url = reverse("inventario") + "?archivados=1"
    return redirect(url)


def _generar_codigo_preview(category: Category, tipo: ProductType) -> str:
    """
    Genera el siguiente código siguiendo la lógica:
    H-CAT-001 (1ra letra de categoría, 3 primeras de tipo, correlativo de 3 dígitos)
    """
    pref_cat = (category.name or "").strip()[:1].upper()
    pref_tipo = (tipo.name or "").strip()[:3].upper()

    pref_cat = pref_cat.replace("Á", "A").replace("É", "E").replace("Í", "I").replace("Ó", "O").replace("Ú", "U")
    pref_tipo = pref_tipo.replace("Á", "A").replace("É", "E").replace("Í", "I").replace("Ó", "O").replace("Ú", "U")

    prefix = f"{pref_cat}-{pref_tipo}-"

    ultimo = (
        Product.objects
        .filter(code__startswith=prefix)
        .order_by("-code")
        .first()
    )

    if ultimo and len(ultimo.code) >= len(prefix) + 3:
        sufijo = ultimo.code[-3:]
        try:
            n = int(sufijo)
        except ValueError:
            n = 0
    else:
        n = 0

    return f"{prefix}{n+1:03d}"

@require_GET
@login_required
def proximo_codigo(request):
    cat_id = request.GET.get("categoria")
    tipo_id = request.GET.get("tipo")

    if not (cat_id and tipo_id):
        return JsonResponse({"ok": False, "codigo": ""})

    try:
        categoria = Category.objects.get(pk=cat_id)
        tipo = ProductType.objects.get(pk=tipo_id)
    except (Category.DoesNotExist, ProductType.DoesNotExist):
        return JsonResponse({"ok": False, "codigo": ""})

    codigo = _generar_codigo_preview(categoria, tipo)
    return JsonResponse({"ok": True, "codigo": codigo})

@login_required
def ventas(request):
    # --- REGISTRAR VENTA (POST) ---
    if request.method == 'POST':
        descripcion = request.POST.get('descripcion', '').strip()
        nombres_str = request.POST.get('producto_nombres', '')
        cantidades_str = request.POST.get('cantidades', '')

        if nombres_str and cantidades_str:
            nombres = [n.strip() for n in nombres_str.split(',') if n.strip()]
            cantidades = [c for c in cantidades_str.split(',') if c.strip()]

            for texto, cant_str in zip(nombres, cantidades):
                try:
                    cantidad = int(cant_str)
                except ValueError:
                    continue

                texto = texto.strip()
                code = texto.split(" - ")[0].strip()  # antes del " - "

                # 1) Intentar buscar por código
                try:
                    producto = Product.objects.get(code=code, active=True)
                except Product.DoesNotExist:
                    # 2) Fallback: buscar por nombre exacto
                    try:
                        producto = Product.objects.get(name=texto, active=True)
                    except Product.DoesNotExist:
                        continue

                # Si la cantidad pedida supera el stock, no generamos la venta
                if cantidad > producto.stock_current:
                    continue

                # Crear la venta
                venta = Venta.objects.create(
                    producto=producto,
                    cantidad=cantidad,
                    usuario=request.user,
                    descripcion=descripcion
                )

                # Actualizar stock (restar)
                producto.stock_current = producto.stock_current - cantidad
                producto.save()

                # Registrar salida en MovimientoStock
                MovimientoStock.objects.create(
                    producto=producto,
                    tipo="salida",
                    origen="venta",
                    cantidad=cantidad,
                    usuario=request.user,
                    observacion=descripcion or f"Venta #{venta.id}"
                )

        # Después de registrar, volvemos a la misma pantalla limpia
        return redirect('ventas')

    # GET simple: solo mostrar formulario
    return render(request, 'ventas.html', {})



def autocompletar_productos(request):
    termino = request.GET.get('term', '').strip()
    if not termino:
        return JsonResponse([], safe=False)

    productos = Product.objects.filter(
        active=True
    ).filter(
        Q(name__icontains=termino) | Q(code__icontains=termino)
    ).order_by('name')[:10]

    # Devolvemos objetos con label, value y stock
    resultados = [{
        "label": f"{p.code} - {p.name}",
        "value": f"{p.code} - {p.name}",
        "stock": p.stock_current,
    } for p in productos]

    return JsonResponse(resultados, safe=False)

@login_required
def obtener_stock_producto(request):
    """
    Devuelve en JSON el stock actual de un producto, buscando por
    'q' que viene como 'CODIGO - NOMBRE' o solo NOMBRE.
    """
    termino = (request.GET.get('q') or '').strip()
    if not termino:
        return JsonResponse({'ok': False, 'stock': 0})

    # Puede venir "H-ABC-001 - Nombre del producto" o solo el nombre
    code = termino.split(' - ')[0].strip()

    producto = None
    try:
        # Primero intento por código
        producto = Product.objects.get(code=code, active=True)
    except Product.DoesNotExist:
        try:
            # Si no, por nombre exacto
            producto = Product.objects.get(name=termino, active=True)
        except Product.DoesNotExist:
            return JsonResponse({'ok': False, 'stock': 0})

    return JsonResponse({'ok': True, 'stock': producto.stock_current})

@require_GET
@login_required
def producto_detalle_stock(request):
    """
    Devuelve info básica del producto a partir del código,
    para mostrar el stock actual mientras se carga la venta.
    """
    code = (request.GET.get("code") or "").strip()
    if not code:
        return JsonResponse({"ok": False, "error": "Sin código"})

    try:
        producto = Product.objects.get(code=code, active=True)
    except Product.DoesNotExist:
        return JsonResponse({"ok": False, "error": "Producto no encontrado"})

    return JsonResponse({
        "ok": True,
        "code": producto.code,
        "name": producto.name,
        "stock_current": producto.stock_current,
    })

@login_required
def compras(request):
    # --- FILTRO HISTORIAL ---
    desde = request.GET.get("desde")
    hasta = request.GET.get("hasta")

    compras_qs = Compra.objects.select_related("producto", "usuario").order_by("-fecha")

    if desde:
        compras_qs = compras_qs.filter(fecha__date__gte=parse_date(desde))
    if hasta:
        compras_qs = compras_qs.filter(fecha__date__lte=parse_date(hasta))

    # --- REGISTRAR COMPRA (POST) ---
    if request.method == "POST":
        descripcion   = request.POST.get("descripcion", "").strip()
        nombres_str   = request.POST.get("producto_nombres", "")
        cantidades_str = request.POST.get("cantidades", "")

        if nombres_str and cantidades_str:
            nombres    = [n.strip() for n in nombres_str.split(",") if n.strip()]
            cantidades = [c for c in cantidades_str.split(",") if c.strip()]

            for texto, cant_str in zip(nombres, cantidades):
                try:
                    cantidad = int(cant_str)
                except ValueError:
                    continue

                texto = texto.strip()
                code  = texto.split(" - ")[0].strip()  # antes del " - "

                # 1) Intentar buscar por código
                try:
                    producto = Product.objects.get(code=code, active=True)
                except Product.DoesNotExist:
                    # 2) Fallback por nombre exacto
                    try:
                        producto = Product.objects.get(name=texto, active=True)
                    except Product.DoesNotExist:
                        continue

                # Crear la compra (AQUÍ SUMA STOCK)
                                # Crear la compra (AQUÍ SUMA STOCK)
                compra = Compra.objects.create(
                    producto=producto,
                    cantidad=cantidad,
                    usuario=request.user,
                    descripcion=descripcion,
                )

                # SUMAR stock
                producto.stock_current = producto.stock_current + cantidad
                producto.save()

                # 🔹 Registrar entrada en MovimientoStock
                MovimientoStock.objects.create(
                    producto=producto,
                    tipo="entrada",         # debe existir en tus choices
                    origen="compra",        # idem en ORIGEN_CHOICES
                    cantidad=cantidad,
                    usuario=request.user,
                    observacion=descripcion or f"Compra #{compra.id}"
                )


        url = reverse("compras") + "?tab=historial"
        return redirect(url)

    # --- AGRUPAR COMPRAS: descripción + fecha + usuario ---
    grupos = defaultdict(list)

    for c in compras_qs:
        key = (
            c.descripcion or "",
            c.fecha.replace(microsecond=0),
            c.usuario.username,
        )
        grupos[key].append(c)

    compras_grouped = []
    for (desc, fecha, usuario), lineas in grupos.items():
        compras_grouped.append({
            "descripcion": desc,
            "fecha": fecha,
            "usuario": usuario,
            "lineas": lineas,  # lista de objetos Compra
            "total_items": sum(l.cantidad for l in lineas),
        })

    compras_grouped.sort(key=lambda g: g["fecha"], reverse=True)

    contexto = {
        "compras_grouped": compras_grouped,
        "desde": desde or "",
        "hasta": hasta or "",
    }
    return render(request, "compras.html", contexto)

@login_required
def informes_home(request):
    usuario = request.user
    rol = None

    if hasattr(usuario, "profile"):
        rol = usuario.profile.rol

    # Pasamos el rol al template
    return render(request, "informes_home.html", {
        "rol": rol
    })

@login_required
def informe_salidas_stock(request):

    # ---- FILTROS ----
    desde = request.GET.get("desde")
    hasta = request.GET.get("hasta")
    producto_id = request.GET.get("producto")
    usuario_id = request.GET.get("usuario")

    movimientos = MovimientoStock.objects.filter(tipo="salida").select_related("producto", "usuario")

    # Fecha desde/hasta
    if desde:
        movimientos = movimientos.filter(fecha__date__gte=desde)
    if hasta:
        movimientos = movimientos.filter(fecha__date__lte=hasta)

    # Producto
    if producto_id:
        movimientos = movimientos.filter(producto_id=producto_id)

    # Usuario
    if usuario_id:
        movimientos = movimientos.filter(usuario_id=usuario_id)

    movimientos = movimientos.order_by("-fecha")

    # ---- AGRUPAR IGUAL QUE EN “HISTORIAL DE VENTAS” ----
    grupos = defaultdict(list)

    for m in movimientos:
        key = (
            m.observacion or "",
            m.fecha.replace(microsecond=0),
            m.usuario.username,
        )
        grupos[key].append(m)

    salidas_grouped = []

    for (desc, fecha, usuario), lista_mov in grupos.items():
        total_items = sum(m.cantidad for m in lista_mov)

        salidas_grouped.append({
            "descripcion": desc,
            "fecha": fecha,
            "usuario": usuario,
            "movimientos": lista_mov,
            "total_items": total_items,
        })

    # Ordenar descendente
    salidas_grouped.sort(key=lambda x: x["fecha"], reverse=True)

    # Para los filtros
    productos = Product.objects.filter(active=True).order_by("name")
    usuarios = User.objects.all()

    return render(request, "informes/informe_salidas.html", {
        "salidas_grouped": salidas_grouped,
        "productos": productos,
        "usuarios": usuarios,
        "sel_producto": producto_id,
        "sel_usuario": usuario_id,
        "f_desde": desde,
        "f_hasta": hasta,
    })



@login_required
def informe_entradas_stock(request):
    user = request.user
    rol = getattr(getattr(user, "profile", None), "rol", None)

    # Si no querés que el rol "ventas" vea este informe, dejamos esto:
    if rol == "ventas":
        raise PermissionDenied

    # ---- FILTROS ----
    desde = request.GET.get("desde")
    hasta = request.GET.get("hasta")
    producto_id = request.GET.get("producto")
    usuario_id = request.GET.get("usuario")

    # Base: todas las compras
    compras_qs = Compra.objects.select_related("producto", "usuario").order_by("-fecha")

    if desde:
        compras_qs = compras_qs.filter(fecha__date__gte=desde)
    if hasta:
        compras_qs = compras_qs.filter(fecha__date__lte=hasta)
    if producto_id:
        compras_qs = compras_qs.filter(producto_id=producto_id)
    if usuario_id:
        compras_qs = compras_qs.filter(usuario_id=usuario_id)

    # ---- AGRUPAR IGUAL QUE EN HISTORIAL DE COMPRAS ----
    grupos = defaultdict(list)

    for c in compras_qs:
        key = (
            c.descripcion or "",
            c.fecha.replace(microsecond=0),
            c.usuario.username,
        )
        grupos[key].append(c)

    entradas_grouped = []
    for (desc, fecha, usuario), lineas in grupos.items():
        entradas_grouped.append({
            "descripcion": desc,
            "fecha": fecha,
            "usuario": usuario,
            "movimientos": lineas,  # lista de objetos Compra
            "total_items": sum(l.cantidad for l in lineas),
        })

    # Ordenar descendente por fecha
    entradas_grouped.sort(key=lambda g: g["fecha"], reverse=True)

    # Datos para los selects
    productos = Product.objects.filter(active=True).order_by("name")
    usuarios = User.objects.all().order_by("username")

    contexto = {
        "entradas_grouped": entradas_grouped,
        "productos": productos,
        "usuarios": usuarios,
        "sel_producto": producto_id or "",
        "sel_usuario": usuario_id or "",
        "f_desde": desde or "",
        "f_hasta": hasta or "",
        "rol": rol,
    }

    return render(request, "informes/informe_entradas.html", contexto)


@login_required
def informe_movimientos_stock(request):
    user = request.user
    rol = getattr(getattr(user, "profile", None), "rol", None)

    # Si no querés que VENTAS vea este informe global:
    if rol == "ventas":
        raise PermissionDenied

    movimientos = MovimientoStock.objects.all().select_related("producto", "usuario")

    # ---- Filtros ----
    fecha_desde = request.GET.get("desde")
    fecha_hasta = request.GET.get("hasta")
    producto_id = request.GET.get("producto")
    categoria_id = request.GET.get("categoria")
    usuario_id = request.GET.get("usuario")
    tipo_mov = request.GET.get("tipo")  # "entrada", "salida" o ""

    # Fechas
    if fecha_desde:
        try:
            f_desde = datetime.strptime(fecha_desde, "%Y-%m-%d")
            movimientos = movimientos.filter(fecha__date__gte=f_desde)
        except ValueError:
            pass

    if fecha_hasta:
        try:
            f_hasta = datetime.strptime(fecha_hasta, "%Y-%m-%d")
            movimientos = movimientos.filter(fecha__date__lte=f_hasta)
        except ValueError:
            pass

    # Producto
    if producto_id:
        movimientos = movimientos.filter(producto_id=producto_id)

    # Categoría
    if categoria_id:
        movimientos = movimientos.filter(producto__category_id=categoria_id)

    # Usuario
    if usuario_id:
        movimientos = movimientos.filter(usuario_id=usuario_id)

    # Tipo de movimiento
    if tipo_mov in ("entrada", "salida"):
        movimientos = movimientos.filter(tipo=tipo_mov)

    # Orden: del más reciente al más viejo
    movimientos = movimientos.order_by("-fecha")

    # Datos para selects
    productos = Product.objects.all().order_by("name")
    try:
        categorias = Category.objects.all().order_by("name")
    except:
        categorias = []

    usuarios = (
        User.objects
            .filter(movimientostock__isnull=False)
            .distinct()
            .order_by("username")
    )

    contexto = {
        "movimientos": movimientos,
        "productos": productos,
        "categorias": categorias,
        "usuarios": usuarios,
        "rol": rol,
        "f_desde": fecha_desde,
        "f_hasta": fecha_hasta,
        "sel_producto": producto_id,
        "sel_categoria": categoria_id,
        "sel_usuario": usuario_id,
        "sel_tipo": tipo_mov,
    }

    return render(request, "informes/informe_movimientos.html", contexto)

@login_required
def informe_productos_stock(request):
    user = request.user
    rol = getattr(getattr(user, "profile", None), "rol", None)

    # Si querés que "ventas" NO vea este informe:
    if rol == "ventas":
        raise PermissionDenied

    movimientos = MovimientoStock.objects.all()

    # -------- Filtros --------
    fecha_desde = request.GET.get("desde")
    fecha_hasta = request.GET.get("hasta")
    categoria_id = request.GET.get("categoria")
    producto_id = request.GET.get("producto")

    if fecha_desde:
        try:
            f_desde = datetime.strptime(fecha_desde, "%Y-%m-%d")
            movimientos = movimientos.filter(fecha__date__gte=f_desde)
        except ValueError:
            pass

    if fecha_hasta:
        try:
            f_hasta = datetime.strptime(fecha_hasta, "%Y-%m-%d")
            movimientos = movimientos.filter(fecha__date__lte=f_hasta)
        except ValueError:
            pass

    if categoria_id:
        movimientos = movimientos.filter(producto__category_id=categoria_id)

    if producto_id:
        movimientos = movimientos.filter(producto_id=producto_id)

    # -------- Agregación por producto --------
    agregados = (
        movimientos
        .values(
            "producto_id",
            "producto__name",
            "producto__code",
            "producto__category__name",
        )
        .annotate(
            total_entradas=Sum("cantidad", filter=Q(tipo="entrada")),
            total_salidas=Sum("cantidad", filter=Q(tipo="salida")),
        )
    )

    # Traemos los productos para poder mostrar el stock actual
    product_ids = [row["producto_id"] for row in agregados]
    productos_qs = Product.objects.filter(id__in=product_ids)
    productos_map = {p.id: p for p in productos_qs}

    filas = []
    for row in agregados:
        pid = row["producto_id"]
        total_entradas = row["total_entradas"] or 0
        total_salidas = row["total_salidas"] or 0
        saldo = total_entradas - total_salidas
        producto = productos_map.get(pid)

        filas.append({
            "producto": producto,
            "codigo": row["producto__code"],
            "nombre": row["producto__name"],
            "categoria": row["producto__category__name"],
            "total_entradas": total_entradas,
            "total_salidas": total_salidas,
            "saldo": saldo,
            "stock_actual": producto.stock_current if producto else None,
        })

    # ordenamos por los más vendidos (más salidas)
    filas.sort(key=lambda f: f["total_salidas"], reverse=True)

    # combos de filtros
    productos = Product.objects.filter(active=True).order_by("name")
    categorias = Category.objects.all().order_by("name")

    contexto = {
        "filas": filas,
        "productos": productos,
        "categorias": categorias,
        "f_desde": fecha_desde,
        "f_hasta": fecha_hasta,
        "sel_producto": producto_id,
        "sel_categoria": categoria_id,
        "rol": rol,
    }

    return render(request, "informes/informe_productos.html", contexto)

@login_required
def informe_usuarios_seguridad(request):
    usuario_actual = request.user
    rol_actual = getattr(getattr(usuario_actual, "profile", None), "rol", None)

    # 👮 Solo el GERENTE puede ver este informe
    # (si querés permitir también admin, podés hacer: if rol_actual not in ["gerente", "admin"]: ...)
    if rol_actual != "gerente":
        raise PermissionDenied

    usuarios = User.objects.all().order_by("username")

    filas = []
    for u in usuarios:
        # rol (si tiene profile)
        rol = getattr(getattr(u, "profile", None), "rol", "-")

        # cantidad de ventas que hizo
        total_ventas = Venta.objects.filter(usuario=u).count()

        # cantidad de compras que hizo
        total_compras = Compra.objects.filter(usuario=u).count()

        # si más adelante guardamos movimientos por usuario:
        mov_entradas = MovimientoStock.objects.filter(usuario=u, tipo="entrada").count()
        mov_salidas  = MovimientoStock.objects.filter(usuario=u, tipo="salida").count()

        filas.append({
            "usuario": u,
            "rol": rol,
            "total_ventas": total_ventas,
            "total_compras": total_compras,
            "mov_entradas": mov_entradas,
            "mov_salidas": mov_salidas,
        })

    contexto = {
        "filas": filas,
    }
    return render(request, "informes/informe_usuarios.html", contexto)

@login_required
def informe_consumo_producto(request):
    """
    Informe de consumo por producto basado en la tabla Venta.
    Agrupa las ventas por producto y calcula la cantidad total,
    cantidad de ventas y última fecha de salida.
    """
    user = request.user
    rol = getattr(getattr(user, "profile", None), "rol", None)

    # Base: todas las ventas con producto y categoría
    ventas_qs = Venta.objects.select_related("producto", "producto__category")

    # ---- Filtros ----
    fecha_desde = request.GET.get("desde")
    fecha_hasta = request.GET.get("hasta")
    producto_id = request.GET.get("producto")
    categoria_id = request.GET.get("categoria")

    # Fechas (usamos parse_date para YYYY-MM-DD)
    if fecha_desde:
        d = parse_date(fecha_desde)
        if d:
            ventas_qs = ventas_qs.filter(fecha__date__gte=d)

    if fecha_hasta:
        h = parse_date(fecha_hasta)
        if h:
            ventas_qs = ventas_qs.filter(fecha__date__lte=h)

    # Producto
    if producto_id:
        ventas_qs = ventas_qs.filter(producto_id=producto_id)

    # Categoría
    if categoria_id:
        ventas_qs = ventas_qs.filter(producto__category_id=categoria_id)

    # ---- Agregación por producto ----
    consumo = (
        ventas_qs
        .values(
            "producto_id",
            "producto__name",
            "producto__code",
            "producto__category__name",
        )
        .annotate(
            total_cantidad=Sum("cantidad"),
            num_ventas=Count("id"),
            ultima_fecha=Max("fecha"),
        )
        .order_by("-total_cantidad", "producto__name")
    )

    # Para los selects de filtros
    productos = Product.objects.filter(active=True).order_by("name")
    categorias = Category.objects.all().order_by("name")

    contexto = {
        "rol": rol,
        "consumo": consumo,
        "productos": productos,
        "categorias": categorias,
        "f_desde": fecha_desde or "",
        "f_hasta": fecha_hasta or "",
        "sel_producto": producto_id or "",
        "sel_categoria": categoria_id or "",
    }

    return render(request, "informes/informe_consumo.html", contexto)

@login_required
def informe_inventario_actual(request):
    """
    Informe de inventario actual (solo productos activos),
    con filtros similares a la vista de inventario,
    pero pensado como salida de informes.
    """
    # Filtros
    cat_id  = (request.GET.get("cat") or "").strip()
    estado  = (request.GET.get("estado") or "").strip()
    tipo_id = (request.GET.get("tipo") or "").strip()

    # Base: SOLO productos activos
    productos = Product.objects.select_related("category", "product_type").filter(active=True)

    # Filtro por categoría
    if cat_id:
        productos = productos.filter(category_id=cat_id)

    # Filtro por tipo de producto
    if tipo_id:
        productos = productos.filter(product_type_id=tipo_id)

        # --- aplicar filtro de estado ---
    if estado == "critico":
        # Crítico: stock <= mínimo
        productos = productos.filter(stock_current__lte=F("stock_min"))

    elif estado == "bajo":
        # Solo bajo: entre mínimo y 120% del mínimo
        productos = productos.filter(
            stock_current__gt=F("stock_min"),
            stock_current__lte=F("stock_min") * 1.2,
        )

    elif estado == "riesgo":
        # Bajo + crítico: todo lo que está en riesgo (<= 120% del mínimo)
        productos = productos.filter(stock_current__lte=F("stock_min") * 1.2)

    elif estado == "disponible":
        # Disponible: mayor a 120% del mínimo
        productos = productos.filter(stock_current__gt=F("stock_min") * 1.2)


    # Orden por categoría, tipo y nombre
    productos = productos.order_by("category__name", "product_type__name", "name")

    # --------- AGRUPAR EN groups (igual lógica que inventario) ----------
    from collections import defaultdict

    buckets = defaultdict(list)
    for p in productos:
        status_text, badge_class = _row_status(p)
        buckets[p.category_id].append({
            "obj": p,
            "status": status_text,
            "status_class": badge_class,
        })

    cats_presentes = Category.objects.filter(id__in=buckets.keys()).order_by("name")

    groups = []
    for c in cats_presentes:
        rows = buckets[c.id]

        # Mostrar el tipo solo cuando cambia
        last_tipo = None
        for r in rows:
            tipo_actual = r["obj"].product_type.name
            if tipo_actual != last_tipo:
                r["tipo_mostrar"] = tipo_actual
                last_tipo = tipo_actual
            else:
                r["tipo_mostrar"] = ""

        total_stock = sum((row["obj"].stock_current or 0) for row in rows)
        groups.append({
            "category": c,
            "rows": rows,
            "total_stock": total_stock,
        })

    # --------- DATOS PARA LOS FILTROS ----------
    categorias = Category.objects.all().order_by("name")

    if cat_id:
        tipos_filtrados = (
            ProductType.objects
            .filter(products__category_id=cat_id)
            .distinct()
            .order_by("name")
        )
    else:
        tipos_filtrados = ProductType.objects.none()

    # --------- RESUMEN PARA LAS TARJETAS ----------
    total_productos = productos.count()
    criticos = productos.filter(stock_current__lte=F("stock_min")).count()
    bajos = productos.filter(
        stock_current__gt=F("stock_min"),
        stock_current__lte=(F("stock_min") * 1.2),
    ).count()
    disponibles = productos.filter(stock_current__gt=(F("stock_min") * 1.2)).count()
    total_stock = productos.aggregate(total=Sum("stock_current"))["total"] or 0

    contexto = {
        "groups": groups,
        "categorias": categorias,
        "tipos_filtrados": tipos_filtrados,
        "sel_cat_id": cat_id,
        "sel_estado": estado,
        "sel_tipo_id": tipo_id,
        # resumen
        "total_productos": total_productos,
        "criticos": criticos,
        "bajos": bajos,
        "disponibles": disponibles,
        "total_stock": total_stock,
    }
    return render(request, "informes/inventario_actual.html", contexto)

@login_required
def informe_stock_bajo_critico(request):
    """
    Informe de productos en riesgo:
    - stock_current <= stock_min        -> Crítico
    - stock_min < stock_current <= 1.2 * stock_min -> Bajo stock
    Siempre sobre productos activos.
    """

    # Filtros básicos
    cat_id = (request.GET.get("cat") or "").strip()
    tipo_id = (request.GET.get("tipo") or "").strip()
    estado = (request.GET.get("estado") or "").strip()  # "", "bajo", "critico"

    # Base: productos activos
    qs_base = Product.objects.select_related("category", "product_type").filter(active=True)

    # Filtro por categoría / tipo
    if cat_id:
        qs_base = qs_base.filter(category_id=cat_id)
    if tipo_id:
        qs_base = qs_base.filter(product_type_id=tipo_id)

    # Productos en riesgo (bajo + crítico)
    qs_riesgo = qs_base.filter(stock_current__lte=F("stock_min") * 1.2)

    # Resumen (antes de aplicar filtro por estado)
    criticos_count = qs_riesgo.filter(stock_current__lte=F("stock_min")).count()
    bajos_count = qs_riesgo.filter(
        stock_current__gt=F("stock_min"),
        stock_current__lte=F("stock_min") * 1.2,
    ).count()
    total_riesgo = criticos_count + bajos_count

    # Ahora aplicamos el filtro "estado" para lo que se ve en la tabla
    productos = qs_riesgo
    if estado == "critico":
        productos = productos.filter(stock_current__lte=F("stock_min"))
    elif estado == "bajo":
        productos = productos.filter(
            stock_current__gt=F("stock_min"),
            stock_current__lte=F("stock_min") * 1.2,
        )

    # Orden
    productos = productos.order_by("category__name", "product_type__name", "name")

    # Agrupar por categoría (estilo inventario_actual)
    from collections import defaultdict
    buckets = defaultdict(list)

    for p in productos:
        status_text, badge_class = _row_status(p)
        buckets[p.category_id].append({
            "obj": p,
            "status": status_text,
            "status_class": badge_class,
        })

    cats_presentes = Category.objects.filter(id__in=buckets.keys()).order_by("name")

    groups = []
    for c in cats_presentes:
        rows = buckets[c.id]

        # Mostrar tipo solo cuando cambia
        last_tipo = None
        for r in rows:
            tipo_actual = r["obj"].product_type.name
            if tipo_actual != last_tipo:
                r["tipo_mostrar"] = tipo_actual
                last_tipo = tipo_actual
            else:
                r["tipo_mostrar"] = ""

        total_stock = sum((row["obj"].stock_current or 0) for row in rows)
        groups.append({
            "category": c,
            "rows": rows,
            "total_stock": total_stock,
        })

    # Filtros de categoría / tipo para el sidebar
    categorias = Category.objects.all().order_by("name")
    if cat_id:
        tipos_filtrados = (
            ProductType.objects.filter(products__category_id=cat_id)
            .distinct()
            .order_by("name")
        )
    else:
        tipos_filtrados = ProductType.objects.none()

    contexto = {
        "groups": groups,
        "categorias": categorias,
        "tipos_filtrados": tipos_filtrados,
        "sel_cat_id": cat_id,
        "sel_tipo_id": tipo_id,
        "sel_estado": estado,
        "total_riesgo": total_riesgo,
        "total_criticos": criticos_count,
        "total_bajos": bajos_count,
    }
    return render(request, "informes/informe_stock_bajo_critico.html", contexto)
