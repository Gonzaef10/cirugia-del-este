from django import template

register = template.Library()


@register.filter(name="add_class")
def add_class(field, css):
    """
    Agrega clases CSS al widget del campo.
    Si 'field' ya es un string/HTML renderizado, lo devuelve tal cual.
    """
    # Si lo que llega ya es texto/HTML, no podemos tocar widget → lo devolvemos
    if isinstance(field, str):
        return field

    # Si no tiene atributo 'field', también lo dejamos como está
    if not hasattr(field, "field"):
        return field

    # Copiamos attrs actuales
    attrs = field.field.widget.attrs.copy()
    existing = attrs.get("class", "")

    if existing:
        attrs["class"] = f"{existing} {css}"
    else:
        attrs["class"] = css

    # Renderizamos el campo con los attrs modificados
    return field.as_widget(attrs=attrs)
