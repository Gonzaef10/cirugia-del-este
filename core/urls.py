from django.urls import path
from . import views   # vistas del app core

urlpatterns = [
    path("inventario/", views.inventario, name="inventario"),
    path("inventario/exportar/", views.inventario_export, name="inventario_export"),
    path("api/proximo_codigo/", views.proximo_codigo, name="proximo_codigo"),
    path("inventario/restaurar/<int:pk>/", views.producto_restaurar, name="producto_restaurar"),

    path("ventas/", views.ventas, name="ventas"),
    path("autocompletar-productos/", views.autocompletar_productos, name="autocompletar_productos"),
    path("ventas/stock_producto/", views.obtener_stock_producto, name="obtener_stock_producto"),

    path("compras/", views.compras, name="compras"),

    # INFORMES
    path("informes/", views.informes_home, name="informes_home"),
    path("informes/salidas/", views.informe_salidas_stock, name="informe_salidas_stock"),
    path("informes/entradas/", views.informe_entradas_stock, name="informe_entradas_stock"),
    path("informes/movimientos/", views.informe_movimientos_stock, name="informe_movimientos_stock"),
    path("informes/productos/", views.informe_productos_stock, name="informe_productos_stock"),
    path("informes/usuarios/", views.informe_usuarios_seguridad, name="informe_usuarios_seguridad"),
    path("informes/inventario/", views.informe_inventario_actual, name="informe_inventario_actual"),
    path("informes/stock_bajo_critico/", views.informe_stock_bajo_critico, name="informe_stock_bajo_critico"),
]
