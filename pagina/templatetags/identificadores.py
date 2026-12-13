from django import template
from pagina.identificadores import publico
from pagina.dinero import pesos

register = template.Library()
register.filter('id_publico', publico)
register.filter('pesos', pesos)
